from collections import Counter
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from checker import CONFLICT, SUPPORTED, UNSUPPORTED, check_local, quantities
from exporters import export_html, export_json
from real_samples import SAMPLE_CASES, sample_metadata


class OfficialFactCaseTests(unittest.TestCase):
    def test_both_controlled_cases_match_preannotated_errors(self):
        for case_id, case in SAMPLE_CASES.items():
            with self.subTest(case=case_id):
                report = check_local(case["source"], case["draft"])
                actual = {f.draft_quote for f in report.findings if f.status in (CONFLICT, UNSUPPORTED)}
                self.assertEqual(actual, {e["draft_quote"] for e in case["injected_errors"]})
                counts = Counter(f.status for f in report.findings)
                self.assertEqual(counts[CONFLICT], 3)
                self.assertEqual(counts[UNSUPPORTED], 1)

    def test_consistent_case_handles_real_units_without_alerts(self):
        for case_id, case in SAMPLE_CASES.items():
            with self.subTest(case=case_id):
                report = check_local(case["source"], case["clean"])
                self.assertTrue(all(f.status == SUPPORTED for f in report.findings))

    def test_money_and_mass_normalization(self):
        for first, second in [("1348066亿元", "134.8066万亿元"), ("1935.3克", "1.9353千克"), ("1000毫克", "1克")]:
            with self.subTest(first=first):
                a, b = quantities(first)[0], quantities(second)[0]
                self.assertEqual((a.kind, a.value), (b.kind, b.value))
        self.assertNotEqual(quantities("1935.3千克")[0].value, quantities("1935.3克")[0].value)

    def test_provenance_contains_versions_and_public_origin(self):
        domains = {"国家统计局": "https://www.stats.gov.cn/", "国家航天局": "https://www.cnsa.gov.cn/"}
        for case_id, case in SAMPLE_CASES.items():
            meta = sample_metadata(case_id, case["source"], case["draft"])
            self.assertEqual(meta["draft_type"], "人为注错测试稿")
            self.assertTrue(meta["sources"])
            for origin in meta["sources"]:
                self.assertTrue(origin["url"].startswith(domains[origin["publisher"]]))
                self.assertTrue(origin["published_on"] and origin["verified_on"] and origin["version"])
        gdp = SAMPLE_CASES["gdp_2024_final"]
        self.assertIn("1348066亿元", gdp["source"])
        self.assertNotIn("1349084亿元", gdp["source"])

    def test_modified_input_is_not_given_official_provenance(self):
        case = SAMPLE_CASES["gdp_2024_final"]
        self.assertEqual(sample_metadata(case["id"], case["source"] + "额外内容", case["draft"]), {})
        meta = sample_metadata(case["id"], case["source"], "用户自己的稿件")
        self.assertEqual(meta["draft_type"], "用户修改稿件")

    def test_export_preserves_official_links_and_controlled_test_label(self):
        case = SAMPLE_CASES["gdp_2024_final"]
        report = check_local(case["source"], case["draft"])
        report.sample_metadata = sample_metadata(case["id"], report.source, report.draft)
        html = export_html(report).decode()
        self.assertIn("人为注错测试稿", html)
        self.assertIn(case["sources"][0]["url"], html)
        self.assertIn("非官方原文全文", html)
        self.assertEqual(json.loads(export_json(report))["sample_metadata"]["sources"], case["sources"])


if __name__ == "__main__":
    unittest.main()
