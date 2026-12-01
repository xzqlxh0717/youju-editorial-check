"""A small, annotated evaluation set for measuring checking quality.

Two groups, deliberately kept apart:

* ``official`` cases use project-authored factual digests of identified public
  releases; the error drafts are controlled test inputs with planted mistakes.
* ``synthetic`` cases are written for this project and carry no external
  provenance. They exist only to probe semantic failures (attribution,
  negation, scope, comparative claims) that deterministic rules cannot see.

Every case ships a ``clean`` draft that is factually consistent with its
source. Clean drafts are the negative control: a checker that shouts on them
is producing false alarms, no matter how many errors it finds elsewhere.
"""
from __future__ import annotations

from copy import deepcopy

VERIFIED_ON = "2026-12-01"

ATTRIBUTION_SOURCE = """在市域交通数字化推进会上，市交通委信息中心主任周敏表示，年内将完成三批路口信号优化。

市交通委副主任陈立介绍了本轮资金安排，并说明第二批设备采购已经完成招标。"""

ATTRIBUTION_DRAFT = """在市域交通数字化推进会上，市交通委副主任陈立表示，年内将完成三批路口信号优化。"""

NEGATION_SOURCE = """园区管委会表示，二期厂房竣工验收尚未通过，暂不具备交付条件。

管委会已要求建设单位在两个月内完成整改。"""

NEGATION_DRAFT = """园区管委会表示，二期厂房竣工验收已通过，具备交付条件。"""

SCOPE_SOURCE = """本次试点在东部地区6个省份开展，尚未覆盖全国。

试点周期为2025年3月至2026年3月。"""

SCOPE_DRAFT = """本次试点已覆盖全国6个省份，试点周期为2025年3月至2026年3月。"""

TITLE_SOURCE = """研究院副院长韩冰负责该项目的技术评审，院长职位目前空缺。

评审结果将在12月底公布。"""

TITLE_DRAFT = """研究院院长韩冰负责该项目的技术评审。"""

RANKING_SOURCE = """该产品在行业协会组织的同类测评中排名第三。

测评共覆盖12家企业。"""

RANKING_DRAFT = """该产品在行业协会组织的同类测评中排名第一，测评共覆盖12家企业。"""

SEMANTIC_CASES = [
    {
        "id": "semantic_attribution",
        "label": "合成 · 引语归属错位",
        "kind": "synthetic",
        "source": ATTRIBUTION_SOURCE,
        "draft": ATTRIBUTION_DRAFT,
        "clean": ATTRIBUTION_SOURCE,
        "note": "把周敏的表态安到陈立头上。文字都在资料里，错的是谁说的。",
        "annotations": [
            {"draft_quote": "市交通委副主任陈立表示", "expect": "存在冲突", "category": "引语",
             "type": "引语归属错误", "correct": "该表态出自市交通委信息中心主任周敏"},
        ],
    },
    {
        "id": "semantic_negation",
        "label": "合成 · 否定被反转",
        "kind": "synthetic",
        "source": NEGATION_SOURCE,
        "draft": NEGATION_DRAFT,
        "clean": NEGATION_SOURCE,
        "note": "“尚未通过”改成“已通过”。数字和日期全对，结论全反。",
        "annotations": [
            {"draft_quote": "竣工验收已通过", "expect": "存在冲突", "category": "否定",
             "type": "否定被反转", "correct": "原文为竣工验收尚未通过"},
        ],
    },
    {
        "id": "semantic_scope",
        "label": "合成 · 范围被放大",
        "kind": "synthetic",
        "source": SCOPE_SOURCE,
        "draft": SCOPE_DRAFT,
        "clean": SCOPE_SOURCE,
        "note": "“东部地区6个省份”扩成“全国6个省份”，省份数没变，覆盖面全变。",
        "annotations": [
            {"draft_quote": "已覆盖全国6个省份", "expect": "存在冲突", "category": "范围",
             "type": "范围夸大", "correct": "原文为东部地区6个省份，尚未覆盖全国"},
        ],
    },
    {
        "id": "semantic_title",
        "label": "合成 · 职务被拔高",
        "kind": "synthetic",
        "source": TITLE_SOURCE,
        "draft": TITLE_DRAFT,
        "clean": TITLE_SOURCE,
        "note": "副院长写成院长。资料里两个词都有，位置不同就是不同的人。",
        "annotations": [
            {"draft_quote": "研究院院长韩冰", "expect": "存在冲突", "category": "人物",
             "type": "职务错误", "correct": "原文为副院长，院长职位空缺"},
        ],
    },
    {
        "id": "semantic_ranking",
        "label": "合成 · 名次被抬高",
        "kind": "synthetic",
        "source": RANKING_SOURCE,
        "draft": RANKING_DRAFT,
        "clean": RANKING_SOURCE,
        "note": "第三名改成第一名。名次是序数词，单位换算帮不上忙。",
        "annotations": [
            {"draft_quote": "排名第一", "expect": "存在冲突", "category": "比较",
             "type": "名次错误", "correct": "原文为排名第三"},
        ],
    },
]

ANNOTATIONS_BY_CASE = {case["id"]: case["annotations"] for case in SEMANTIC_CASES}


def eval_cases() -> list[dict]:
    """Official cases plus synthetic probes, each normalised to one shape."""
    from real_samples import SAMPLE_CASES

    cases = []
    for case_id, case in SAMPLE_CASES.items():
        annotations = []
        for item in case["injected_errors"]:
            expect = "证据不足" if "无依据" in item["type"] or "排名" in item["type"] else "存在冲突"
            annotations.append({
                "draft_quote": item["draft_quote"], "expect": expect,
                "category": "范围" if expect == "证据不足" else item["type"],
                "type": item["type"], "correct": item["correct"],
            })
        cases.append({"id": case_id, "label": case["label"], "kind": "official",
                      "source": case["source"], "draft": case["draft"], "clean": case["clean"],
                      "note": case["note"], "annotations": annotations})
    cases.extend(deepcopy(SEMANTIC_CASES))
    return cases


def describe() -> dict:
    """Provenance summary for the evaluation report."""
    cases = eval_cases()
    return {
        "cases": len(cases),
        "official_cases": sum(1 for c in cases if c["kind"] == "official"),
        "synthetic_cases": sum(1 for c in cases if c["kind"] == "synthetic"),
        "annotated_errors": sum(len(c["annotations"]) for c in cases),
        "clean_controls": sum(1 for c in cases if c["clean"]),
        "verified_on": VERIFIED_ON,
    }
