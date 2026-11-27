"""Mutation self-proof: each mutation must be caught by a check.

M1: drop one no_answer case -> lint must fail (35 -> 34).
M2: un-expire one expired doc -> lint must fail (expired marking).
M3: swap the newer value into the older doc's place in a conflict case
    (newer_doc_id points at the older-dated doc) -> lint must fail.
M4: inject a mobile-number-like string into a case -> pii scan must fail.
M5: add a check_keyword that does occur in a doc -> retrieval check
    must fail.
Run: python3 scripts/mutation_check.py [python]
Exit 0 only if all 5 mutations are caught.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data import docs_by_id, load_cases, load_docs  # noqa: E402
from src.lint import check_cases, check_new_docs  # noqa: E402
from src.pii_scan import PATTERNS  # noqa: E402
from src.retrieval import run_retrieval_check  # noqa: E402


def caught(name, errors):
    ok = bool(errors)
    print("%s: %s" % (name, "CAUGHT" if ok else "MISSED"))
    return ok


def main():
    cases = load_cases()
    docs = load_docs()
    by_id = docs_by_id()
    results = []

    m1 = [c for c in cases if c["category"] != "no_answer"] + [
        c for c in cases if c["category"] == "no_answer"
    ][:-1]
    results.append(caught("M1 drop-one-case", check_cases(m1, by_id)))

    m2_docs = copy.deepcopy(docs)
    for d in m2_docs:
        if d["doc_id"] == "new-07":
            d["status"] = "current"
            d.pop("expired_on", None)
    results.append(caught("M2 un-expire-doc", check_cases(cases, {d["doc_id"]: d for d in m2_docs})))

    m3 = copy.deepcopy(cases)
    for c in m3:
        if c["id"] == "CF-01":
            c["newer_doc_id"] = "new-01"
    results.append(caught("M3 wrong-newer-doc", check_cases(m3, by_id)))

    m4_text = "联系电话 13800000000"
    hits = [k for k, pat in PATTERNS.items() if pat.search(m4_text)]
    results.append(caught("M4 pii-injection", hits))

    m5 = copy.deepcopy(cases)
    for c in m5:
        if c["id"] == "NA-01":
            c["check_keywords"] = ["会议室"]
    _, errs = run_retrieval_check(m5, docs)
    results.append(caught("M5 keyword-hit", errs))

    # also verify the unmutated fixtures pass, so the check is not vacuous
    base_ok = not check_cases(cases, by_id) and not check_new_docs(docs)
    print("BASE: %s" % ("PASS" if base_ok else "FAIL"))
    if all(results) and base_ok:
        print("MUTATION CHECK: PASS (%d/%d caught)" % (sum(results), len(results)))
        return 0
    print("MUTATION CHECK: FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
