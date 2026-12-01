from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from urllib import error

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from checker import (CONFLICT, MAX_DRAFT, REVIEW, SUPPORTED, UNSUPPORTED, CheckError,
                     check_local, check_model, completion_url, quantities, validate_model_findings)
from exporters import export_csv, export_html, export_json
from files import read_document
from samples import CLEAN_DRAFT, SAMPLE_DRAFT, SAMPLE_SOURCE


class LocalCheckTests(unittest.TestCase):
    def test_sample_detects_three_conflicts_and_unsupported_ranking(self):
        report = check_local(SAMPLE_SOURCE, SAMPLE_DRAFT)
        conflicts = {f.draft_quote for f in report.findings if f.status == CONFLICT}
        self.assertEqual(conflicts, {"2026年11月21日", "21%", "68家"})
        self.assertTrue(any(f.status == UNSUPPORTED and f.draft_quote == "行业第一" for f in report.findings))
        for f in report.findings:
            self.assertEqual(SAMPLE_DRAFT[f.start:f.end], f.draft_quote)
            for citation in f.evidence:
                passage = next(p for p in report.passages if p.id == citation.source_id)
                self.assertIn(citation.quote, passage.text)

    def test_clean_sample_has_no_alerts_and_keeps_quote_intact(self):
        report = check_local(SAMPLE_SOURCE, CLEAN_DRAFT)
        self.assertTrue(all(f.status == SUPPORTED for f in report.findings))
        quotes = [f for f in report.findings if f.category == "直接引语"]
        self.assertEqual(len(quotes), 1)
        self.assertEqual(quotes[0].draft_quote, "让每一次创新都有据可循。")

    def test_unit_conversion(self):
        cases = [("12000万元", "1.2亿元"), ("1万人", "10000名"), ("12％", "12%")]
        for left, right in cases:
            with self.subTest(left=left):
                self.assertEqual(quantities(left)[0].value, quantities(right)[0].value)
                self.assertEqual(quantities(left)[0].kind, quantities(right)[0].kind)

    def test_wrong_metric_cannot_borrow_matching_value_from_other_metric(self):
        report = check_local("公司营业收入100万元，研发投入20万元。", "公司营业收入20万元。")
        self.assertEqual(report.findings[0].status, CONFLICT)
        self.assertIn("100万元", report.findings[0].evidence[0].quote)

    def test_percentage_points_are_distinct(self):
        report = check_local("营收同比增长12%。", "营收同比增长12个百分点。")
        self.assertEqual(report.findings[0].status, REVIEW)

    def test_conflicting_sources_require_review(self):
        report = check_local("公司营收100万元。\n公司营收200万元。", "公司营收100万元。")
        self.assertEqual(report.findings[0].status, REVIEW)

    def test_two_values_in_one_source_sentence_are_not_ambiguous(self):
        # "2025年3月至2026年3月" is one sentence holding two years. The draft
        # repeating either year is consistent with that sentence, not a tie.
        source = "试点周期为2025年3月至2026年3月。"
        report = check_local(source, source)
        self.assertTrue(all(f.status == SUPPORTED for f in report.findings))
        self.assertEqual(len(report.findings), 4)

    def test_semantic_change_is_not_claimed_as_verified(self):
        report = check_local("主任林岚出席活动。", "主任李明缺席活动。")
        self.assertEqual(report.findings[0].status, REVIEW)

    def test_empty_and_oversize_inputs_are_rejected(self):
        with self.assertRaises(CheckError):
            check_local("", "稿件")
        with self.assertRaises(CheckError):
            check_local("资料", "字" * (MAX_DRAFT + 1))
        with self.assertRaises(CheckError):
            check_local("资料", "句子。" * 61)


