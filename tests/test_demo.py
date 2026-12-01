"""The recorded demo report must stay loadable, honest and non-stale."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from checker import CONFLICT, REVIEW, SUPPORTED, fingerprint  # noqa: E402
from demo import DEMO_PATH, load_demo, save_demo  # noqa: E402


class DemoTests(unittest.TestCase):
    def test_shipped_snapshot_loads_with_trace(self):
        report, meta = load_demo()
        self.assertIsNotNone(report, "data/demo_report.json 应当随项目提供")
        self.assertTrue(report.trace, "示例报告必须带执行轨迹，否则看不出智能体结构")
        self.assertTrue(report.usage.get("total_tokens"), "示例报告必须带真实词元用量")
        self.assertTrue(meta["recorded_at"] and meta["model"])

    def test_snapshot_is_not_stale_against_its_own_inputs(self):
        report, _ = load_demo()
        self.assertEqual(report.fingerprint, fingerprint(report.source, report.draft, report.mode))

    def test_snapshot_shows_a_rejected_citation_downgrade(self):
        # 示例报告的价值就在于能看到"模型提出、代码驳回"这一步，不能只剩原文支持。
        report, _ = load_demo()
        statuses = {f.status for f in report.findings}
        self.assertIn(CONFLICT, statuses)
        self.assertTrue(statuses & {REVIEW, SUPPORTED})
        self.assertGreaterEqual(report.agent_metrics.get("downgraded", 0), 1)

    def test_missing_or_broken_snapshot_degrades_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_demo(Path(tmp) / "nope.json"), (None, {}))
            broken = Path(tmp) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            self.assertEqual(load_demo(broken), (None, {}))

    def test_roundtrip_preserves_findings_and_evidence(self):
        report, _ = load_demo()
        with tempfile.TemporaryDirectory() as tmp:
            path = save_demo(report, "临时快照", Path(tmp) / "demo.json")
            again, meta = load_demo(path)
        self.assertEqual(meta["note"], "临时快照")
        self.assertEqual([(f.id, f.status, f.draft_quote) for f in again.findings],
                         [(f.id, f.status, f.draft_quote) for f in report.findings])
        self.assertEqual([[e.quote for e in f.evidence] for f in again.findings],
                         [[e.quote for e in f.evidence] for f in report.findings])


if __name__ == "__main__":
    unittest.main()
