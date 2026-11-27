import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "fx-macro"))
import event


class TestMacroEvent(unittest.TestCase):
    def setUp(self):
        self.case = json.loads(event.DEMO.read_text(encoding="utf-8"))
        self.at = event.instant(self.case["release"]["available_at"])

    def test_before_publication_masks_future_inputs(self):
        self.case["sentiment"] = [{"available_at": "2024-06-06T12:16:00Z", "source": "https://example.org/future"}]
        report = event.run(self.case, self.at - timedelta(seconds=1), 5, week="2024/23")
        self.assertIsNone(report["decision"])
        self.assertIsNotNone(report["expectation"])
        self.assertEqual(report["sentiment"], [])
        self.assertEqual(report["reaction"]["status"], "awaiting_release")

    def test_rate_change_and_surprise_are_distinct(self):
        report = event.run(self.case, self.at, 5)
        self.assertEqual(report["decision"]["change_bp"], -25)
        self.assertEqual(report["surprise"], {
            "versus": "market_pricing_report", "estimated_difference_bp": 0, "precision": "approximate",
            "source": self.case["expectation"]["source"]})
        self.assertEqual(report["reaction"]["status"], "window_not_closed")

    def test_late_forecast_and_wrong_measure_excluded(self):
        self.case["expectation"]["measure"] = "main refinancing rate"
        self.assertIsNone(event.brief(self.case, self.at)["surprise"])
        self.case["expectation"]["available_at"] = "2024-06-06T12:16:00Z"
        self.assertIsNone(event.brief(self.case, self.at + timedelta(hours=1))["expectation"])

    def test_political_remarks_do_not_enter_rate_calculation(self):
        self.case.update(kind="policy_action", issuer="US President", expectation=None)
        self.case["release"] = {"available_at": self.at.isoformat(), "stage": "remark",
                                "summary": "Test remark", "source": "https://www.whitehouse.gov/"}
        report = event.brief(self.case, self.at)
        self.assertEqual(report["decision"]["stage"], "remark")
        self.assertNotIn("change_bp", report["decision"])
        self.assertIsNone(report["surprise"])

    def test_reaction_uses_only_closed_minutes_and_requires_continuity(self):
        def bar(offset, bid, ask):
            time = self.at + timedelta(minutes=offset)
            return {"DateTime": time.strftime("%m/%d/%Y %H:%M:%S.000"), "BidClose": bid, "AskClose": ask}
        rows = [bar(-1, "1.1000", "1.1002"), bar(0, "1.1001", "1.1003"),
                bar(1, "1.1003", "1.1005"), bar(2, "1.2000", "1.2002")]
        self.assertEqual(event.reaction(rows, "EURUSD", self.at, 2)["change_pips"], 3)
        self.assertEqual(event.reaction(rows[::2], "EURUSD", self.at, 2)["status"], "incomplete_bars")

    def test_unverified_rate_issuer_or_source_rejected(self):
        self.case["release"]["source"] = "https://ecb.europa.eu.example.org/test"
        with self.assertRaises(ValueError):
            event.brief(self.case, self.at)

    def test_unscheduled_order_and_unknown_minute(self):
        tariff = json.loads(event.DEMO.with_name("us-tariffs-2025-04-02.json").read_text(encoding="utf-8"))
        known = event.instant(tariff["release"]["available_at"])
        self.assertEqual(event.run(tariff, known - timedelta(hours=1), 5)["phase"], "no_public_event")
        report = event.run(tariff, known + timedelta(hours=1), 5, week="2025/14")
        self.assertEqual(report["decision"]["stage"], "signed")
        self.assertEqual(report["decision"]["effective_date"], "2025-04-05")
        self.assertEqual(report["reaction"]["status"], "release_minute_unverified")


if __name__ == "__main__":
    unittest.main()