class ModelCheckTests(unittest.TestCase):
    def row(self, **kwargs):
        return {"draft_quote": "营收2亿元", "status": CONFLICT, "category": "数字", "explanation": "不一致",
                "evidence": [{"source_id": "S001", "quote": "营收1亿元"}], **kwargs}

    def test_valid_evidence_is_retained(self):
        findings, warnings = validate_model_findings({"findings": [self.row()]}, "营收1亿元。", "营收2亿元。")
        self.assertEqual(findings[0].status, CONFLICT)
        self.assertFalse(warnings)

    def test_hallucinated_or_missing_citation_downgrades_conclusion(self):
        for evidence in ([], [{"source_id": "S999", "quote": "营收1亿元"}], [{"source_id": "S001", "quote": "营收9亿元"}]):
            with self.subTest(evidence=evidence):
                findings, warnings = validate_model_findings({"findings": [self.row(evidence=evidence)]}, "营收1亿元。", "营收2亿元。")
                self.assertEqual(findings[0].status, REVIEW)
                self.assertTrue(warnings)

    def test_ungrounded_draft_quote_is_dropped(self):
        findings, warnings = validate_model_findings({"findings": [self.row(draft_quote="从未出现的内容")]}, "营收1亿元。", "营收2亿元。")
        self.assertEqual(findings, [])
        self.assertTrue(warnings)

    def test_duplicate_quote_occurrence_has_correct_offset(self):
        draft = "营收2亿元。营收2亿元。"
        findings, _ = validate_model_findings({"findings": [self.row(occurrence=2)]}, "营收1亿元。", draft)
        self.assertEqual(findings[0].start, draft.rfind("营收2亿元"))

    def test_chat_adapter_end_to_end_with_controlled_transport(self):
        captured = {}
        def transport(req, timeout):
            captured.update(json.loads(req.data))
            payload = json.dumps({"findings": [self.row()]}, ensure_ascii=False)
            return BytesIO(json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": payload}}]}).encode())
        report = check_model("营收1亿元。", "营收2亿元。", "https://example.test/v1", "test-secret", "test-model", transport=transport)
        self.assertEqual(report.findings[0].status, CONFLICT)
        self.assertEqual(captured["model"], "test-model")
        self.assertNotIn("test-secret", json.dumps(report.to_dict()))

    def test_http_errors_do_not_expose_credentials_or_response(self):
        def transport(req, timeout):
            raise error.HTTPError(req.full_url, 401, "sensitive-upstream-test-secret", {}, BytesIO(b"private error"))
        with self.assertRaises(CheckError) as context:
            check_model("资料", "稿件", "https://example.test/v1", "test-secret", "test-model", transport=transport)
        self.assertIn("401", str(context.exception))
        self.assertNotIn("test-secret", str(context.exception))

    def test_invalid_json_is_actionable(self):
        def transport(req, timeout):
            return BytesIO(b'{"choices":[{"message":{"content":"not json"}}]}')
        with self.assertRaises(CheckError):
            check_model("资料", "稿件", "https://example.test/v1", "", "test-model", transport=transport)

    def test_endpoint_validation(self):
        self.assertEqual(completion_url("http://localhost:11434/v1/"), "http://localhost:11434/v1/chat/completions")
        self.assertEqual(completion_url("https://example.test/v1/chat/completions"), "https://example.test/v1/chat/completions")
        for address in ("http://remote.test/v1", "https://user:password@example.test", "ftp://example.test", "https://example.test?key=secret"):
            with self.subTest(address=address), self.assertRaises(CheckError):
                completion_url(address)


class ExportAndFileTests(unittest.TestCase):
    def test_html_escapes_untrusted_text(self):
        report = check_local("<script>alert(1)</script>资料。", "<script>alert(1)</script>稿件。")
        html = export_html(report).decode()
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("charset=\"utf-8\"", html)

    def test_csv_formula_injection_and_utf8_bom(self):
        report = check_local("资料。", "=NOW()")
        data = export_csv(report)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertIn("'=NOW()", data.decode("utf-8-sig"))

    def test_review_state_is_exported(self):
        report = check_local(SAMPLE_SOURCE, SAMPLE_DRAFT)
        report.findings[0].human_review = "已确认"
        parsed = json.loads(export_json(report))
        self.assertEqual(parsed["findings"][0]["human_review"], "已确认")

    def test_text_import_encoding_and_limits(self):
        self.assertEqual(read_document("中文资料".encode("gb18030"), "a.txt"), "中文资料")
        with self.assertRaises(CheckError):
            read_document("过长资料".encode(), "a.txt", max_chars=2)
        with self.assertRaises(CheckError):
            read_document(b"", "a.txt")
        with self.assertRaises(CheckError):
            read_document(b"data", "a.exe")

    def test_text_pdf_import_and_scanned_pdf_message(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=200)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 20 100 Td (Revenue 12000 CNY) Tj ET")
        page[NameObject("/Contents")] = content
        buffer = BytesIO()
        writer.write(buffer)
        self.assertIn("Revenue 12000 CNY", read_document(buffer.getvalue(), "sample.pdf"))
        blank = PdfWriter()
        blank.add_blank_page(width=300, height=200)
        empty = BytesIO()
        blank.write(empty)
        with self.assertRaises(CheckError) as context:
            read_document(empty.getvalue(), "scan.pdf")
        self.assertIn("OCR", str(context.exception))


if __name__ == "__main__":
    unittest.main()
