import json
import time
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent import Claim, check_hybrid, run_agent, validate_verdict
from challenge_set import challenge_cases, manifest
from checker import CONFLICT, REVIEW, SUPPORTED, UNSUPPORTED, CheckError, Evidence, Finding, new_report
from checker import check_local
from evalkit import run_evalset, score_report
from llm import LLMClient
from test_agent import FakeTransport


def report_for(source, draft, findings):
    return new_report(source, draft, "test", findings, time.perf_counter())


class MixedFactRegressionTests(unittest.TestCase):
    def test_two_events_keep_their_own_dates_in_a_shared_sentence(self):
        source = "设备于2026年10月2日到货。\n设备于2026年10月8日验收。"
        clean = "设备于2026年10月2日到货，2026年10月8日验收。"
        report = check_local(source, clean)
        self.assertFalse(any(f.status == CONFLICT for f in report.findings))
        self.assertEqual(report.findings[0].status, SUPPORTED)
        bad = check_local(source, clean.replace("10月2日到货", "10月8日到货"))
        self.assertEqual(bad.findings[0].status, CONFLICT)
        self.assertNotEqual(bad.findings[1].status, CONFLICT)

    def test_correct_number_does_not_erase_wrong_speaker(self):
        case = challenge_cases()[0]
        def handler(body):
            if "前置分析器" in body["messages"][0]["content"]:
                return {"claims": [{"draft_quote": case["draft"].rstrip("。"), "category": "归属"}]}
            claim = json.loads(body["messages"][1]["content"])["claims"][0]
            return {"verdicts": [{"claim_id": claim["claim_id"], "status": CONFLICT,
                                  "explanation": "表态出自周敏。",
                                  "evidence": [{"source_id": "S001",
                                                "quote": case["source"].splitlines()[0]}]}]}
        client = LLMClient("https://unused.invalid/v1", "", "fake", transport=FakeTransport(handler))
        report = check_hybrid(case["source"], case["draft"], client)
        self.assertTrue(any(f.category == "归属" and f.status == CONFLICT for f in report.findings))
        self.assertTrue(any(f.category == "数字与单位" and f.status == SUPPORTED for f in report.findings))

    def test_reused_client_reports_per_document_usage(self):
        def handler(body):
            if "前置分析器" in body["messages"][0]["content"]:
                return {"claims": [{"draft_quote": "机器尚未验收", "category": "否定"}]}
            return {"verdicts": [{"claim_id": "C001", "status": CONFLICT, "evidence": [
                {"source_id": "S001", "quote": "机器已经验收"}]}]}
        client = LLMClient("https://unused.invalid/v1", "", "fake", transport=FakeTransport(handler))
        first = run_agent("机器已经验收。", "机器尚未验收。", client)
        second = run_agent("机器已经验收。", "机器尚未验收。", client)
        self.assertEqual(first.usage, second.usage)
        self.assertEqual(client.usage()["calls"], first.usage["calls"] + second.usage["calls"])

    def test_citation_outside_the_supplied_excerpt_is_rejected(self):
        claim = Claim("C001", "待核实内容", 0, "人物", "", candidates=[("S001", "提供给模型的片段", 1)])
        row = {"status": CONFLICT, "evidence": [{"source_id": "S001", "quote": "没有提供的另一处"}]}
        finding, reason = validate_verdict(row, claim, {"S001": "提供给模型的片段。没有提供的另一处。"})
        self.assertIsNone(finding)
        self.assertIn("候选片段", reason)

    def test_non_string_status_is_rejected_without_crashing(self):
        claim = Claim("C001", "待核实内容", 0, "人物", "")
        finding, reason = validate_verdict({"status": ["存在冲突"]}, claim, {})
        self.assertIsNone(finding)

    def test_claim_overflow_is_an_error_instead_of_a_partial_report(self):
        def handler(body):
            return {"claims": [{"draft_quote": "测试句", "occurrence": 1}] * 41}
        client = LLMClient("https://unused.invalid/v1", "", "fake", transport=FakeTransport(handler))
        with self.assertRaisesRegex(CheckError, "分批"):
            run_agent("测试句。", "测试句。", client)

    def test_repair_count_does_not_make_first_pass_negative(self):
        calls = 0
        def handler(body):
            nonlocal calls
            if "前置分析器" in body["messages"][0]["content"]:
                return {"claims": [{"draft_quote": "机器尚未验收", "category": "否定"}]}
            calls += 1
            quote = "虚构" if calls == 1 else "机器已经验收"
            return {"verdicts": [{"claim_id": "C001", "status": CONFLICT,
                                  "evidence": [{"source_id": "S001", "quote": quote}]}]}
        client = LLMClient("https://unused.invalid/v1", "", "fake", transport=FakeTransport(handler))
        report = run_agent("机器已经验收。", "机器尚未验收。", client)
        self.assertEqual(report.agent_metrics["accepted_first_pass"], 0)
        self.assertEqual(report.agent_metrics["repair_fixed"], 1)


