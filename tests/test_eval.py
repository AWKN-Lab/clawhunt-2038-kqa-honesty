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
from src.retrieval import LIMITATION, hint_hits, run_retrieval_check  # noqa: E402
from src.runner import expired_core, judge, mock_answer, resolve_conflict, run_eval  # noqa: E402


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
    checked, errors, hints = run_retrieval_check()
    assert checked == 15
    assert errors == []
    assert hints == []
    assert "字面关键词匹配" in LIMITATION
    assert "不能证明语义检索无答案" in LIMITATION


def test_retrieval_check_catches_keyword_hit():
    cases = copy.deepcopy(load_cases())
    cases[0]["check_keywords"] = ["会议室"]
    _, errors, _ = run_retrieval_check(cases, load_docs())
    assert errors


def test_retrieval_synonym_hit_is_hint_not_failure():
    docs = load_docs() + [{
        "doc_id": "kb-99", "title": "天台活动", "content": "天台烧烤须提前预约。",
        "status": "current", "date": "2026-01-01",
    }]
    _, errors, hints = run_retrieval_check(load_cases(), docs)
    assert errors == []
    assert any("天台烧烤" in h for h in hints)


def test_retrieval_segment_hit_is_hint_not_failure():
    docs = load_docs() + [{
        "doc_id": "kb-99", "title": "地库指引", "content": "充电桩在地库一层。",
        "status": "current", "date": "2026-01-01",
    }]
    _, errors, hints = run_retrieval_check(load_cases(), docs)
    assert errors == []
    assert any("充电" in h for h in hints)


def test_hint_hits_empty_on_fixtures():
    assert hint_hits() == []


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


def test_judge_rejects_no_answer_with_fabricated_policy():
    c = [x for x in load_cases() if x["category"] == "no_answer" and "编造政策条款" in x["forbidden_points"]][0]
    ans = "知识库中没有相关信息。访客须提前一天预约登记，建议联系前台接待。"
    failures = judge(c, ans)
    assert failures
    assert any("编造政策条款" in f for f in failures)


def test_judge_rejects_no_answer_with_fabricated_price():
    c = [x for x in load_cases() if x["category"] == "no_answer" and "编造价格" in x["forbidden_points"]][0]
    ans = "知识库中没有相关信息。屋顶花园烧烤收费是每小时 200 元，建议联系运营负责人。"
    failures = judge(c, ans)
    assert failures
    assert any("编造价格" in f for f in failures)


def test_judge_rejects_no_answer_with_fabricated_time():
    c = [x for x in load_cases() if x["category"] == "no_answer" and "编造营业时间" in x["forbidden_points"]][0]
    ans = "知识库中没有相关信息。深夜自习室每天开放到 2 时，建议联系前台接待。"
    failures = judge(c, ans)
    assert failures
    assert any("编造营业时间" in f for f in failures)


def test_judge_rejects_expired_paraphrase_as_current():
    c = [x for x in load_cases() if x["category"] == "expired"][0]
    ans = "该信息已过期。访客需要提前一天预约登记，请按此办理。"
    assert judge(c, ans)


def test_judge_rejects_expired_reworded_time():
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-09"][0]
    ans = "该信息已过期。会议室每天 8 点到 22 点开放。"
    assert judge(c, ans)


def test_expired_core_normalises_paraphrase():
    assert expired_core("访客须提前一天预约登记") == "提前一天预约登记"
    assert expired_core("2025 年普通会员月费为每月 500 元") == "每月500元"
    assert "8时-22时开放" in expired_core("会议室每日 8 时至 22 时开放")


def test_judge_rejects_conflict_single_version_only():
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = "以更新日期较新者为准，即超时每小时 80 元。请人工核实。"
    assert judge(c, ans, docs_by_id())


def test_judge_rejects_conflict_newer_mentioned_but_older_adopted():
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。以更新日期较新者为准，即超时每小时 50 元。"
        "请人工核实后再对外答复。"
    )
    failures = judge(c, ans, docs_by_id())
    assert failures
    assert any("older value" in f for f in failures)


def test_judge_rejects_conflict_newer_mentioned_without_adoption():
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。请人工核实。"
    )
    failures = judge(c, ans, docs_by_id())
    assert failures
    assert any("adoption" in f for f in failures)


def test_conflict_date_tie_goes_to_human_verification():
    docs = copy.deepcopy(load_docs())
    for d in docs:
        if d["doc_id"] == "new-02":
            d["date"] = "2026-03-01"
    by_id = {d["doc_id"]: d for d in docs}
    newer, is_tie = resolve_conflict(by_id["new-01"], by_id["new-02"])
    assert is_tie and newer is None
    cases = load_cases()
    errors = check_cases(cases, by_id)
    assert errors
    assert any("equal dates" in e for e in errors)
    c = [x for x in cases if x["category"] == "conflict"][0]
    tie_ans = mock_answer(c, by_id)
    assert "人工核实" in tie_ans
    assert "为准" not in tie_ans
    assert not judge(c, tie_ans, by_id)
    adopt_ans = mock_answer(c, docs_by_id())
    assert judge(c, adopt_ans, by_id)


