"""eval-pii-scan: scan fixtures for real personal data patterns.

Patterns are deliberately strict for a fictional fixture set:
  - Chinese mobile numbers (11 digits starting 1[3-9])
  - email addresses
  - 18-digit identity-card-like numbers
  - bank-card-like runs of 16-19 digits
Dates, prices in fictional docs and doc ids are not PII and are allowed.
Exit 0 = no hits; exit 1 = hits found (prints file, line, pattern).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "mobile": re.compile(r"1[3-9]\d{9}"),
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "id_card": re.compile(r"\d{17}[\dXx]"),
    "bank_card": re.compile(r"\b\d{16,19}\b"),
}

SCAN_FILES = ["data/cases.jsonl", "data/kb_docs.json", "data/new_docs.json", "suite.yaml"]


def scan_file(path):
    hits = []
    text = path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), 1):
        for name, pat in PATTERNS.items():
            if pat.search(line):
                hits.append("%s:%d:%s" % (path.name, lineno, name))
    return hits


def run_scan():
    hits = []
    for rel in SCAN_FILES:
        hits.extend(scan_file(ROOT / rel))
    return hits


def main():
    hits = run_scan()
    if hits:
        print("EVAL-PII-SCAN: FAIL (%d hits)" % len(hits))
        for h in hits:
            print("  - " + h)
        return 1
    print("EVAL-PII-SCAN: PASS (0 hits in %d files)" % len(SCAN_FILES))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
