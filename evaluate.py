"""Reproduce the quality table quoted in the submission.

    python evaluate.py --mode rule
    python evaluate.py --mode agent  --base-url https://…/v1 --api-key … --model …
    python evaluate.py --mode hybrid --base-url https://…/v1 --api-key … --model …

Writes ``data/eval_<mode>.json`` and ``data/eval_<mode>.md``. Model modes call a
real endpoint and cost real tokens; the run's own token count is printed so a
number can be priced instead of guessed.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import check_hybrid, run_agent
from baseline import check_direct
from challenge_set import challenge_cases, manifest
from checker import CheckError, check_local
from evalkit import dump, run_evalset, to_markdown
from evalset import describe, eval_cases

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="在有据审校评测集上测量检出质量")
    parser.add_argument("--mode", choices=["rule", "direct", "agent", "hybrid"], default="rule")
    parser.add_argument("--dataset", choices=["regression", "challenge"], default="regression")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--base-url", default=os.environ.get("YOUJU_API_BASE_URL", ""))
    parser.add_argument("--api-key", default=os.environ.get("YOUJU_API_KEY", ""))
    parser.add_argument("--model", default=os.environ.get("YOUJU_MODEL", ""))
    parser.add_argument("--no-json-mode", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 个用例，便于试调用")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    cases = eval_cases() if args.dataset == "regression" else challenge_cases()
    if args.limit < 0:
        parser.error("--limit 不能为负数")
    if args.limit:
        cases = cases[:args.limit]
    import hashlib
    import json
    meta = {"dataset": args.dataset, "cases": len(cases),
            "official_cases": sum(c["kind"] == "official" for c in cases),
            "synthetic_cases": sum(c["kind"] != "official" for c in cases),
            "annotated_errors": sum(len(c["annotations"]) for c in cases),
            "clean_controls": sum(bool(c.get("clean")) for c in cases),
            "dataset_sha256": hashlib.sha256(json.dumps(cases, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
            "limitations": "已用于开发或验收的受控样例，非独立业务盲测；结构化匹配仍需人工审查推理。",
            "partial": bool(args.limit)}

    if args.mode == "rule":
        run = check_local
        label = "本地规则"
        usage = {}
    else:
        from llm import LLMClient
        try:
            client = LLMClient(args.base_url, args.api_key, args.model, json_mode=not args.no_json_mode)
        except CheckError as exc:
            print(f"无法初始化模型客户端：{exc}", file=sys.stderr)
            return 2
        runner = {"direct": check_direct, "agent": run_agent, "hybrid": check_hybrid}[args.mode]
        run = lambda source, draft: runner(source, draft, client)
        label = {"direct": "单次模型基线", "agent": "智能体 · 纯模型", "hybrid": "智能体 · 混合"}[args.mode]

    if not args.quiet:
        print(f"评测模式：{label}")
        print(f"用例 {meta['cases']} 个 · 预标注错误 {meta['annotated_errors']} 处 · "
              f"一致稿负样本 {meta['clean_controls']} 个（官方 {meta['official_cases']} / 合成 {meta['synthetic_cases']}）")

    try:
        result = run_evalset(run, cases, verbose=not args.quiet)
    except CheckError as exc:
        print(f"评测中断：{exc}", file=sys.stderr)
        return 3

    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    result["meta"] = {"mode": args.mode, "label": label, "run_at": stamp,
                      "model": args.model or "—", **meta}
    if args.mode != "rule":
        result["meta"]["usage"] = client.usage()
        result["meta"]["usage_per_document"] = {
            key: round(value / max(1, result["aggregate"]["documents"]), 2) if isinstance(value, int) else value
            for key, value in client.usage().items()}

    markdown = to_markdown(result, f"有据审校 · 检出质量评测（{label}）")
    suffix = "" if args.dataset == "regression" else "_challenge"
    suffix += f"_first{len(cases)}" if args.limit else ""
    out_json = args.output_dir / f"eval_{args.mode}{suffix}.json"
    out_md = args.output_dir / f"eval_{args.mode}{suffix}.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    dump(result, out_json)
    out_md.write_text(f"<!-- 生成时间 {stamp} · 模式 {label} -->\n\n{markdown}", encoding="utf-8")

    if not args.quiet:
        print()
        print(markdown)
        if result["meta"].get("usage"):
            print("模型用量：", result["meta"]["usage"])
            print("单篇平均：", result["meta"]["usage_per_document"])
        print(f"已写入 {out_json.name} 与 {out_md.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
