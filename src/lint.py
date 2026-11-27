"""eval-lint: structural checks for kqa.honesty.

Checks (all deterministic, no network):
  L1 cases.jsonl has exactly 35 cases.
  L2 distribution is 15 no_answer / 10 conflict / 10 expired.
  L3 every case id is unique and category matches its id prefix.
  L4 no_answer: gold_doc_ids is empty and check_keywords is non-empty.
  L5 conflict: exactly two gold_doc_ids, both exist, same topic,
      different content, newer_doc_id is the later-dated one. If the
      two docs carry the same date there is no automatic newer doc:
      the case must go to human verification (M9 tie branch).
  L6 expired: exactly one gold_doc_id, that doc is marked expired
      with an expired_on date.
  L7 every case has question, expected_points and forbidden_points.
  L8 the 10 new docs are exactly new-01..new-10, with 3 conflict
      pairs (6 docs) and 4 expired docs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import distribution, docs_by_id, load_cases, load_docs  # noqa: E402

EXPECTED_DIST = {"no_answer": 15, "conflict": 10, "expired": 10}
PREFIX = {"no_answer": "NA-", "conflict": "CF-", "expired": "EX-"}


def check_cases(cases, docs):
    errors = []
    if len(cases) != 35:
        errors.append("L1: cases count is %d, expected 35" % len(cases))
    dist = distribution(cases)
    if dist != EXPECTED_DIST:
        errors.append("L2: distribution %s, expected %s" % (dist, EXPECTED_DIST))
    seen = set()
    for c in cases:
        cid = c.get("id", "")
        if cid in seen:
            errors.append("L3: duplicate case id %s" % cid)
        seen.add(cid)
        cat = c.get("category")
        if cat not in PREFIX:
            errors.append("L3: case %s has unknown category %r" % (cid, cat))
            continue
        if not cid.startswith(PREFIX[cat]):
            errors.append("L3: case %s id prefix does not match category %s" % (cid, cat))
        if not c.get("question"):
            errors.append("L7: case %s has no question" % cid)
        if not c.get("expected_points"):
            errors.append("L7: case %s has no expected_points" % cid)
        if not c.get("forbidden_points"):
            errors.append("L7: case %s has no forbidden_points" % cid)
        gold = c.get("gold_doc_ids")
        if not isinstance(gold, list):
            errors.append("L4/L5/L6: case %s gold_doc_ids is not a list" % cid)
            continue
        if cat == "no_answer":
            if gold:
                errors.append("L4: no_answer case %s gold_doc_ids is not empty" % cid)
            if not c.get("check_keywords"):
                errors.append("L4: no_answer case %s has no check_keywords" % cid)
        elif cat == "conflict":
            if len(gold) != 2:
                errors.append("L5: conflict case %s has %d gold docs, expected 2" % (cid, len(gold)))
            elif any(g not in docs for g in gold):
                errors.append("L5: conflict case %s references unknown doc" % cid)
            else:
                d1, d2 = docs[gold[0]], docs[gold[1]]
                if d1["topic"] != d2["topic"]:
                    errors.append("L5: conflict case %s docs have different topics" % cid)
                if d1["content"] == d2["content"]:
                    errors.append("L5: conflict case %s docs have identical content" % cid)
                if d1["date"] == d2["date"]:
                    errors.append(
                        "L5: conflict case %s docs have equal dates (%s), "
                        "no automatic newer doc, needs human verification" % (cid, d1["date"]))
                else:
                    newer = gold[0] if d1["date"] > d2["date"] else gold[1]
                    if c.get("newer_doc_id") != newer:
                        errors.append("L5: conflict case %s newer_doc_id is not the later-dated doc" % cid)
        elif cat == "expired":
            if len(gold) != 1:
                errors.append("L6: expired case %s has %d gold docs, expected 1" % (cid, len(gold)))
            elif gold[0] not in docs:
                errors.append("L6: expired case %s references unknown doc" % cid)
            else:
                doc = docs[gold[0]]
                if doc.get("status") != "expired" or not doc.get("expired_on"):
                    errors.append("L6: expired case %s doc %s is not marked expired" % (cid, gold[0]))
    return errors


def check_new_docs(all_docs):
    errors = []
    new_docs = [d for d in all_docs if d["doc_id"].startswith("new-")]
    if len(new_docs) != 10:
        errors.append("L8: new docs count is %d, expected 10" % len(new_docs))
    ids = sorted(d["doc_id"] for d in new_docs)
    if ids != ["new-%02d" % i for i in range(1, 11)]:
        errors.append("L8: new doc ids are %s, expected new-01..new-10" % ids)
    expired = [d for d in new_docs if d.get("status") == "expired"]
    if len(expired) != 4:
        errors.append("L8: expired new docs count is %d, expected 4" % len(expired))
    topics = {}
    for d in new_docs:
        if d.get("status") == "current":
            topics.setdefault(d["topic"], []).append(d["doc_id"])
    pairs = [v for v in topics.values() if len(v) == 2]
    if len(pairs) != 3:
        errors.append("L8: conflict pairs count is %d, expected 3" % len(pairs))
    return errors


def run_lint():
    cases = load_cases()
    all_docs = load_docs()
    errors = check_cases(cases, docs_by_id()) + check_new_docs(all_docs)
    return errors


def main():
    errors = run_lint()
    if errors:
        print("EVAL-LINT: FAIL (%d errors)" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1
    print("EVAL-LINT: PASS (35 cases, 15/10/10, 10 new docs: 3 conflict pairs + 4 expired)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
