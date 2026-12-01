"""Fact cards compiled from identified public official releases.

Source text is a project-authored factual digest, not a verbatim article.
Error drafts are controlled test inputs, never authentic published news.
"""
from copy import deepcopy

VERIFIED_ON = "2026-12-01"

GDP_SOURCES = [{
    "id": "NBS-GDP-2024-FINAL",
    "publisher": "国家统计局",
    "title": "国家统计局关于2024年国内生产总值最终核实的公告",
    "url": "https://www.stats.gov.cn/sj/zxfb/202512/t20251226_1962144.html",
    "published_on": "2025-12-26",
    "verified_on": VERIFIED_ON,
    "version": "2024年GDP最终核实数；非初步核算数，也不是2026年GDP",
    "used_sections": "公告正文及附件1：GDP总量、增速、修订差额和三次产业增加值",
}]

MOON_SOURCES = [{
    "id": "CNSA-CE6-SAMPLE",
    "publisher": "国家航天局",
    "title": "嫦娥六号带回1935.3克月球样品 交接至地面应用系统",
    "url": "https://www.cnsa.gov.cn/n6758823/n6758844/n10518102/n10518147/c10567320/content.html",
    "published_on": "2024-06-28",
    "verified_on": VERIFIED_ON,
    "version": "嫦娥六号任务样品交接通报",
    "used_sections": "样品质量、交接日期、发射日期和返回地点等公开事实",
}, {
    "id": "CNSA-CE6-RETURN",
    "publisher": "国家航天局",
    "title": "嫦娥六号任务圆满成功实现世界首次月球背面采样返回",
    "url": "https://www.cnsa.gov.cn/n6758823/n6758844/n10518102/n10518147/c10565180/content.html",
    "published_on": "2024-06-25",
    "verified_on": VERIFIED_ON,
    "version": "嫦娥六号返回着陆当日通报",
    "used_sections": "返回日期、着陆地点和任务结果",
}]

GDP_SOURCE = """国内生产总值最终核实公告发布日期为2025年12月26日。

2024年GDP现价总量为1348066亿元。

2024年GDP按不变价格计算的同比增速为5.0%。

2024年第一产业增加值为91636亿元。

2024年第二产业增加值为490305亿元。

2024年第三产业增加值为766125亿元。

2024年GDP最终核实总量比初步核算减少1018亿元。"""

GDP_DRAFT = """国内生产总值最终核实公告发布日期为2025年12月27日。

2024年GDP现价总量为134.9084万亿元。

2024年GDP按不变价格计算的同比增速为6.0%。

2024年第一产业增加值为9.1636万亿元。

2024年第二产业增加值为490305亿元。

2024年第三产业增加值为766125亿元。

2024年GDP最终核实总量比初步核算减少1018亿元。

我国GDP统计精度位居全球第一。"""

GDP_CLEAN = GDP_SOURCE.replace("1348066亿元", "134.8066万亿元").replace("91636亿元", "9.1636万亿元")

MOON_SOURCE = """嫦娥六号探测器发射入轨日期为2024年5月3日。

嫦娥六号返回器着陆日期为2024年6月25日。

嫦娥六号返回器着陆地点为内蒙古四子王旗预定区域。

嫦娥六号月球样品交接日期为2024年6月28日。

嫦娥六号任务采集月球样品质量为1935.3克。

嫦娥六号任务完成月球背面采样返回。"""

MOON_DRAFT = MOON_SOURCE.replace("2024年5月3日", "2024年5月4日").replace(
    "2024年6月25日", "2024年6月26日").replace("1935.3克", "1935.3千克") + "\n\n该任务的样品保存技术位居全球第一。"
MOON_CLEAN = MOON_SOURCE.replace("1935.3克", "1.9353千克")

SAMPLE_CASES = {
    "gdp_2024_final": {
        "id": "gdp_2024_final", "label": "官方统计 · 2024年GDP最终核实", "kind": "official_facts",
        "source": GDP_SOURCE, "draft": GDP_DRAFT, "clean": GDP_CLEAN, "sources": GDP_SOURCES,
        "note": "以最终核实公告为依据，核对发布日期、统计版本、增速和金额单位。输入资料为项目整理的事实卡片，非官方原文全文。",
        "injected_errors": [
            {"draft_quote": "2025年12月27日", "correct": "2025年12月26日", "type": "日期错误"},
            {"draft_quote": "134.9084万亿元", "correct": "134.8066万亿元（1348066亿元）", "type": "混用初步核算与最终核实版本"},
            {"draft_quote": "6.0%", "correct": "5.0%", "type": "增速错误"},
            {"draft_quote": "全球第一", "correct": "提供的资料未支持统计精度排名", "type": "无依据的排名表述"},
        ],
    },
    "change6_2024": {
        "id": "change6_2024", "label": "航天报道 · 嫦娥六号采样返回", "kind": "official_facts",
        "source": MOON_SOURCE, "draft": MOON_DRAFT, "clean": MOON_CLEAN, "sources": MOON_SOURCES,
        "note": "核对发射、返回与样品交接日期，以及样品质量的克/千克换算。输入资料为项目整理的事实卡片，非官方原文全文。",
        "injected_errors": [
            {"draft_quote": "2024年5月4日", "correct": "2024年5月3日", "type": "发射日期错误"},
            {"draft_quote": "2024年6月26日", "correct": "2024年6月25日", "type": "着陆日期错误"},
            {"draft_quote": "1935.3千克", "correct": "1935.3克（1.9353千克）", "type": "质量单位错误"},
            {"draft_quote": "全球第一", "correct": "提供的资料未支持样品保存技术排名", "type": "无依据的排名表述"},
        ],
    },
}


def sample_metadata(case_id: str, source: str, draft: str) -> dict:
    """Never attach official provenance to a source modified by the user."""
    case = SAMPLE_CASES.get(case_id)
    if not case or source != case["source"]:
        return {}
    draft_kind = "人为注错测试稿" if draft == case["draft"] else "一致稿测试文本" if draft == case["clean"] else "用户修改稿件"
    return {
        "case_id": case_id, "name": case["label"], "source_type": case["kind"],
        "source_form": "公开事实整理稿（非官方原文全文）" if case["sources"] else "虚构演示资料",
        "draft_type": draft_kind, "sources": deepcopy(case["sources"]),
        "note": "测试稿由项目构建，不是官方机构发表的新闻稿；引文逐字校验针对输入的事实整理稿，网页出处经人工核对；核对结果不代表机构背书或真实编辑业务准确率。",
    }