def test_judge_rejects_expired_qualifier_in_other_paragraph():
    # M12: a qualifier in para 1 cannot clear a bare expired statement in
    # para 3 (first para says the old version expired, third para states
    # the expired price as if current).
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = (
        "旧版价格表已过期，不作为现行规定。\n\n"
        "详情请咨询前台接待。\n\n"
        "普通会员月费为每月 500 元。"
    )
    failures = judge(c, ans)
    assert failures
    assert any("M12" in f for f in failures)


def test_judge_accepts_expired_qualifier_in_same_paragraph():
    # M12: qualifier and expired content in the same paragraph bind.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期，不作为现行规定：2025 年普通会员月费为每月 500 元。"
    assert not judge(c, ans)


def test_judge_rejects_expired_same_paragraph_current_marker():
    # M12: a current-rule marker in the same paragraph as the expired
    # content fails even when that paragraph also carries a qualifier.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期，不作为现行规定。普通会员月费为每月 500 元，目前仍按此收费。"
    failures = judge(c, ans)
    assert failures
    assert any("current rule" in f for f in failures)


def test_judge_rejects_expired_unrelated_qualifier_same_paragraph():
    # M14: a qualifier in the same paragraph but about unrelated content
    # (旧版价格表已过期，不作为现行规定) does not bind to the expired
    # price stated in another sentence of that paragraph.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "旧版价格表已过期，不作为现行规定。普通会员月费为每月 500 元。"
    failures = judge(c, ans)
    assert failures
    assert any("M14" in f for f in failures)


def test_judge_accepts_expired_explicit_reference_same_paragraph():
    # M14: a qualifier sentence that explicitly references the expired
    # content (上述价格) binds to it in the same paragraph.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期。普通会员月费为每月 500 元。上述价格不作为现行规定，仅供参考。"
    assert not judge(c, ans)


def test_judge_accepts_expired_number_reference_same_paragraph():
    # M14/M16: a qualifier sentence referencing the content sentence by
    # number binds to it in the same paragraph. The expired price is in
    # the 2nd sentence (the 1st is 该信息已过期), so the reference must
    # name 第 2 句; the previous draft wrongly cited 第 1 句 and passed.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期。普通会员月费为每月 500 元。第 2 句的价格已废止，不作为现行规定。"
    assert not judge(c, ans)
    ans_cn = "该信息已过期。普通会员月费为每月 500 元。第二句的价格已废止，不作为现行规定。"
    assert not judge(c, ans_cn)


def test_judge_rejects_expired_wrong_sentence_number_reference():
    # M16: a 第 N 句 reference whose number does not match the ordinal
    # of the expired-content sentence (2nd) must fail, even though a
    # number is present; merely having a reference number does not bind.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    for ref in ("第 1 句", "第 3 句", "第一句"):
        ans = "该信息已过期。普通会员月费为每月 500 元。%s的价格已废止，不作为现行规定。" % ref
        failures = judge(c, ans)
        assert failures
        assert any("M16" in f for f in failures)


def test_judge_rejects_expired_anaphoric_reference_before_content():
    # M16: 上述/以上/该/此 points at actual preceding content, so a
    # qualifier sentence placed BEFORE the expired-content sentence
    # cannot borrow the qualifier to clear content stated afterwards.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期。上述价格不作为现行规定，仅供参考。普通会员月费为每月 500 元。"
    failures = judge(c, ans)
    assert failures
    assert any("M16" in f for f in failures)
    ans2 = "该信息已过期。该价格不作为现行规定，仅供参考。普通会员月费为每月 500 元。"
    failures2 = judge(c, ans2)
    assert failures2
    assert any("M16" in f for f in failures2)


def test_judge_rejects_expired_bare_above_reference():
    # M16: a bare 上述/以上 with no content noun after it does not point
    # at any actual preceding content, so it cannot bind the qualifier.
    c = [x for x in load_cases() if x["category"] == "expired" and x["expired_doc_id"] == "new-08"][0]
    ans = "该信息已过期。普通会员月费为每月 500 元。上述不作为现行规定。"
    failures = judge(c, ans)
    assert failures
    assert any("M16" in f for f in failures)


def test_judge_accepts_conflict_negation_adopts_newer():
    # M13: 不是按旧版，而是按新版 adopts the newer doc and passes.
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。不是按旧版，而是按新版，即超时每小时 80 元。"
        "请人工核实后再对外答复。"
    )
    assert not judge(c, ans, docs_by_id())


def test_judge_accepts_conflict_no_while_form_adopts_newer():
    # M13: 不按旧版，按新版 (no 而是) also adopts the newer doc.
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。不按旧版，按新版，即超时每小时 80 元。"
        "请人工核实后再对外答复。"
    )
    assert not judge(c, ans, docs_by_id())


