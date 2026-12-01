"""Replay one recorded agent run without spending a model call.

评审或访客通常没有可用的 API Key。为了让智能体的六步流水线在没有密钥时也能被看见，
这里保存一次真实运行（真实模型、真实词元用量、真实引文校验结果）的报告快照。
它只做读取与展示，不发起任何网络请求，也不会被误当成"现场推断"——
界面上必须同时标注记录时间与所用模型。
"""
from __future__ import annotations

import json
from pathlib import Path

from agent import AgentStep
from checker import Evidence, Finding, Passage, Report

DEMO_PATH = Path(__file__).resolve().parent / "data" / "demo_report.json"


def save_demo(report: Report, note: str, path: Path = DEMO_PATH) -> Path:
    payload = {"note": note, "recorded_at": report.created_at, "model": report.model,
               "report": report.to_dict()}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def load_demo(path: Path = DEMO_PATH) -> tuple[Report | None, dict]:
    """Return (report, meta). A missing or malformed snapshot degrades to (None, {})."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        raw = payload["report"]
        findings = [Finding(id=f["id"], start=f["start"], end=f["end"], draft_quote=f["draft_quote"],
                            category=f["category"], status=f["status"], explanation=f["explanation"],
                            suggestion=f.get("suggestion", ""),
                            evidence=[Evidence(e["source_id"], e["quote"]) for e in f.get("evidence", [])],
                            method=f.get("method", ""), human_review=f.get("human_review", "待复核"))
                    for f in raw["findings"]]
        report = Report(id=raw["id"], created_at=raw["created_at"], mode=raw["mode"], source=raw["source"],
                        draft=raw["draft"], fingerprint=raw["fingerprint"], findings=findings,
                        passages=[Passage(p["id"], p["text"]) for p in raw["passages"]],
                        elapsed_seconds=float(raw.get("elapsed_seconds", 0)),
                        warnings=list(raw.get("warnings", [])), model=raw.get("model", ""),
                        sample_metadata=dict(raw.get("sample_metadata", {})),
                        trace=[AgentStep(**step) for step in raw.get("trace", [])],
                        usage=dict(raw.get("usage", {})), agent_metrics=dict(raw.get("agent_metrics", {})))
    except (OSError, ValueError, KeyError, TypeError):
        return None, {}
    archive_warning = (f"示例运行记录：{raw.get('created_at', '')[:10]} 用 {raw.get('model', '')} 实际跑出的结果，"
                       "载入时没有发起模型调用。词元用量、耗时与引文校验均为那一次的真实读数。")
    if archive_warning not in report.warnings:
        report.warnings.append(archive_warning)
    meta = {"note": payload.get("note", ""), "recorded_at": payload.get("recorded_at", ""),
            "model": payload.get("model", "")}
    return report, meta
