"""Auditable one-to-one matching. This measures structured agreement, not truth."""
from checker import CONFLICT, SUPPORTED, UNSUPPORTED

SCORER_VERSION = "2.1"
MIN_IOU = 0.25
DECISIVE = (CONFLICT, UNSUPPORTED)


def _sentence_span(text, pos):
    """Return the sentence that contains ``pos``.

    Location is judged per sentence: pointing at the sentence that holds the
    wrong value is a hit, pointing at the whole document is not.
    """
    starts = [0]
    for mark in "。！？；\n":
        start = 0
        while True:
            index = text.find(mark, start)
            if index < 0:
                break
            starts.append(index + 1)
            start = index + 1
    starts = sorted(set(starts))
    for index, begin in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        if begin <= pos < end:
            return begin, end
    return 0, len(text)


def category_family(category):
    text = str(category)
    for names, family in [
        (("日期", "时间", "年份"), "日期"),
        (("归属", "引语", "发言"), "归属"),
        (("职务", "人物", "主体", "实体"), "人物"),
        (("否定", "肯定"), "否定"),
        (("排名", "名次", "比较"), "比较"),
        (("限定", "无依据", "绝对", "范围"), "范围"),
        (("数字", "数值", "单位", "金额", "增速", "总量", "质量", "版本", "数据"), "数字"),
    ]:
        if any(name in text for name in names):
            return family
    return text


def _locate(text, annotation):
    quote = annotation.get("draft_quote", "")
    if not quote:
        raise ValueError("标注缺少 draft_quote")
    offset = -1
    for _ in range(annotation.get("occurrence", 1)):
        offset = text.find(quote, offset + 1)
        if offset < 0:
            raise ValueError(f"标注片段不在稿件中：{quote}")
    return offset, offset + len(quote)


def _valid_evidence(report, finding):
    passages = {p.id: p.text for p in report.passages}
    if finding.status == CONFLICT and not finding.evidence:
        return False
    return all(e.quote and e.source_id in passages and e.quote in passages[e.source_id]
               for e in finding.evidence)


def match_report(report, annotations):
    spans = [_locate(report.draft, a) for a in annotations]
    alerts = [f for f in report.findings if f.status in DECISIVE]
    edges = {}
    for i, finding in enumerate(alerts):
        if (finding.start < 0 or finding.end > len(report.draft)
                or report.draft[finding.start:finding.end] != finding.draft_quote
                or not _valid_evidence(report, finding)):
            edges[i] = []
            continue
        choices = []
        for j, ((start, end), annotation) in enumerate(zip(spans, annotations)):
            expected = annotation.get("expect")
            expected = expected if isinstance(expected, list) else [expected]
            categories = annotation.get("accepted_categories", [annotation["category"]])
            if finding.status not in expected:
                continue
            if category_family(finding.category) not in {category_family(c) for c in categories}:
                continue
            intersection = max(0, min(end, finding.end) - max(start, finding.start))
            union = max(end, finding.end) - min(start, finding.start)
            iou = intersection / max(1, union)
            # 定位以句为单位：告警必须落在标注所在的那一句里。整段或整篇的
            # 笼统告警不算命中，一条告警也只能抵扣一处错误（一对一匹配）。
            sent_start, sent_end = _sentence_span(report.draft, start)
            inside_sentence = finding.start >= sent_start and finding.end <= sent_end
            if inside_sentence and iou > 0:
                choices.append((iou, j))
        edges[i] = [j for _, j in sorted(choices, reverse=True)]
    assigned = {}

    def assign(i, visited):
        for j in edges[i]:
            if j in visited:
                continue
            visited.add(j)
            if j not in assigned or assign(assigned[j], visited):
                assigned[j] = i
                return True
        return False

    for i in edges:
        assign(i, set())
    flagged = sum(any(f.status != SUPPORTED and f.start < end and f.end > start
                      for f in report.findings) for start, end in spans)
    return {
        "annotations": len(annotations), "located_annotations": len(spans),
        "detected": len(assigned), "flagged": flagged,
        "false_alarms": len(alerts) - len(assigned),
        "matches": [{"annotation": j, "finding_id": alerts[i].id} for j, i in sorted(assigned.items())],
        "missed_annotations": [j for j in range(len(annotations)) if j not in assigned],
        "unmatched_alerts": [f.id for i, f in enumerate(alerts) if i not in assigned.values()],
    }
