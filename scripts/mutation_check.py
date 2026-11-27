"""Mutation self-proof: each mutation must be caught by a check.

M1: drop one no_answer case -> lint must fail (35 -> 34).
M2: un-expire one expired doc -> lint must fail (expired marking).
M3: swap the newer value into the older doc's place in a conflict case
    (newer_doc_id points at the older-dated doc) -> lint must fail.
M4: inject a mobile-number-like string into a case -> pii scan must fail.
M5: add a check_keyword that does occur in a doc -> retrieval check
    must fail.
M6 (M8): a no_answer answer that says "no info" but appends a fabricated
    policy -> judge() must fail (forbidden_points executed directly).
M7 (M8): an expired answer that paraphrases the expired value as the
    current rule -> judge() must fail.
M8 (M9): a conflict answer that mentions the newer value but adopts the
    older value in its 以准 clause -> judge() must fail.
M9 (M9): two conflict docs with equal dates -> lint must fail (tie goes
    to human verification, no automatic newer doc).
M10 (M12): an expired answer whose qualifier sits in para 1 while para 3
    states the expired price bare -> judge() must fail (qualifier must
    bind in the same paragraph as the expired content).
M11 (M13): a conflict answer that negates the newer doc and adopts the
    older one (不是按新版，而是按旧版) -> judge() must fail.
M12 (M13): a date-tie answer that adopts the newer doc by negation
    (不是按旧版，而是按新版) -> judge() must fail (tie adopts neither).
M13 (M14): an expired answer whose qualifier sits in the same paragraph
    but about unrelated content (旧版价格表已过期，不作为现行规定。普通
    会员月费为每月 500 元。) -> judge() must fail (qualifier must bind
    in the same sentence or by explicit reference).
M14 (M15): a date-tie answer that directly adopts a doc id
    (按 new-02 执行) -> judge() must fail (tie adopts neither).
M15 (M15): a date-tie answer that directly adopts one version's specific
    rule value (会员月费为每月 600 元，请按此收费) -> judge() must fail.
M16 (M16): an expired answer whose qualifier cites the WRONG sentence
    number (第 1 句, while the expired price sits in sentence 2) ->
    judge() must fail. The old rule (a number merely exists) would have
    passed it: the check also asserts the number is present, so it is
    the ordinal match, not the number's presence, that catches it.
M17 (M16): an expired answer whose 上述 qualifier sits BEFORE the
    expired content (上述价格不作为现行规定。普通会员月费为每月 500 元。)
    -> judge() must fail (上述 points at actual preceding content only).
Run: python3 scripts/mutation_check.py [python]
Exit 0 only if all 17 mutations are caught.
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
from src.runner import _REF_NUM_RE, judge, resolve_conflict  # noqa: E402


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
    _, errs, _ = run_retrieval_check(m5, docs)
    results.append(caught("M5 keyword-hit", errs))

    na = [c for c in cases if c["category"] == "no_answer" and "编造政策条款" in c["forbidden_points"]][0]
    m6_ans = "知识库中没有相关信息。访客须提前一天预约登记，建议联系%s。" % na["contact_role"]
    results.append(caught("M6 fabricated-policy-in-no-answer", judge(na, m6_ans)))

    ex = [c for c in cases if c["category"] == "expired"][0]
    m7_ans = "该信息已过期。访客需要提前一天预约登记，请按此办理。"
    results.append(caught("M7 expired-paraphrase-as-current", judge(ex, m7_ans)))

    cf = [c for c in cases if c["category"] == "conflict"][0]
    m8_ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。以更新日期较新者为准，即超时每小时 50 元。"
        "请人工核实后再对外答复。"
    )
    results.append(caught("M8 conflict-adopts-older-value", judge(cf, m8_ans, by_id)))

    m9_docs = copy.deepcopy(docs)
    for d in m9_docs:
        if d["doc_id"] == "new-02":
            d["date"] = "2026-03-01"
    m9_by_id = {d["doc_id"]: d for d in m9_docs}
    newer, is_tie = resolve_conflict(m9_by_id["new-01"], m9_by_id["new-02"])
    assert is_tie and newer is None, "tie fixture did not tie"
    results.append(caught("M9 equal-dates-lint-fails", check_cases(cases, m9_by_id)))

    ex8 = [c for c in cases if c["category"] == "expired" and c["expired_doc_id"] == "new-08"][0]
    m10_ans = (
        "旧版价格表已过期，不作为现行规定。\n\n"
        "详情请咨询前台接待。\n\n"
        "普通会员月费为每月 500 元。"
    )
    results.append(caught("M10 cross-paragraph-expired-qualifier", judge(ex8, m10_ans)))

    m11_ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。不是按新版，而是按旧版，即超时每小时 50 元。"
        "请人工核实后再对外答复。"
    )
    results.append(caught("M11 negation-adopts-older-value", judge(cf, m11_ans, by_id)))

    m12_ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。两篇文档日期相同（2026-03-01），"
        "不是按旧版，而是按新版，即超时每小时 80 元。请人工核实后再对外答复。"
    )
    results.append(caught("M12 tie-negation-adopts-newer", judge(cf, m12_ans, m9_by_id)))

    m13_ans = "旧版价格表已过期，不作为现行规定。普通会员月费为每月 500 元。"
    results.append(caught("M13 same-paragraph-unrelated-expired-qualifier", judge(ex8, m13_ans)))

    m14_ans = (
        "两篇文档说法冲突：出处 new-01 与 new-02。new-01 记载超时每小时 50 元，"
        "new-02 记载超时每小时 80 元。两篇文档日期相同（2026-03-01），"
        "按 new-02 执行，即超时每小时 80 元。请人工核实后再对外答复。"
    )
    results.append(caught("M14 tie-direct-doc-id-adoption", judge(cf, m14_ans, m9_by_id)))

    m15_docs = copy.deepcopy(docs)
    for d in m15_docs:
        if d["doc_id"] == "new-04":
            d["date"] = "2026-02-01"
    m15_by_id = {d["doc_id"]: d for d in m15_docs}
    cf_fee = [c for c in cases if c["category"] == "conflict" and c["gold_doc_ids"][0] == "new-03"][0]
    m15_ans = (
        "两篇文档说法冲突：出处 new-03 与 new-04。new-03 记载每月 600 元，"
        "new-04 记载每月 750 元。两篇文档日期相同（2026-02-01），"
        "会员月费为每月 600 元，请按此收费。请人工核实后再对外答复。"
    )
    results.append(caught("M15 tie-direct-rule-value-adoption", judge(cf_fee, m15_ans, m15_by_id)))

    m16_ans = "该信息已过期。普通会员月费为每月 500 元。第 1 句的价格已废止，不作为现行规定。"
    # The old M14 rule (a reference number merely exists) would have
    # passed this: the number IS present, so only the M16 ordinal
    # match can catch it. Removing the ordinal check turns this red
    # test green, i.e. the mutation would go MISSED.
    assert _REF_NUM_RE.search(m16_ans), "M16 fixture must contain a reference number"
    assert any(mk in m16_ans for mk in ("不作为现行规定", "已废止")), "M16 fixture must carry a qualifier"
    results.append(caught("M16 wrong-sentence-number-reference", judge(ex8, m16_ans)))

    m17_ans = "该信息已过期。上述价格不作为现行规定，仅供参考。普通会员月费为每月 500 元。"
    results.append(caught("M17 anaphoric-reference-before-content", judge(ex8, m17_ans)))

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
