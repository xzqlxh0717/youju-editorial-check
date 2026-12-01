import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import _window, check_hybrid, merge_findings, run_agent
from checker import CONFLICT, REVIEW, SUPPORTED, Evidence, Finding, CheckError
from evalset import ATTRIBUTION_SOURCE, SCOPE_DRAFT, SCOPE_SOURCE, eval_cases
from evalkit import run_evalset, score_report
from llm import LLMClient

DRAFT = "在市域交通数字化推进会上，市交通委副主任陈立表示，年内将完成三批路口信号优化。"
CLAIM = "市交通委副主任陈立表示"


class _Response:
    def __init__(self, payload):
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self, size=-1):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeTransport:
    """Serves canned answers inside a real chat-completions envelope."""

    def __init__(self, handler):
        self.handler = handler
        self.bodies = []

    def __call__(self, req, timeout=None):
        body = json.loads(req.data)
        self.bodies.append(body)
        content = json.dumps(self.handler(body), ensure_ascii=False)
        return _Response({"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 120, "completion_tokens": 60}})

    def stage(self, body) -> str:
        system = body["messages"][0]["content"]
        return "claim" if "前置分析器" in system else "verdict"

    def claim_payload(self, body) -> dict:
        return json.loads(body["messages"][1]["content"])

    def verdict_payload(self, body) -> dict:
        return json.loads(body["messages"][1]["content"])


def make_client(handler) -> LLMClient:
    return LLMClient("https://example.com/v1", "", "fake-model", transport=FakeTransport(handler))


def claims_answer(quote=CLAIM):
    return {"claims": [{"draft_quote": quote, "occurrence": 1, "category": "引语",
                        "question": "这句表态出自谁"}]}


def good_verdict(transport, body, status=CONFLICT):
    claim = transport.verdict_payload(body)["claims"][0]
    candidate = claim["candidates"][0]
    return {"verdicts": [{"claim_id": claim["claim_id"], "status": status,
                          "explanation": "原文中的表态主体是信息中心主任周敏。",
                          "suggestion": "请核对发言人后修改。",
                          "evidence": [{"source_id": candidate["source_id"],
                                        "quote": candidate["excerpt"][:14]}]}]}


class AgentPipelineTests(unittest.TestCase):
    def test_happy_path_keeps_verified_evidence(self):
        transport = FakeTransport(None)
        transport.handler = lambda body: (claims_answer() if transport.stage(body) == "claim"
                                          else good_verdict(transport, body))
        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(transport.handler))

        self.assertEqual(len(report.findings), 1)
        finding = report.findings[0]
        self.assertEqual(finding.status, CONFLICT)
        self.assertIn("引用已校验", finding.method)
        self.assertEqual(report.draft[finding.start:finding.end], finding.draft_quote)
        passage = next(p for p in report.passages if p.id == finding.evidence[0].source_id)
        self.assertIn(finding.evidence[0].quote, passage.text)
        self.assertEqual(report.agent_metrics["downgraded"], 0)
        self.assertGreaterEqual(len(report.trace), 4)

    def test_invalid_citation_is_repaired_on_retry(self):
        state = {"verdict_calls": 0}

        def handler(body):
            if FakeTransport.stage(None, body) == "claim":
                return claims_answer()
            state["verdict_calls"] += 1
            if state["verdict_calls"] == 1:
                return {"verdicts": [{"claim_id": "C001", "status": CONFLICT, "explanation": "x",
                                      "evidence": [{"source_id": "S001", "quote": "不存在的原文片段"}]}]}
            candidate = json.loads(body["messages"][1]["content"])["claims"][0]["candidates"][0]
            return {"verdicts": [{"claim_id": "C001", "status": CONFLICT, "explanation": "y",
                                  "evidence": [{"source_id": candidate["source_id"],
                                                "quote": candidate["excerpt"][:14]}]}]}

        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(handler))
        self.assertEqual(report.agent_metrics["repair_attempted"], 1)
        self.assertEqual(report.agent_metrics["repair_fixed"], 1)
        self.assertEqual(report.findings[0].status, CONFLICT)
        repair_stage = next(s for s in report.trace if s.stage.startswith("自修复"))
        self.assertEqual(repair_stage.ok, 1)

    def test_unrepairable_claim_is_downgraded_not_asserted(self):
        def handler(body):
            if FakeTransport.stage(None, body) == "claim":
                return claims_answer()
            return {"verdicts": [{"claim_id": "C001", "status": CONFLICT, "explanation": "x",
                                  "evidence": [{"source_id": "S001", "quote": "编造的引文"}]}]}

        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(handler))
        finding = report.findings[0]
        self.assertEqual(finding.status, REVIEW)
        self.assertIn("已降级", finding.method)
        self.assertEqual(finding.evidence, [])
        self.assertEqual(report.agent_metrics["downgraded"], 1)

    def test_missing_verdict_is_downgraded(self):
        def handler(body):
            return claims_answer() if FakeTransport.stage(None, body) == "claim" else {"verdicts": []}

        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(handler))
        self.assertEqual(report.findings[0].status, REVIEW)

    def test_evidence_from_a_passage_that_was_never_offered_is_rejected(self):
        def handler(body):
            if FakeTransport.stage(None, body) == "claim":
                return claims_answer()
            real = json.loads(body["messages"][1]["content"])["claims"][0]["candidates"][0]["source_id"]
            bogus = "S999" if real != "S999" else "S998"
            return {"verdicts": [{"claim_id": "C001", "status": SUPPORTED, "explanation": "x",
                                  "evidence": [{"source_id": bogus, "quote": "周敏"}]}]}

        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(handler))
        self.assertEqual(report.findings[0].status, REVIEW)

    def test_usage_is_accounted_per_run(self):
        def handler(body):
            return claims_answer() if FakeTransport.stage(None, body) == "claim" else {"verdicts": []}

        client = make_client(handler)
        report = run_agent(ATTRIBUTION_SOURCE, DRAFT, client)
        self.assertEqual(report.usage["calls"], client.calls)
        self.assertIn("prompt_tokens", report.usage)

    def test_claim_that_cannot_be_located_is_skipped(self):
        def handler(body):
            return claims_answer("稿件里根本没有这句话") if FakeTransport.stage(None, body) == "claim" \
                else {"verdicts": []}

        with self.assertRaises(CheckError):
            run_agent(ATTRIBUTION_SOURCE, DRAFT, make_client(handler))


