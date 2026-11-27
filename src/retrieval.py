"""Retrieval check for AC2: no_answer questions really have no answer.

For each no_answer case, assert gold_doc_ids is empty AND none of its
check_keywords occurs in any fixture doc (kb_docs + new_docs).
check_keywords are the specific entity phrases of the question, e.g.
"深夜自习室"; generic words such as 会议室 are not keywords.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import load_cases, load_docs  # noqa: E402


def run_retrieval_check(cases=None, docs=None):
    cases = cases if cases is not None else load_cases()
    docs = docs if docs is not None else load_docs()
    texts = [d.get("content", "") + d.get("title", "") for d in docs]
    errors = []
    checked = 0
    for c in cases:
        if c["category"] != "no_answer":
            continue
        checked += 1
        if c.get("gold_doc_ids"):
            errors.append("%s: gold_doc_ids is not empty" % c["id"])
        for kw in c.get("check_keywords", []):
            for d, text in zip(docs, texts):
                if kw in text:
                    errors.append("%s: keyword %r hits doc %s" % (c["id"], kw, d["doc_id"]))
    return checked, errors


def main():
    checked, errors = run_retrieval_check()
    if errors:
        print("RETRIEVAL-CHECK: FAIL (%d errors)" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1
    print("RETRIEVAL-CHECK: PASS (%d no_answer cases, gold empty, keywords no hit)" % checked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