class StrictScoringTests(unittest.TestCase):
    source = "甲金额为10万元，乙金额为20万元。"
    draft = "甲金额为11万元，乙金额为21万元。"
    annotations = [{"draft_quote": "11万元", "category": "数字", "expect": CONFLICT},
                   {"draft_quote": "21万元", "category": "数字", "expect": CONFLICT}]

    def finding(self, quote="11万元", category="数字", status=CONFLICT):
        start = self.draft.index(quote)
        return Finding("F001", start, start + len(quote), quote, category, status, "说明",
                       evidence=[Evidence("S001", self.source)])

    def score(self, findings):
        return score_report(report_for(self.source, self.draft, findings), self.annotations)

    def test_exact_fact_with_correct_status_and_evidence_is_matched(self):
        self.assertEqual(self.score([self.finding()])["detected"], 1)

    def test_wrong_status_is_not_a_detection(self):
        result = self.score([self.finding(status=UNSUPPORTED)])
        self.assertEqual(result["detected"], 0)
        self.assertEqual(result["false_alarms"], 1)

    def test_wrong_category_is_not_a_detection(self):
        self.assertEqual(self.score([self.finding(category="归属")])["detected"], 0)

    def test_one_broad_alert_cannot_count_as_two_errors(self):
        finding = self.finding(quote=self.draft)
        self.assertLessEqual(self.score([finding])["detected"], 1)

    def test_duplicate_alerts_are_false_positives(self):
        result = self.score([self.finding(), self.finding()])
        self.assertEqual(result["detected"], 1)
        self.assertEqual(result["false_alarms"], 1)

    def test_conflict_without_evidence_is_not_matched(self):
        finding = self.finding()
        finding.evidence = []
        self.assertEqual(self.score([finding])["detected"], 0)

    def test_wrong_evidence_is_not_matched(self):
        finding = self.finding()
        finding.evidence = [Evidence("S999", self.source)]
        self.assertEqual(self.score([finding])["detected"], 0)

    def test_annotation_outside_draft_stops_the_evaluation(self):
        with self.assertRaises(ValueError):
            score_report(report_for(self.source, self.draft, []),
                         [{"draft_quote": "不存在", "category": "数字", "expect": CONFLICT}])

    def test_clean_false_alarms_reduce_overall_precision(self):
        case = {"id": "one", "label": "one", "kind": "synthetic", "source": self.source,
                "draft": self.draft, "clean": self.source, "annotations": self.annotations[:1]}
        def run(source, draft):
            quote = "11万元" if draft == self.draft else "10万元"
            start = draft.index(quote)
            finding = Finding("F001", start, start + len(quote), quote, "数字", CONFLICT,
                              "说明", evidence=[Evidence("S001", source)])
            return report_for(source, draft, [finding])
        aggregate = run_evalset(run, [case])["aggregate"]
        self.assertEqual(aggregate["precision"], 0.5)
        self.assertEqual(aggregate["documents"], 2)

    def test_challenge_annotations_are_locatable_and_ids_unique(self):
        cases = challenge_cases()
        self.assertEqual(len(cases), 30)
        self.assertEqual(len({c["id"] for c in cases}), 30)
        for case in cases:
            with self.subTest(case=case["id"]):
                score_report(report_for(case["source"], case["draft"], []), case["annotations"])
                self.assertNotEqual(case["draft"], case["clean"])
        self.assertEqual(len(manifest()["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
