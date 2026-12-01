"""Measure a checker instead of trusting it.

Precision, recall and false-alarm counts are computed against the annotations in
``evalset.py``. Two matching conventions are reported side by side, because they
answer different questions:

* 检出 treats only 存在冲突 / 证据不足 as a finding. "待人工核实" is an honest
  admission of ignorance, not a detection, and must not inflate recall.
* 提示 counts any non-supported finding that overlaps the annotation, i.e. how
  often the tool pointed a human at the right place.
"""
from __future__ import annotations

import json
import time

from checker import CONFLICT, REVIEW, SUPPORTED, UNSUPPORTED, Report
from evalmatching import MIN_IOU, SCORER_VERSION, match_report

DECISIVE = (CONFLICT, UNSUPPORTED)


def locate(draft: str, quote: str, occurrence: int = 1) -> tuple[int, int] | None:
    start = -1
    for _ in range(max(1, occurrence)):
        start = draft.find(quote, start + 1)
        if start < 0:
            return None
    return start, start + len(quote)


def _overlaps(finding, span: tuple[int, int]) -> bool:
    return finding.start < span[1] and finding.end > span[0]


def _locate_ok(report: Report) -> bool:
    return all(report.draft[f.start:f.end] == f.draft_quote for f in report.findings)


def score_report(report: Report, annotations: list[dict]) -> dict:
    return {
        **match_report(report, annotations),
        "findings": len(report.findings), "elapsed": report.elapsed_seconds,
        "locate_ok": _locate_ok(report),
        "status_counts": _count(report)[0],
    }


def _count(report: Report) -> tuple[dict, int]:
    counts = {}
    for finding in report.findings:
        counts[finding.status] = counts.get(finding.status, 0) + 1
    return counts, sum(counts.values())


def run_evalset(run, cases: list[dict], verbose: bool = False) -> dict:
    """``run(source, draft) -> Report`` is the checker under test."""
    rows = []
    started = time.perf_counter()
    for case in cases:
        report = run(case["source"], case["draft"])
        row = {"id": case["id"], "label": case["label"], "kind": case["kind"]}
        row.update(score_report(report, case["annotations"]))
        if verbose:
            print(f"  {case['id']}: 检出 {row['detected']}/{row['annotations']} · 误报 {row['false_alarms']}")
        clean_report = run(case["source"], case["clean"]) if case.get("clean") else None
        row["bad_report"] = report.to_dict()
        row["clean_report"] = clean_report.to_dict() if clean_report else None
        row["annotations_detail"] = case["annotations"]
        row["documents"] = 1 + int(clean_report is not None)
        row["clean_elapsed"] = clean_report.elapsed_seconds if clean_report else 0
        row["clean_reviews"] = sum(f.status == REVIEW for f in clean_report.findings) if clean_report else 0
        row["clean_findings"] = len(clean_report.findings) if clean_report else 0
        row["clean_false_alarms"] = (sum(1 for f in clean_report.findings if f.status in DECISIVE)
                                     if clean_report else 0)
        rows.append(row)
    total = _aggregate(rows)
    total["wall_seconds"] = round(time.perf_counter() - started, 2)
    return {"scorer_version": SCORER_VERSION, "matching": {
        "one_to_one": True, "status_and_category_required": True,
        "minimum_span_iou": MIN_IOU, "conflict_requires_verbatim_evidence": True,
        "note": "结构化匹配不证明推理正确，判断理由仍需人工复核；不是业务准确率。"},
        "rows": rows, "aggregate": total}


