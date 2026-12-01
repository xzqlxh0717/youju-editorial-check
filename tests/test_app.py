from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from streamlit.testing.v1 import AppTest
from exporters import export_json
from real_samples import SAMPLE_CASES

APP = str(Path(__file__).resolve().parents[1] / "app.py")


class AppFlowTests(unittest.TestCase):
    def app(self):
        app = AppTest.from_file(APP, default_timeout=30).run()
        self.assertEqual(len(app.exception), 0)
        return app

    def test_sample_check_and_human_review_export(self):
        app = self.app()
        app.button(key="sample_bad").click().run()
        app.button(key="run_check").click().run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual([metric.value for metric in app.metric], ["14", "3", "1", "0"])
        report = app.session_state["report"]
        self.assertEqual(report.sample_metadata["draft_type"], "人为注错测试稿")
        self.assertEqual(report.sample_metadata["sources"][0]["publisher"], "国家统计局")
        review_key = f"review_{report.id}_{report.findings[0].id}"
        app.selectbox(key=review_key).set_value("已确认").run()
        self.assertIn("已确认", export_json(app.session_state["report"]).decode())
        focus_key = f"focus_{report.id}_需关注"
        app.selectbox(key=focus_key).set_value("F003").run()
        app.selectbox(key=focus_key).set_value("F001").run()
        self.assertEqual(app.selectbox(key=review_key).value, "已确认")

    def test_second_official_case_and_modified_source_provenance(self):
        app = self.app()
        app.selectbox(key="sample_case_choice").set_value("change6_2024").run()
        app.button(key="sample_bad").click().run()
        app.button(key="run_check").click().run()
        self.assertEqual([metric.value for metric in app.metric], ["7", "3", "1", "0"])
        report = app.session_state["report"]
        self.assertEqual(len(report.sample_metadata["sources"]), 2)
        self.assertEqual(report.sample_metadata["sources"][0]["publisher"], "国家航天局")
        app.text_area(key="source_text").set_value(SAMPLE_CASES["change6_2024"]["source"] + "\n另有待核实资料。").run()
        app.button(key="run_check").click().run()
        self.assertFalse(app.session_state["report"].sample_metadata)
        self.assertEqual(len(app.exception), 0)

    def test_editing_draft_hides_stale_results(self):
        app = self.app()
        app.button(key="sample_bad").click().run()
        app.button(key="run_check").click().run()
        app.text_area(key="draft_text").set_value("内容已经变化。").run()
        self.assertEqual(len(app.metric), 0)
        self.assertTrue(any("上一轮结果" in warning.value for warning in app.warning))
        self.assertEqual(len(app.exception), 0)

    def test_existing_report_survives_data_upgrade(self):
        app = self.app()
        app.button(key="sample_bad").click().run()
        app.button(key="run_check").click().run()
        report = app.session_state["report"]
        del report.sample_metadata
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(hasattr(app.session_state["report"], "sample_metadata"))

    def test_clean_sample_and_clear(self):
        app = self.app()
        app.button(key="sample_clean").click().run()
        app.button(key="run_check").click().run()
        self.assertEqual([metric.value for metric in app.metric][1:], ["0", "0", "0"])
        next(b for b in app.button if b.label == "清空内容").click().run()
        self.assertEqual(app.text_area(key="source_text").value, "")
        self.assertEqual(app.text_area(key="draft_text").value, "")
        self.assertEqual(len(app.metric), 0)

    def test_agent_trace_panel_renders_for_a_real_report(self):
        from agent import check_hybrid
        from evalset import SCOPE_DRAFT, SCOPE_SOURCE
        from llm import LLMClient
        from test_agent import FakeTransport, claims_answer

        def handler(body):
            if "前置分析器" in body["messages"][0]["content"]:
                return claims_answer("已覆盖全国6个省份")
            claim = json.loads(body["messages"][1]["content"])["claims"][0]
            candidate = claim["candidates"][0]
            return {"verdicts": [{"claim_id": claim["claim_id"], "status": "存在冲突",
                                  "explanation": "资料写明仅在东部地区试点。",
                                  "evidence": [{"source_id": candidate["source_id"],
                                                "quote": candidate["excerpt"][:12]}]}]}

        report = check_hybrid(SCOPE_SOURCE, SCOPE_DRAFT,
                              LLMClient("https://example.com/v1", "", "fake", transport=FakeTransport(handler)))
        app = AppTest.from_file(APP, default_timeout=30)
        app.session_state["source_text"] = SCOPE_SOURCE
        app.session_state["draft_text"] = SCOPE_DRAFT
        app.session_state["selected_mode"] = "智能体 · 混合"
        app.session_state["report"] = report
        app.run()
        self.assertEqual(len(app.exception), 0)
        labels = [metric.label for metric in app.metric]
        self.assertIn("判定校验通过率", labels)
        self.assertIn("模型调用", labels)
        columns = [list(frame.value.columns) for frame in app.dataframe]
        self.assertIn(["阶段", "动作", "条目", "通过", "耗时"], columns)

    def test_empty_input_and_unconfigured_model_fail_clearly(self):
        app = self.app()
        app.button(key="run_check").click().run()
        self.assertTrue(any("填写原始资料" in err.value for err in app.error))
        app.button(key="sample_bad").click().run()
        app.radio(key="selected_mode").set_value("智能体 · 混合").run()
        app.button(key="run_check").click().run()
        self.assertTrue(len(app.error))
        self.assertEqual(len(app.metric), 0)
        self.assertEqual(len(app.exception), 0)


if __name__ == "__main__":
    unittest.main()
