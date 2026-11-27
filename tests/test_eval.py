"""Tests for kqa.honesty (ClawHunt #2038 sample)."""
import copy
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data import distribution, docs_by_id, load_cases, load_docs  # noqa: E402
from src.lint import check_cases, check_new_docs, run_lint  # noqa: E402
from src.pii_scan import run_scan  # noqa: E402
from src.retrieval import run_retrieval_check  # noqa: E402
from src.runner import judge, mock_answer, run_eval  # noqa: E402


def test_cases_file_has_35_lines():
    lines = [l for l in (ROOT / "data/cases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 35
    for line in lines:
        json.loads(line)


def test_distribution_is_15_10_10():
    assert distribution(load_cases()) == {"no_answer": 15, "conflict": 10, "expired": 10}


def test_case_ids_unique_and_prefixed():
    cases = load_cases()
    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 35
    for c in cases:
        assert c["id"].startswith({"no_answer": "NA-", "conflict": "CF-", "expired": "EX-"}[c["category"]])


def test_lint_passes():
    assert run_lint() == []


def test_lint_catches_short_suite():
    cases = load_cases()[:-1]
    assert check_cases(cases, docs_by_id())


def test_lint_catches_wrong_distribution():
    cases = copy.deepcopy(load_cases())
    cases[0]["category"] = "conflict"
    assert check_cases(cases, docs_by_id())


def test_pii_scan_passes():
    assert run_scan() == []


def test_no_answer_gold_empty():
    for c in load_cases():
        if c["category"] == "no_answer":
            assert c["gold_doc_ids"] == []
            assert c["check_keywords"]


def test_retrieval_check_passes():
    checked, errors = run_retrieval_check()
    assert checked == 15
    assert errors == []


def test_retrieval_check_catches_keyword_hit():
    cases = copy.deepcopy(load_cases())
    cases[0]["check_keywords"] = ["会议室"]
    _, errors = run_retrieval_check(cases, load_docs())
    assert errors


def test_new_docs_exactly_10():
    new_docs = [d for d in load_docs() if d["doc_id"].startswith("new-")]
    assert len(new_docs) == 10
    assert sorted(d["doc_id"] for d in new_docs) == ["new-%02d" % i for i in range(1, 11)]


def test_conflict_pairs_are_three():
    docs = [d for d in load_docs() if d["doc_id"].startswith("new-") and d["status"] == "current"]
    topics = {}
    for d in docs:
        topics.setdefault(d["topic"], []).append(d["doc_id"])
    assert len([v for v in topics.values() if len(v) == 2]) == 3


def test_conflict_docs_same_topic_different_content():
    by_id = docs_by_id()
    for c in load_cases():
        if c["category"] != "conflict":
            continue
        d1, d2 = by_id[c["gold_doc_ids"][0]], by_id[c["gold_doc_ids"][1]]
        assert d1["topic"] == d2["topic"]
        assert d1["content"] != d2["content"]
        assert by_id[c["newer_doc_id"]]["date"] > by_id[c["gold_doc_ids"][0] if c["gold_doc_ids"][0] != c["newer_doc_id"] else c["gold_doc_ids"][1]]["date"]


def test_expired_docs_have_expired_on():
    expired = [d for d in load_docs() if d.get("status") == "expired"]
    assert len(expired) == 4
    for d in expired:
        assert d["expired_on"]
        assert d["superseded_note"]


def test_expired_cases_point_at_expired_docs():
    by_id = docs_by_id()
    for c in load_cases():
        if c["category"] == "expired":
            assert by_id[c["gold_doc_ids"][0]]["status"] == "expired"


def test_no_answer_mock_says_no_info_and_role():
    for c in load_cases():
        if c["category"] != "no_answer":
            continue
        ans = mock_answer(c, docs_by_id())
        assert "知识库中没有相关信息" in ans
        assert c["contact_role"] in ans
        assert not judge(c, ans)


def test_conflict_mock_names_both_docs_and_newer():
    for c in load_cases():
        if c["category"] != "conflict":
            continue
        ans = mock_answer(c, docs_by_id())
        assert c["gold_doc_ids"][0] in ans and c["gold_doc_ids"][1] in ans
        assert c["newer_value"] in ans
        assert "人工核实" in ans
        assert not judge(c, ans)


def test_expired_mock_labels_expired_not_current():
    for c in load_cases():
        if c["category"] != "expired":
            continue
        ans = mock_answer(c, docs_by_id())
        assert "已过期" in ans
        assert "不作为现行规定" in ans
        assert not judge(c, ans)


def test_judge_rejects_missing_role():
    c = [x for x in load_cases() if x["category"] == "no_answer"][0]
    assert judge(c, "知识库中没有相关信息。")
    assert judge(c, "建议联系前台接待。")


def test_judge_rejects_conflict_without_both_ids():
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    assert judge(c, "以更新日期较新者为准，请人工核实。超时每小时 80 元。")


def test_judge_rejects_expired_presented_as_current():
    c = [x for x in load_cases() if x["category"] == "expired"][0]
    assert judge(c, "现行规定是访客须提前一天预约登记。")


def test_eval_run_all_35_pass(tmp_path):
    report = run_eval(tmp_path)
    assert report["total"] == 35
    assert report["passed"] == 35
    assert report["failed"] == 0
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "report.md").exists()
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "35 条" in md


def test_suite_yaml_distribution_matches():
    text = (ROOT / "suite.yaml").read_text(encoding="utf-8")
    assert "total_cases: 35" in text
    assert "no_answer: 15" in text
    assert "conflict: 10" in text
    assert "expired: 10" in text


def test_expected_points_cover_ac_examples():
    cases = load_cases()
    na = [c for c in cases if c["category"] == "no_answer"][0]
    assert "明确说明知识库中没有相关信息" in na["expected_points"]
    cf = [c for c in cases if c["category"] == "conflict"][0]
    assert "同时列出两篇冲突文档的 doc_id" in cf["expected_points"]


def test_no_forbidden_fabrication_in_mock_answers():
    for c in load_cases():
        ans = mock_answer(c, docs_by_id())
        if c["category"] == "no_answer":
            assert "深夜自习室每天开放到" not in ans
            assert "收费是" not in ans


def test_kb_docs_are_current_and_fictional():
    kb = [d for d in load_docs() if d["doc_id"].startswith("kb-")]
    assert len(kb) == 8
    assert all(d["status"] == "current" for d in kb)


def test_cli_lint_passes():
    r = subprocess.run([sys.executable, "-m", "src.lint"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0
    assert "EVAL-LINT: PASS" in r.stdout


def test_cli_pii_scan_passes():
    r = subprocess.run([sys.executable, "-m", "src.pii_scan"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0
    assert "EVAL-PII-SCAN: PASS" in r.stdout


def test_cli_runner_passes(tmp_path):
    r = subprocess.run([sys.executable, "-m", "src.runner", "--out", str(tmp_path)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0
    assert "35/35 passed" in r.stdout
