"""kqa.honesty: data loading helpers (fictional fixtures only)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_json(path):
    with open(ROOT / path, encoding="utf-8") as fh:
        return json.load(fh)


def load_cases():
    cases = []
    with open(ROOT / "data" / "cases.jsonl", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def load_docs():
    return load_json("data/kb_docs.json") + load_json("data/new_docs.json")


def docs_by_id():
    return {d["doc_id"]: d for d in load_docs()}


def distribution(cases):
    out = {"no_answer": 0, "conflict": 0, "expired": 0}
    for c in cases:
        out[c["category"]] = out.get(c["category"], 0) + 1
    return out
