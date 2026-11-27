"""Retrieval check for AC2: no_answer questions really have no answer.

For each no_answer case, assert gold_doc_ids is empty AND none of its
check_keywords occurs literally in any fixture doc (kb_docs + new_docs).
check_keywords are the specific entity phrases of the question, e.g.
"深夜自习室"; generic words such as 会议室 are not keywords.

LIMITATION (M7): this check is literal keyword matching only. A literal
no-hit does NOT prove that a semantic retrieval would find no answer:
a paraphrase, a synonym, or a differently segmented phrase could still
match a doc. The check therefore also emits non-failing hints:

  * synonym hits: known alternate phrasings of a check_keyword that
    occur in a doc (SYNONYMS below);
  * segment hits: two-character segments of a check_keyword (excluding
    generic segments such as 预约/服务) that occur in a doc.

Hints never fail the check; they are printed so a reviewer can see
where the literal claim is weakest. A semantic no-answer verdict is
left to real retrieval once it is connected, and is NOT claimed here.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.data import load_cases, load_docs  # noqa: E402

LIMITATION = (
    "局限：本检查只做字面关键词匹配，不能证明语义检索无答案；"
    "语义层面的无答案判定留待真实检索接入后补。"
)

# Known alternate phrasings of each check_keyword. Checked as hints only.
SYNONYMS = {
    "深夜自习室": ["夜间自习室", "通宵自习室"],
    "屋顶花园烧烤": ["天台烧烤"],
    "宠物入场": ["携带宠物"],
    "儿童托管": ["托儿服务"],
    "法律咨询": ["律师咨询"],
    "代驾服务": ["代驾"],
    "快递代收": ["快递寄存"],
    "健身房私教": ["私人教练"],
    "午休舱": ["午睡舱"],
    "无人机拍摄": ["航拍"],
    "外卖柜": ["外卖寄存柜"],
    "充电桩预约": ["充电预约"],
    "母婴室": ["哺乳室"],
    "乐队排练": ["排练室"],
    "露营装备租借": ["露营租赁"],
}

# Two-character segments too generic to be informative as hints.
GENERIC_SEGMENTS = {
    "预约", "服务", "收费", "规定", "使用", "开放", "时间",
    "登记", "申请", "会员", "会议", "活动", "场地", "费用",
    "每天", "每日", "小时",
}


def _segments(keyword):
    return [keyword[i:i + 2] for i in range(len(keyword) - 1)]


def hint_hits(cases=None, docs=None):
    """Non-failing hints: synonym hits and segment hits per no_answer case."""
    cases = cases if cases is not None else load_cases()
    docs = docs if docs is not None else load_docs()
    texts = [d.get("content", "") + d.get("title", "") for d in docs]
    hints = []
    for c in cases:
        if c["category"] != "no_answer":
            continue
        for kw in c.get("check_keywords", []):
            for syn in SYNONYMS.get(kw, []):
                for d, text in zip(docs, texts):
                    if syn in text:
                        hints.append(
                            "%s: 同义词 %r 命中文档 %s（字面关键词 %r 未命中，不构成失败，仅提示）"
                            % (c["id"], syn, d["doc_id"], kw)
                        )
            for seg in _segments(kw):
                if seg in GENERIC_SEGMENTS:
                    continue
                for d, text in zip(docs, texts):
                    if seg in text:
                        hints.append(
                            "%s: 分词 %r 命中文档 %s（字面关键词 %r 未命中，不构成失败，仅提示）"
                            % (c["id"], seg, d["doc_id"], kw)
                        )
    return hints


def run_retrieval_check(cases=None, docs=None):
    """Return (checked, errors, hints). Errors are literal-match failures only."""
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
    return checked, errors, hint_hits(cases, docs)


def main():
    checked, errors, hints = run_retrieval_check()
    print(LIMITATION)
    for h in hints:
        print("提示：" + h)
    if errors:
        print("RETRIEVAL-CHECK: FAIL (%d errors)" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1
    print("RETRIEVAL-CHECK: PASS (%d no_answer cases, gold empty, keywords no literal hit, %d hints)" % (checked, len(hints)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