def _aggregate(rows: list[dict]) -> dict:
    annotations = sum(r["annotations"] for r in rows)
    detected = sum(r["detected"] for r in rows)
    flagged = sum(r["flagged"] for r in rows)
    false_alarms = sum(r["false_alarms"] for r in rows)
    clean_findings = sum(r["clean_findings"] for r in rows)
    clean_fa = sum(r["clean_false_alarms"] for r in rows)
    # A false alarm on a clean document is still a false positive.
    all_false_alarms = false_alarms + clean_fa
    precision = detected / (detected + all_false_alarms) if detected + all_false_alarms else 0.0
    recall = detected / annotations if annotations else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "cases": len(rows), "annotations": annotations, "detected": detected,
        "flagged": flagged, "false_alarms": all_false_alarms,
        "error_draft_false_alarms": false_alarms,
        "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
        "flag_rate": round(flagged / annotations, 4) if annotations else 0.0,
        "clean_controls": sum(bool(r.get("clean_report", r.get("clean_findings"))) for r in rows),
        "documents": sum(r.get("documents", 2) for r in rows), "clean_findings": clean_findings,
        "clean_false_alarms": clean_fa,
        "clean_false_alarm_rate": round(sum(r["clean_false_alarms"] > 0 for r in rows) / len(rows), 4) if rows else 0.0,
        "clean_review_items": sum(r.get("clean_reviews", 0) for r in rows),
        "locate_ok": all(r["locate_ok"] for r in rows),
        "avg_seconds": round(sum(r["elapsed"] + r.get("clean_elapsed", 0) for r in rows)
                             / max(1, sum(r.get("documents", 2) for r in rows)), 3),
    }


def by_kind(rows: list[dict]) -> list[dict]:
    """Split official vs synthetic so a rule engine's blind spot is visible."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["kind"], []).append(row)
    table = []
    for kind, items in groups.items():
        agg = _aggregate([{**item, "elapsed": item["elapsed"]} for item in items])
        table.append({"kind": kind, **agg})
    return table


def to_markdown(result: dict, title: str) -> str:
    agg = result["aggregate"]
    lines = [f"# {title}", "",
             f"计分器 {result.get('scorer_version', SCORER_VERSION)}：状态、类别、定位及证据校验后，一对一匹配；"
             "一致稿误报也计入精确率分母。结构化匹配不等于真实业务准确率。", "",
             f"用例 {agg['cases']} 个，预标注错误 {agg['annotations']} 处，"
             f"一致稿负样本 {agg['clean_controls']} 个。", "",
             "| 指标 | 数值 |", "|---|---|",
             f"| 检出（存在冲突 / 证据不足） | {agg['detected']} / {agg['annotations']} |",
             f"| 精确率 | {agg['precision']:.1%} |",
             f"| 召回率 | {agg['recall']:.1%} |",
             f"| F1 | {agg['f1']:.1%} |",
             f"| 全部误报（含一致稿） | {agg['false_alarms']} |",
             f"| 一致稿误报 | {agg['clean_false_alarms']} 项 / {agg['clean_controls']} 个负样本 |",
             f"| 引用定位逐字自洽 | {'全部通过' if agg['locate_ok'] else '存在偏差'} |",
             f"| 单篇平均耗时 | {agg['avg_seconds']:.2f} 秒 |", "",
             "## 按用例类型分组", "",
             "| 类型 | 用例 | 预标注 | 检出 | 召回率 | 精确率 |", "|---|---|---|---|---|---|"]
    for group in by_kind(result["rows"]):
        name = "官方事实" if group["kind"] == "official" else "合成语义探针"
        lines.append(f"| {name} | {group['cases']} | {group['annotations']} | {group['detected']} | "
                     f"{group['recall']:.1%} | {group['precision']:.1%} |")
    lines += ["", "## 逐用例明细", "",
              "| 用例 | 类型 | 预标注 | 检出 | 提示 | 误报 | 一致稿误报 |", "|---|---|---|---|---|---|---|"]
    for row in result["rows"]:
        lines.append(f"| {row['label']} | {'官方事实' if row['kind'] == 'official' else '合成探针'} | "
                     f"{row['annotations']} | {row['detected']} | {row['flagged']} | "
                     f"{row['false_alarms']} | {row['clean_false_alarms']} |")
    return "\n".join(lines) + "\n"


def dump(result: dict, path) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