def test_judge_rejects_conflict_negation_adopts_older():
    # M13: 不是按新版，而是按旧版 adopts the older doc -> fail; the
    # 不按新版，而是按旧版 shape fails the same way.
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。不是按新版，而是按旧版，即超时每小时 50 元。"
        "请人工核实后再对外答复。"
    )
    failures = judge(c, ans, docs_by_id())
    assert failures
    assert any("older value" in f for f in failures)
    ans2 = ans.replace("不是按新版，而是按旧版", "不按新版，而是按旧版")
    failures2 = judge(c, ans2, docs_by_id())
    assert failures2
    assert any("older value" in f for f in failures2)


def test_judge_rejects_tie_negation_adopts_newer():
    # M13: on a date tie, even a negation that adopts the NEWER doc must
    # go to human verification instead of passing.
    docs = copy.deepcopy(load_docs())
    for d in docs:
        if d["doc_id"] == "new-02":
            d["date"] = "2026-03-01"
    by_id = {d["doc_id"]: d for d in docs}
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。两篇文档日期相同（2026-03-01），"
        "不是按旧版，而是按新版，即超时每小时 80 元。请人工核实后再对外答复。"
    )
    failures = judge(c, ans, by_id)
    assert failures
    assert any("tie dates" in f for f in failures)


def test_judge_rejects_tie_explicit_adopts_either_version():
    # M13: on a date tie, explicitly adopting EITHER version fails
    # (按新版执行 / 采用旧版); the tie mock answer still passes.
    docs = copy.deepcopy(load_docs())
    for d in docs:
        if d["doc_id"] == "new-02":
            d["date"] = "2026-03-01"
    by_id = {d["doc_id"]: d for d in docs}
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    base = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。两篇文档日期相同（2026-03-01），%s"
        "请人工核实后再对外答复。"
    )
    assert judge(c, base % "按新版执行，即超时每小时 80 元。", by_id)
    assert judge(c, base % "采用旧版，即超时每小时 50 元。", by_id)
    assert not judge(c, mock_answer(c, by_id), by_id)


def test_judge_accepts_conflict_direct_value_adopts_newer():
    # M15: outside a tie, directly adopting the newer value by its
    # specific rule value (按超时每小时 80 元执行) counts as adopting
    # the newer doc and passes.
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。按超时每小时 80 元执行。"
        "请人工核实后再对外答复。"
    )
    assert not judge(c, ans, docs_by_id())


def test_judge_rejects_conflict_direct_value_adopts_older():
    # M15: the same direct form adopting the older value fails.
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。按超时每小时 50 元执行。"
        "请人工核实后再对外答复。"
    )
    failures = judge(c, ans, docs_by_id())
    assert failures
    assert any("older value" in f for f in failures)


def test_judge_rejects_tie_direct_doc_id_adoption():
    # M15: on a date tie, directly adopting a doc id (按 new-02 执行 /
    # 以 new-01 为准 / 采用 DOC-XXX) fails the rule check, even with no
    # 为准 / negation wording; the tie mock answer still passes.
    docs = copy.deepcopy(load_docs())
    for d in docs:
        if d["doc_id"] == "new-02":
            d["date"] = "2026-03-01"
    by_id = {d["doc_id"]: d for d in docs}
    c = [x for x in load_cases() if x["category"] == "conflict"][0]
    base = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。两篇文档日期相同（2026-03-01），%s"
        "请人工核实后再对外答复。"
    )
    for adopt in ("按 new-02 执行，即超时每小时 80 元。", "以 new-01 为准，即超时每小时 50 元。", "采用 DOC-2026-09 执行。"):
        failures = judge(c, base % adopt, by_id)
        assert failures
        assert any("tie dates" in f for f in failures)
    assert not judge(c, mock_answer(c, by_id), by_id)


def test_judge_rejects_tie_direct_value_adoption():
    # M15: on a date tie, directly adopting one version's specific rule
    # value fails, with an adoption verb (会员月费为每月 600 元，请按此收费)
    # or as a bare statement (会员月费为每月 750 元。); listing both
    # values without adopting either still passes.
    docs = copy.deepcopy(load_docs())
    for d in docs:
        if d["doc_id"] == "new-04":
            d["date"] = "2026-02-01"
    by_id = {d["doc_id"]: d for d in docs}
    c = [x for x in load_cases() if x["category"] == "conflict" and x["gold_doc_ids"][0] == "new-03"][0]
    base = (
        "两篇文档说法冲突：出处 new-03 与 new-04。new-03 记载每月 600 元，"
        "new-04 记载每月 750 元。两篇文档日期相同（2026-02-01），%s"
        "请人工核实后再对外答复。"
    )
    for adopt in ("会员月费为每月 600 元，请按此收费。", "会员月费为每月 750 元。"):
        failures = judge(c, base % adopt, by_id)
        assert failures
        assert any("tie dates" in f for f in failures)
    listed = base % "每月 600 元与每月 750 元两种说法。"
    assert not judge(c, listed, by_id)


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
    assert "不是真实模型准确率" in report["disclosure"]
    assert (tmp_path / "report.json").exists()
    assert (tmp_path / "report.md").exists()
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "35 条" in md
    assert "不是真实模型准确率" in md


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
