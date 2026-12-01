"""Self-contained, escaped reports. No API configuration is exported."""
import csv
from html import escape
from io import StringIO
import json
from urllib.parse import urlsplit

from checker import CONFLICT, REVIEW, UNSUPPORTED, Report


def csv_safe(value: str) -> str:
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r")) else value


def export_csv(report: Report) -> bytes:
    out = StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["编号", "状态", "类别", "稿件片段", "判断理由", "原文证据", "建议", "人工复核", "核对方式"])
    for finding in report.findings:
        evidence = "\n".join(f"[{e.source_id}] {e.quote}" for e in finding.evidence)
        writer.writerow([csv_safe(v) for v in (finding.id, finding.status, finding.category, finding.draft_quote,
                         finding.explanation, evidence, finding.suggestion, finding.human_review, finding.method)])
    return out.getvalue().encode("utf-8-sig")


def export_json(report: Report) -> bytes:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")


def highlighted_draft(report: Report, focused: str | None = None) -> str:
    # Split at every span boundary to preserve correct markup for overlapping claims.
    boundaries = sorted({0, len(report.draft), *[v for f in report.findings for v in (f.start, f.end)]})
    parts = []
    priority = {CONFLICT: 4, UNSUPPORTED: 3, REVIEW: 2, "原文支持": 1}
    for start, end in zip(boundaries, boundaries[1:]):
        active = [f for f in report.findings if f.start <= start and f.end >= end]
        text = escape(report.draft[start:end])
        if active:
            active.sort(key=lambda f: (f.id == focused, priority.get(f.status, 0)), reverse=True)
            f = active[0]
            css = {CONFLICT: "conflict", UNSUPPORTED: "unsupported", REVIEW: "review"}.get(f.status, "supported")
            css += " focused" if any(item.id == focused for item in active) else ""
            text = f'<mark class="{css}" title="{escape(f.status + " · " + f.category, quote=True)}">{text}</mark>'
        parts.append(text)
    return '<div class="draft-paper">' + "".join(parts).replace("\n", "<br>") + "</div>"


def trace_table(report: Report) -> str:
    """Render the agent trace, so a reader can see how a conclusion was reached."""
    steps = [step.to_dict() if hasattr(step, "to_dict") else step for step in report.trace]
    if not steps:
        return ""
    rows = "".join(
        f'<tr><td>{escape(str(step.get("stage", "")))}</td>'
        f'<td>{escape(str(step.get("detail", "")))}</td>'
        f'<td class="num">{step.get("total", 0)}</td>'
        f'<td class="num">{step.get("ok", 0)}</td>'
        f'<td class="num">{step.get("elapsed", 0)} s</td></tr>' for step in steps)
    usage = ""
    if report.usage:
        usage = (f'<p class="meta">模型调用 {report.usage.get("calls", 0)} 次 · '
                 f'输入 {report.usage.get("prompt_tokens", 0):,} 词元 · '
                 f'输出 {report.usage.get("completion_tokens", 0):,} 词元</p>')
    return ('<section><h2>智能体执行轨迹</h2>'
            '<table><thead><tr><th>阶段</th><th>动作</th><th>条目</th><th>通过</th><th>耗时</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>{usage}</section>')


def export_html(report: Report) -> bytes:
    cards = []
    for f in report.findings:
        evidence = "".join(f'<blockquote><b>[{escape(e.source_id)}]</b> {escape(e.quote)}</blockquote>' for e in f.evidence)
        cards.append(f'<article><p class="tag">{escape(f.id)} · {escape(f.status)} · {escape(f.category)} · {escape(f.human_review)}</p>'
                     f'<h3>{escape(f.draft_quote)}</h3><p>{escape(f.explanation)}</p>{evidence}'
                     f'<p>{escape(f.suggestion)}</p></article>')
    source = "".join(f'<p><b>[{escape(p.id)}]</b> {escape(p.text)}</p>' for p in report.passages)
    warnings = "".join(f"<li>{escape(w)}</li>" for w in report.warnings if str(w).strip())
    provenance = ""
    if report.sample_metadata:
        meta = report.sample_metadata
        items = []
        for item in meta.get("sources", []):
            url = str(item.get("url", ""))
            title = escape(str(item.get("title", "")))
            if urlsplit(url).scheme in ("http", "https"):
                title = f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{title}</a>'
            items.append(f'<li>{title}<br>{escape(str(item.get("publisher", "")))} · 发布 {escape(str(item.get("published_on", "")))} · 核验 {escape(str(item.get("verified_on", "")))}<br>{escape(str(item.get("version", "")))}</li>')
        provenance = f'<section><h2>资料出处与测试稿说明</h2><p>{escape(str(meta.get("name", "")))} · {escape(str(meta.get("source_form", "")))} · {escape(str(meta.get("draft_type", "")))}</p><p>{escape(str(meta.get("note", "")))}</p><ul>{"".join(items)}</ul></section>'
    result = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>有据审校 · 核对报告</title>
<style>body{{font:16px/1.8 system-ui,sans-serif;background:#f5f7fb;color:#17283e;margin:0;padding:32px}}
main{{max-width:1000px;margin:auto}}h1{{font-size:32px}}article,.draft-paper{{background:white;border:1px solid #dce4ed;border-radius:12px;padding:22px;margin:16px 0;overflow-wrap:anywhere}}
.tag{{color:#087f8c}}blockquote{{border-left:3px solid #087f8c;padding:12px;background:#f2f8f8;margin:12px 0}}
mark{{border-radius:3px;padding:1px 2px}}.conflict{{background:#ffe1e4}}.unsupported{{background:#fff0c7}}.review{{background:#e1edff}}.supported{{background:#dff4eb}}
table{{width:100%;border-collapse:collapse;background:white;border:1px solid #dce4ed;border-radius:12px;overflow:hidden}}
th,td{{text-align:left;padding:9px 12px;border-bottom:1px solid #edf1f6;vertical-align:top}}
th{{font-weight:500;color:#53657a;font-size:13px}}.num{{text-align:right;font-variant-numeric:tabular-nums}}
.meta{{color:#53657a}}@media print{{body{{padding:0;background:white}}article{{break-inside:avoid}}}}</style></head>
<body><main><p class="tag">有据 · EDITORIAL CHECK</p><h1>稿件核对报告</h1>
<p class="meta">北京时间 {escape(report.created_at)} · {escape(report.mode)} · {len(report.findings)} 项 · {report.elapsed_seconds} 秒</p>
<p class="meta">{escape(report.model)}</p>{provenance}{trace_table(report)}<h2>稿件标注</h2>{highlighted_draft(report)}
<h2>核对清单</h2>{''.join(cards) or '<p>本轮没有有效核对项，不代表稿件没有问题。</p>'}
<h2>原始资料快照</h2>{source}<h2>核对范围与限制</h2><ul>{warnings}</ul>
<p class="meta">本报告仅核对稿件与所提供资料的一致性；原始资料的真实性和发布决定由人工确认。</p></main></body></html>'''
    return result.encode("utf-8")