class MergeRuleTests(unittest.TestCase):
    def test_rule_keeps_hard_facts_even_when_agent_disagrees(self):
        rule = [Finding("F001", 0, 5, "10万元", "数字与单位", CONFLICT, "", "", [Evidence("S001", "20万元")])]
        agent = [Finding("F002", 0, 5, "10万元", "数字", SUPPORTED, "", "", [Evidence("S001", "20万元")])]
        merged = merge_findings(rule, agent)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].status, CONFLICT)
        self.assertEqual(merged[0].category, "数字与单位")

    def test_agent_replaces_a_rule_placeholder_when_it_has_evidence(self):
        rule = [Finding("F001", 0, 12, "已覆盖全国6个省份", "语义待核实", REVIEW, "", "", [])]
        agent = [Finding("F002", 0, 12, "已覆盖全国6个省份", "范围", CONFLICT, "",
                         "", [Evidence("S001", "东部地区6个省份")])]
        merged = merge_findings(rule, agent)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].status, CONFLICT)

    def test_identical_verdicts_collapse_to_the_rule_wording(self):
        rule = [Finding("F001", 0, 12, "已覆盖全国6个省份", "语义待核实", REVIEW, "", "", [])]
        agent = [Finding("F002", 0, 12, "已覆盖全国6个省份", "范围", REVIEW, "", "", [])]
        merged = merge_findings(rule, agent)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].category, "语义待核实")


class HybridTests(unittest.TestCase):
    def test_hybrid_keeps_deterministic_findings_and_records_trace(self):
        def handler(body):
            if FakeTransport.stage(None, body) == "claim":
                return claims_answer("已覆盖全国6个省份")
            return {"verdicts": []}

        report = check_hybrid(SCOPE_SOURCE, SCOPE_DRAFT, make_client(handler))
        self.assertEqual(report.mode, "智能体 · 混合")
        self.assertTrue(any(s.stage.startswith("确定性引擎") for s in report.trace))
        self.assertTrue(any(s.stage.startswith("合并") for s in report.trace))
        hard_facts = [f for f in report.findings if f.category in ("日期", "数字与单位")]
        self.assertTrue(hard_facts, "确定性引擎应保留数字与日期核对项")

    def test_hybrid_exposes_rule_recall_gap_on_semantics(self):
        from checker import check_local
        rule_report = check_local(SCOPE_SOURCE, SCOPE_DRAFT)
        score = score_report(rule_report, [{"draft_quote": "已覆盖全国6个省份", "expect": CONFLICT,
                                            "category": "范围", "type": "范围夸大", "correct": ""}])
        self.assertEqual(score["detected"], 0)


class EvalKitTests(unittest.TestCase):
    def test_evalset_is_reproducible_and_counts_clean_controls(self):
        from checker import check_local
        result = run_evalset(check_local, eval_cases()[:3])
        self.assertEqual(result["aggregate"]["cases"], 3)
        self.assertEqual(result["aggregate"]["clean_controls"], 3)
        self.assertTrue(result["aggregate"]["locate_ok"])

    def test_window_stays_inside_the_passage(self):
        text = "甲" * 1000 + "锚点" + "乙" * 1000
        excerpt = _window(text, "锚点", 200)
        self.assertIn("锚点", excerpt)
        self.assertLessEqual(len(excerpt), 200)


if __name__ == "__main__":
    unittest.main()
