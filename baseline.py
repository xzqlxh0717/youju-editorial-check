"""One-shot model baseline using the same client, inputs and citation checks."""
import json
import time
from checker import SYSTEM_PROMPT, new_report, passages_for, validate_inputs, validate_model_findings


def check_direct(source, draft, client):
    validate_inputs(source, draft)
    started = time.perf_counter()
    before = client.usage()
    payload = {"source": [{"source_id": p.id, "text": p.text} for p in passages_for(source)],
               "draft": draft}
    result = client.complete_json(SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False), max_tokens=4000)
    findings, warnings = validate_model_findings(json.loads(result.text), source, draft)
    report = new_report(source, draft, "单次模型基线", findings, started, warnings, client.model)
    report.usage = {k: v - before.get(k, 0) for k, v in client.usage().items()}
    return report
