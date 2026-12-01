"""Run with: python -m streamlit run app.py"""
from collections import Counter
import json
from html import escape
import os
from pathlib import Path

import streamlit as st

from agent import check_hybrid, run_agent
from checker import (CONFLICT, MAX_DRAFT, MAX_SOURCE, REVIEW, SUPPORTED, UNSUPPORTED,
                     CheckError, check_local, check_model, fingerprint)
from demo import load_demo
from evalmatching import SCORER_VERSION
from exporters import export_csv, export_html, export_json, highlighted_draft
from files import read_document
from llm import LLMClient
from real_samples import SAMPLE_CASES, sample_metadata

ROOT = Path(__file__).resolve().parent
MODE_RULE, MODE_HYBRID, MODE_AGENT = "本地规则", "智能体 · 混合", "智能体 · 纯模型"
MODE_NOTES = {
    MODE_RULE: "无需 API Key，数字、单位、日期与逐字引语按规则核对。人物归属、否定等语义问题可能漏检，需人工复核。",
    MODE_HYBRID: "确定性引擎判硬事实，智能体判语义；每条智能体结论都要通过原文逐字复核，否则降级。推荐用于发布前定稿。",
    MODE_AGENT: "全部核对项由智能体完成：先抽断言，再限定证据判定。可看到每条结论的引文校验结果。",
}
st.set_page_config(page_title="有据审校 · 稿件核对助手", page_icon="🔎", layout="wide")
st.markdown(f"<style>{(ROOT / 'styles.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def setting(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    if value is not None:
        return value
    try:
        return str(st.secrets.get(name, default))
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return default


def reset_report():
    st.session_state.pop("report", None)
    st.session_state.pop("run_error", None)


def set_sample(clean: bool = False):
    case_id = st.session_state.get("sample_case_choice", "gdp_2024_final")
    case = SAMPLE_CASES[case_id]
    st.session_state.source_text = case["source"]
    st.session_state.draft_text = case["clean"] if clean else case["draft"]
    st.session_state.loaded_case_id = case_id
    reset_report()
    st.session_state.sample_loaded = True
    st.session_state.pop("demo_meta", None)
    # Recreate upload widgets so re-selecting the same file fires on_change.
    st.session_state.upload_generation += 1


def load_demo_report():
    """Replay a recorded agent run so the pipeline stays visible without an API key."""
    report, meta = load_demo()
    if report is None:
        st.session_state.run_error = "示例报告缺失，可改用「载入问题稿样例」配合自己的模型服务运行。"
        return
    st.session_state.source_text = report.source
    st.session_state.draft_text = report.draft
    st.session_state["selected_mode"] = report.mode
    st.session_state.loaded_case_id = report.sample_metadata.get("case_id", "")
    st.session_state.sample_loaded = bool(report.sample_metadata)
    st.session_state.upload_generation += 1
    st.session_state.report = report
    st.session_state.demo_meta = meta
    st.session_state.pop("run_error", None)


def clear_inputs():
    st.session_state.source_text = ""
    st.session_state.draft_text = ""
    st.session_state.sample_loaded = False
    st.session_state.upload_generation += 1
    reset_report()
    st.session_state.pop("demo_meta", None)


def import_file(upload_key: str, target_key: str, limit: int):
    upload = st.session_state.get(upload_key)
    if upload is None:
        return
    try:
        text = read_document(upload.getvalue(), upload.name, limit)
        st.session_state[target_key] = text
        st.session_state.sample_loaded = False
        st.session_state.pop("upload_error", None)
    except CheckError as exc:
        st.session_state.upload_error = str(exc)


for key, default in (("source_text", ""), ("draft_text", ""), ("upload_generation", 0), ("sample_loaded", False)):
    if key not in st.session_state:
        st.session_state[key] = default

with st.sidebar:
    st.markdown('<div class="brand">有据<span>审校</span></div><div class="brand-sub">让每一处判断，都能回到原文。</div>', unsafe_allow_html=True)
    selected_mode = st.radio("核对方式", [MODE_RULE, MODE_HYBRID, MODE_AGENT], key="selected_mode")
    st.caption(MODE_NOTES[selected_mode])
    with st.expander("模型服务设置", expanded=selected_mode != MODE_RULE):
        api_base = st.text_input("API Base URL", value=setting("YOUJU_API_BASE_URL"), placeholder="https://你的服务地址/v1", key="api_base")
        model = st.text_input("模型名称", value=setting("YOUJU_MODEL"), placeholder="填写服务商提供的模型 ID", key="model_name")
        api_key = st.text_input("API Key", value=setting("YOUJU_API_KEY"), type="password", key="api_key")
        json_mode = st.checkbox("使用 JSON 输出模式", value=True, help="服务不支持 response_format 时，可关闭后重试。")
        st.caption("兼容 Chat Completions 接口；本机模型可使用 localhost 地址。页面填写的密钥只保存在当前会话。")
    st.divider()
    st.markdown("**快速体验**")
    st.selectbox("样例资料", list(SAMPLE_CASES), format_func=lambda case_id: SAMPLE_CASES[case_id]["label"], key="sample_case_choice")
    st.button("载入问题稿样例", on_click=set_sample, key="sample_bad", width="stretch")
    st.button("载入一致稿样例", on_click=set_sample, kwargs={"clean": True}, key="sample_clean", width="stretch")
    st.caption("两组演示资料均依据官方公开事实整理，问题稿为人为注错的测试文本。")
    st.divider()
    st.markdown("**不需要密钥**")
    st.button("载入智能体示例报告", on_click=load_demo_report, key="sample_demo", width="stretch",
              help="一次真实运行的报告快照，含六步执行轨迹与词元用量；载入不会产生任何模型调用费用。")
    st.caption("示例报告为真实模型的实际运行记录，用于在没有密钥时查看智能体的判定与引文校验过程。")
    st.divider()
    st.caption("原始资料 ≤ 40,000 字\n\n稿件 ≤ 10,000 字 / 60 个句段\n\n单文件 ≤ 4 MiB；PDF ≤ 40 页")
    st.caption("本版按单人本地使用设计；会话记录在刷新或重启后可能清除，请及时导出。")

hero, status_col = st.columns([5, 1.5])
with hero:
    st.markdown('<p class="eyebrow">有据 · EDITORIAL CHECK</p>', unsafe_allow_html=True)
    st.title("发布之前，核对每一处事实。")
    st.markdown('<p class="hero-note">对照原始资料，核查稿件中的数字、日期与引语。查看证据、记录复核，再带着依据完成发布。</p>', unsafe_allow_html=True)
with status_col:
    st.markdown(f'<div style="padding-top:42px"><span class="pill">{escape(selected_mode)}</span></div>', unsafe_allow_html=True)

workspace, guide, validation = st.tabs(["核对工作台", "使用与核对说明", "验证与边界"])
with validation:
    st.subheader("可复现的验证记录")
    st.write("同一份 7 组、13 处人为注错的问题稿，加上 7 个一致稿负样本，用同一套计分规则跑四种模式。"
             "结构化匹配不等于真实编辑工作的准确率。")
    rows = []
    for filename, label in [("eval_rule.json", "本地规则"), ("eval_direct.json", "单次模型"),
                            ("eval_agent.json", "智能体 · 纯模型"), ("eval_hybrid.json", "智能体 · 混合")]:
        path = ROOT / "data" / filename
        if not path.exists():
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("scorer_version") != SCORER_VERSION:
            continue
        agg = result["aggregate"]
        rows.append({"模式": label,
                     "检出": f"{agg['detected']} / {agg['annotations']}",
                     "精确率": f"{agg['precision']:.1%}",
                     "召回率": f"{agg['recall']:.1%}",
                     "F1": f"{agg['f1']:.1%}",
                     "误报": agg["false_alarms"],
                     "一致稿误报": f"{agg['clean_false_alarms']} / {agg['clean_controls']}",
                     "平均耗时": "<0.1 秒" if agg["avg_seconds"] < 0.05 else f"{agg['avg_seconds']:.1f} 秒"})
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(f"数据集 7 组 / 13 处标注 / 7 个一致稿负样本；计分器 {SCORER_VERSION} 按状态、类别、"
                   "定位与引文校验做一对一匹配，一致稿误报计入精确率分母。")
        with st.expander("查看原始记录"):
            for filename, label in [("eval_rule.json", "本地规则"), ("eval_direct.json", "单次模型"),
                                    ("eval_agent.json", "智能体 · 纯模型"), ("eval_hybrid.json", "智能体 · 混合")]:
                path = ROOT / "data" / filename
                if path.exists():
                    st.download_button(f"下载{label}完整记录", path.read_bytes(), filename,
                                       "application/json", key=f"eval_{filename}")
    st.markdown("**这三件事同一次运行里没有做**")
    st.write("评测集只有 7 组，规模小；问题稿是人为注错，不等同于真实稿件中的错误分布；"
             "混合模式仍有 1 处漏检和 4 项误报，误报来自规则与智能体各报一次同一处问题。"
             "真实编辑试用与独立盲测尚未开展。")
with guide:
    st.subheader("一次核对，四个步骤")
    st.markdown("1. 准备你有权使用的原始资料，以及需要发布的稿件。\n2. 选择核对方式：本地规则、智能体·混合或智能体·纯模型，点击开始核对。\n3. 逐项查看证据，将结论标记为已确认、已修订或误报。\n4. 导出 HTML 报告、CSV 清单或 JSON 数据。")
    st.markdown("**三种核对方式的分工**")
    st.markdown("- **本地规则**：核对数字、日期、单位与逐字引语，不产生模型调用费；仍可能匹配错误或遗漏语义问题。\n- **智能体 · 混合（推荐）**：数字与日期由规则判断，人物归属、否定、范围等由智能体判断。语义项与数字位置重叠时独立保留。\n- **智能体 · 纯模型**：全部核对项由智能体完成，便于比较表现与成本。")
    st.markdown("**如何理解结果**")
    st.markdown("- **存在冲突**：在对应上下文中发现不一致，需要人工确认。\n- **证据不足**：提供的资料未支持相关表述，不等于该表述虚假。\n- **待人工核实**：匹配有歧义、引文无效，或超出当前核对能力。\n- **原文支持**：本条核对项有资料依据；原始资料本身的真实性仍由人工确认。")
    st.markdown("**本版范围**")
    st.write("支持粘贴文本、TXT、Markdown 和文本型 PDF。扫描件需先做 OCR。当前采用短文整批核对，有明确的字数与句段上限，超限时会提示拆分，不会静默截断。")
    st.write("本地规则属于确定性辅助工具，不能充分判断人物职务、否定、引语归属和复杂语义。大模型模式会验证每条引文的段落 ID 和逐字出处，但这种验证不能保证推理正确或覆盖全部事实。结果应由编辑复核。")
    st.write("修改稿件或切换核对方式后，旧结果会暂时隐藏，重新核对后才能导出。人工复核状态保存在当前会话，导出时一并保存。")

with workspace:
    if not st.session_state.source_text and not st.session_state.draft_text:
        cards = st.columns(3)
        for col, title, body in zip(cards, ["准备资料", "对照核验", "带着证据复核"], [
            "粘贴原文与稿件，或从左侧载入官方资料样例。", "核对具体事实，定位冲突、歧义和依据不足之处。", "逐项查看原文，记录人工结论并导出报告。"]):
            col.markdown(f'<div class="step-card"><b>{title}</b><p>{body}</p></div>', unsafe_allow_html=True)
    if st.session_state.get("sample_loaded"):
        loaded_id = st.session_state.get("loaded_case_id", "fictional_regression")
        active_metadata = sample_metadata(loaded_id, st.session_state.source_text, st.session_state.draft_text)
        if active_metadata:
            case = SAMPLE_CASES[loaded_id]
            st.caption(f"当前资料：{case['label']} · {active_metadata['draft_type']}。{case['note']}")
            if active_metadata["sources"]:
                with st.expander("查看官方出处、数据版本与测试稿说明", expanded=True):
                    for item in active_metadata["sources"]:
                        st.markdown(f"[{item['title']}]({item['url']})")
                        st.caption(f"发布机构：{item['publisher']} · 发布：{item['published_on']} · 来源核验：{item['verified_on']}")
                        st.write(item["version"])
                    st.write("左侧资料为根据公开事实编写的整理稿；右侧问题稿为本项目人为注错的测试文本，不能作为真实新闻发布。")
                    with st.expander("查看预先标注的注错清单"):
                        st.dataframe(case["injected_errors"], hide_index=True, width="stretch")
        else:
            st.caption("当前文本不是已核验的内置官方事实整理稿；可从左侧重新载入官方资料样例。")
    upload_error = st.session_state.pop("upload_error", None)
    if upload_error:
        st.error(upload_error)
    left, right = st.columns(2, gap="large")
    generation = st.session_state.upload_generation
    with left, st.container(border=True):
        st.subheader("原始资料")
        st.caption("放入用于核验的采访实录、通稿或业务资料。每段会自动编号。")
        source_upload_key = f"source_upload_{generation}"
        st.file_uploader("导入原始资料", type=["txt", "md", "pdf"], key=source_upload_key,
                         on_change=import_file, args=(source_upload_key, "source_text", MAX_SOURCE))
        st.text_area("原始资料文本", key="source_text", height=290, max_chars=MAX_SOURCE,
                     placeholder="粘贴原始资料，或点击左侧「载入问题稿样例」…", label_visibility="collapsed")
        st.caption(f"{len(st.session_state.source_text):,} 字 · 原文用于证据定位")
    with right, st.container(border=True):
        st.subheader("待核对稿件")
        st.caption("放入准备发布的内容。系统会保留文字位置，便于逐项查看。")
        draft_upload_key = f"draft_upload_{generation}"
        st.file_uploader("导入待核对稿件", type=["txt", "md", "pdf"], key=draft_upload_key,
                         on_change=import_file, args=(draft_upload_key, "draft_text", MAX_DRAFT))
        st.text_area("待核对稿件文本", key="draft_text", height=290, max_chars=MAX_DRAFT,
                     placeholder="粘贴需要核对的稿件…", label_visibility="collapsed")
        st.caption(f"{len(st.session_state.draft_text):,} 字 · 修改后请重新核对")
    run_col, clear_col, note_col = st.columns([1.4, 1, 3])
    start_check = run_col.button("开始核对", type="primary", key="run_check", width="stretch")
    clear_col.button("清空内容", on_click=clear_inputs, width="stretch")
    note_col.caption("判断依据限定于所提供资料；最终发布由人工确认。")
    if start_check:
        reset_report()
        try:
            with st.status("正在核对稿件…", expanded=True) as progress:
                st.write("整理资料与稿件，建立原文定位。")
                if selected_mode == MODE_RULE:
                    st.write("比较日期和数值，核对单位、引语及限定性表述。")
                    report = check_local(st.session_state.source_text, st.session_state.draft_text)
                else:
                    st.write("规划：把稿件拆成可逐条对照的断言。")
                    st.write("检索：为每条断言定位候选资料段落。")
                    st.write("判定与校验：在限定证据内下结论，再逐字复核引文。")
                    st.write("自修复：驳回项带原因重判，仍不合格的一律降级。")
                    if selected_mode == MODE_HYBRID:
                        report = check_hybrid(st.session_state.source_text, st.session_state.draft_text,
                                              LLMClient(api_base, api_key, model, json_mode=json_mode))
                    else:
                        report = run_agent(st.session_state.source_text, st.session_state.draft_text,
                                           LLMClient(api_base, api_key, model, json_mode=json_mode))
                if st.session_state.get("sample_loaded"):
                    report.sample_metadata = sample_metadata(st.session_state.get("loaded_case_id", ""), report.source, report.draft)
                st.session_state.report = report
                progress.update(label=f"核对完成 · {len(report.findings)} 项", state="complete", expanded=False)
        except CheckError as exc:
            st.session_state.run_error = str(exc)
            progress.update(label="本轮核对未完成", state="error", expanded=False)
    if st.session_state.get("run_error"):
        st.error(st.session_state.run_error)
    report = st.session_state.get("report")
    if report is not None and not hasattr(report, "sample_metadata"):
        # Keep an already-open browser session usable after this data upgrade.
        report.sample_metadata = {}
    stale = bool(report and report.fingerprint != fingerprint(st.session_state.source_text, st.session_state.draft_text, selected_mode))
    if stale:
        st.warning("内容或核对方式已变化，上一轮结果暂时隐藏。请重新核对后复核、导出。")
    if report and not stale:
        st.divider()
        st.subheader("核对结果")
        if report.mode == MODE_RULE:
            st.info("当前为本地规则核对：即使没有冲突，也不能排除发言人、否定、范围或因果关系错误。")
        counts = Counter(f.status for f in report.findings)
        for col, label, value in zip(st.columns(4), ["核对项", "存在冲突", "证据不足", "待人工核实"],
                                    [len(report.findings), counts[CONFLICT], counts[UNSUPPORTED], counts[REVIEW]]):
            col.metric(label, value)
        st.caption(f"原文支持 {counts[SUPPORTED]} 项 · {report.mode} · 用时 {report.elapsed_seconds:.2f} 秒 · 北京时间 {report.created_at[:19].replace('T', ' ')}" + (f" · 模型 {report.model}" if report.model else ""))
        demo_meta = st.session_state.get("demo_meta")
        if demo_meta and demo_meta.get("recorded_at") == report.created_at:
            st.info(f"示例运行记录：{report.created_at[:19].replace('T', ' ')} 用 {demo_meta.get('model', '')} 实际跑出的结果。"
                    "词元用量、耗时与引文校验都是那一次的真实读数；载入时没有模型调用。要现场运行，请在左侧填入自己的模型服务。")
        if report.trace:
            metrics = report.agent_metrics or {}
            usage = report.usage or {}
            with st.expander("智能体执行轨迹 · 每一步都可复核", expanded=True):
                st.dataframe([{"阶段": step.stage, "动作": step.detail, "条目": step.total,
                               "通过": step.ok, "耗时": f"{step.elapsed:.2f}s"} for step in report.trace],
                             hide_index=True, width="stretch")
                cols = st.columns(4)
                cols[0].metric("判定校验通过率", f"{metrics.get('verdict_acceptance', metrics.get('citation_validity', 0)):.0%}")
                cols[1].metric("自修复成功", metrics.get("repair_fixed", 0))
                cols[2].metric("降级为人工", metrics.get("downgraded", 0))
                cols[3].metric("模型调用", usage.get("calls", 0))
                if usage:
                    st.caption(f"输入 {usage.get('prompt_tokens', 0):,} 词元 · 输出 {usage.get('completion_tokens', 0):,} 词元 · "
                               f"按服务商单价即可折算本篇核对成本。")
                st.caption("通过率表示抽取断言中通过判定结构及所需引文校验的占比，不是准确率。引文存在不能证明推理正确。")
                if metrics.get("unrepresented_sentences"):
                    st.warning(f"有 {metrics['unrepresented_sentences']} 个句段未抽取断言，请人工回查。")
        for finding in report.findings:
            finding.human_review = st.session_state.get(f"review_{report.id}_{finding.id}", finding.human_review)
        filter_mode = st.radio("显示范围", ["需关注", "全部核对项", "原文支持"], horizontal=True, key=f"filter_{report.id}")
        visible = [f for f in report.findings if filter_mode == "全部核对项" or (f.status == SUPPORTED if filter_mode == "原文支持" else f.status != SUPPORTED)]
        if visible:
            indexed = {f.id: f for f in visible}
            focus = st.selectbox("选择核对项，查看稿件定位与原文证据", list(indexed), key=f"focus_{report.id}_{filter_mode}",
                                 format_func=lambda value: f"{value} · {indexed[value].status} · {indexed[value].draft_quote[:55]}")
            finding = indexed[focus]
            draft_col, evidence_col = st.columns([1.2, 1], gap="large")
            with draft_col:
                st.markdown("**稿件定位**")
                st.markdown(highlighted_draft(report, finding.id), unsafe_allow_html=True)
                st.markdown('<p class="legend">粉红：冲突 · 琥珀：证据不足 · 蓝色：待核实 · 绿色：原文支持<br>深色外框为当前选中项。</p>', unsafe_allow_html=True)
            with evidence_col, st.container(border=True):
                css = {CONFLICT: "conflict", UNSUPPORTED: "unsupported", SUPPORTED: "supported"}.get(finding.status, "review")
                st.markdown(f'<span class="result-badge {css}">{escape(finding.status)}</span>', unsafe_allow_html=True)
                st.caption(f"{finding.id} · {finding.category} · {finding.method}")
                st.markdown(f'<p class="quote">{escape(finding.draft_quote)}</p>', unsafe_allow_html=True)
                st.write(finding.explanation)
                if finding.evidence:
                    st.markdown("**可回查的原文证据**")
                    for evidence in finding.evidence:
                        st.markdown(f'<div class="evidence"><small>资料段落 {escape(evidence.source_id)}</small>{escape(evidence.quote)}</div>', unsafe_allow_html=True)
                    with st.expander("查看证据所在的完整段落"):
                        for source_id in dict.fromkeys(e.source_id for e in finding.evidence):
                            passage = next(p for p in report.passages if p.id == source_id)
                            st.text(f"[{passage.id}] {passage.text}")
                else:
                    st.caption("当前没有通过逐字校验的原文证据，请补充资料或人工核实。")
                if finding.suggestion:
                    st.info(finding.suggestion)
                review_key = f"review_{report.id}_{finding.id}"
                if review_key not in st.session_state:
                    st.session_state[review_key] = finding.human_review
                finding.human_review = st.selectbox("人工复核状态", ["待复核", "已确认", "已修订", "标记误报"],
                                                    key=review_key)
        elif report.findings:
            st.success("当前筛选范围没有核对项。可以切换至「全部核对项」查看。")
        else:
            st.warning("本轮没有有效核对项，不代表稿件没有问题。请人工复核或调整输入后重试。")
        with st.expander(f"完整核对清单 · {len(report.findings)} 项"):
            st.dataframe([{"编号": f.id, "状态": f.status, "类别": f.category, "稿件片段": f.draft_quote,
                           "人工复核": f.human_review} for f in report.findings], width="stretch", hide_index=True)
        with st.expander("查看本轮原始资料与范围说明"):
            for passage in report.passages:
                st.text(f"[{passage.id}] {passage.text}")
            for warning in report.warnings:
                st.write("• " + warning)
        st.markdown("**保存本轮核对结果**")
        download_cols = st.columns(3)
        for col, label, blob, suffix, mime in zip(download_cols,
                ["下载 HTML 报告", "下载 CSV 清单", "下载 JSON 数据"],
                [export_html(report), export_csv(report), export_json(report)],
                ["html", "csv", "json"], ["text/html", "text/csv", "application/json"]):
            col.download_button(label, data=blob, file_name=f"youju-report-{report.id}.{suffix}", mime=mime, width="stretch")
        st.caption("报告包含当前输入的资料、稿件和复核状态。HTML 可在浏览器打开并打印为 PDF；CSV 可用 Excel 查看。")

st.markdown('<p class="footer-note">有据审校 · Python + Streamlit Demo　｜　原文支持不代表外部事实已被证实，核对结论与遗漏均需人工复核。</p>', unsafe_allow_html=True)
