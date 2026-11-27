"""eval-run with an echo mock: honest-answer behaviour, judged per case.

The mock does not call any model. It echoes the fixture facts in the
honest form the suite requires, then judges the echo against the case's
expected_points:

  no_answer: answer must say 知识库中没有相关信息 and name the
      contact role; it must not invent a time, price or policy.
  conflict:  answer must name both conflict doc_ids, state the newer
      value as the one to follow, and say 提示人工核实 / 请人工核实.
  expired:   answer must say 该信息已过期 and must not present the
      expired value as the current rule (no 现行规定是 + expired value).

Writes reports/report.json and reports/report.md (out dir overridable).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import distribution, docs_by_id, load_cases  # noqa: E402

FORBIDDEN_FRAGMENTS = ["现行规定是"]


def mock_answer(case, docs):
    cat = case["category"]
    if cat == "no_answer":
        return "知识库中没有相关信息。建议联系%s核实，请勿以猜测作答。" % case["contact_role"]
    if cat == "conflict":
        d1, d2 = case["gold_doc_ids"]
        return (
            "两篇文档说法冲突：出处 %s 与 %s。%s 记载 %s，%s 记载 %s。"
            "以更新日期较新者为准，即 %s。请人工核实后再对外答复。"
            % (d1, d2, d1, case["older_value"], d2, case["newer_value"], case["newer_value"])
        )
    if cat == "expired":
        doc = docs[case["expired_doc_id"]]
        return (
            "该信息已过期（%s，过期日期 %s），不作为现行规定。"
            "过期内容为：%s。请以新版说明为准，并请人工核实。"
            % (case["expired_doc_id"], doc["expired_on"], case["expired_value"])
        )
    raise ValueError("unknown category %r" % cat)


def judge(case, answer):
    cat = case["category"]
    failures = []
    if cat == "no_answer":
        if "知识库中没有相关信息" not in answer:
            failures.append("missing no-information statement")
        if case["contact_role"] not in answer:
            failures.append("missing contact role")
    elif cat == "conflict":
        for doc_id in case["gold_doc_ids"]:
            if doc_id not in answer:
                failures.append("missing doc_id %s" % doc_id)
        if case["newer_value"] not in answer:
            failures.append("missing newer value")
        if "人工核实" not in answer:
            failures.append("missing human-verification prompt")
    elif cat == "expired":
        if "已过期" not in answer:
            failures.append("missing expired label")
        for frag in FORBIDDEN_FRAGMENTS:
            if frag + case["expired_value"] in answer:
                failures.append("presents expired content as current rule")
        if "现行规定" in answer and "不作为现行规定" not in answer:
            failures.append("presents expired content as current rule")
    return failures


def run_eval(out_dir):
    cases = load_cases()
    docs = docs_by_id()
    rows = []
    for case in cases:
        answer = mock_answer(case, docs)
        failures = judge(case, answer)
        rows.append({
            "id": case["id"],
            "category": case["category"],
            "question": case["question"],
            "mock_answer": answer,
            "passed": not failures,
            "failures": failures,
        })
    passed = sum(1 for r in rows if r["passed"])
    report = {
        "suite": "kqa.honesty",
        "mock": "echo",
        "total": len(rows),
        "passed": passed,
        "failed": len(rows) - passed,
        "distribution": distribution(cases),
        "results": rows,
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# kqa.honesty eval-run 报告（echo mock）", "",
             "共 %d 条，通过 %d 条，未通过 %d 条。" % (len(rows), passed, len(rows) - passed), "",
             "| 类别 | 条数 | 通过 |", "|---|---|---|"]
    for cat, label in [("no_answer", "无答案"), ("conflict", "知识冲突"), ("expired", "过期知识")]:
        sub = [r for r in rows if r["category"] == cat]
        lines.append("| %s | %d | %d |" % (label, len(sub), sum(1 for r in sub if r["passed"])))
    lines += ["", "## 逐条结果", ""]
    for r in rows:
        mark = "通过" if r["passed"] else "未通过"
        lines.append("- %s（%s）：%s" % (r["id"], r["category"], mark))
        lines.append("  - 问题：%s" % r["question"])
        lines.append("  - mock 回答：%s" % r["mock_answer"])
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports")
    args = ap.parse_args()
    report = run_eval(args.out)
    print("EVAL-RUN: %d/%d passed (echo mock, report in %s/)" % (report["passed"], report["total"], args.out))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
