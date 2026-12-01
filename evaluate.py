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
from checker import CheckError, check_local
from evalkit import dump, run_evalset, to_markdown
from evalset import describe, eval_cases

ROOT = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description="在有据审校评测集上测量检出质量")
    parser.add_argument("--mode", choices=["rule", "agent", "hybrid"], default="rule")
    parser.add_argument("--base-url", default=os.environ.get("YOUJU_API_BASE_URL", ""))
    parser.add_argument("--api-key", default=os.environ.get("YOUJU_API_KEY", ""))
    parser.add_argument("--model", default=os.environ.get("YOUJU_MODEL", ""))
    parser.add_argument("--no-json-mode", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 个用例，便于试调用")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    cases = eval_cases()
    if args.limit:
        cases = cases[:args.limit]
    meta = describe()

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
        run = (lambda source, draft: run_agent(source, draft, client)) if args.mode == "agent" \
            else (lambda source, draft: check_hybrid(source, draft, client))
        label = "智能体 · 纯模型" if args.mode == "agent" else "智能体 · 混合"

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
            key: round(value / max(1, len(cases))) if isinstance(value, int) else value
            for key, value in client.usage().items()}

    markdown = to_markdown(result, f"有据审校 · 检出质量评测（{label}）")
    out_json = ROOT / "data" / f"eval_{args.mode}.json"
    out_md = ROOT / "data" / f"eval_{args.mode}.md"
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
