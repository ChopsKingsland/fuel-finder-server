import os
import unittest
from unittest.mock import patch

from updater.apns import build_station_alert_payload, is_apns_configured, normalise_fuel_code


class APNsTests(unittest.TestCase):
    def test_is_apns_configured_false_without_env(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(is_apns_configured())

    def test_normalise_fuel_code(self):
        self.assertEqual(normalise_fuel_code("B7_STANDARD"), "B7")
        self.assertEqual(normalise_fuel_code("B7_PREMIUM"), "SDV")
        self.assertEqual(normalise_fuel_code("E10"), "E10")
        self.assertEqual(normalise_fuel_code("e5"), "E5")

    def test_drops_only_and_default_fuel_filtering(self):
        changes = [
            {"fuel_type": "E10", "old_price": 144.9, "new_price": 142.9},
            {"fuel_type": "B7_STANDARD", "old_price": 150.9, "new_price": 148.9},
        ]
        payload = build_station_alert_payload(
            brand="Tesco",
            trading_name="Tesco Extra",
            node_id="node-1",
            changes=changes,
            trigger_mode="drops_only",
            fuel_scope="default_fuel",
            default_fuel="E10",
            tank_litres=50.0,
        )
        self.assertIsNotNone(payload)
        self.assertEqual(payload["stationNodeId"], "node-1")
        self.assertEqual(payload["aps"]["alert"]["title"], "↓ Price Drop at Tesco")
        self.assertEqual(
            payload["aps"]["alert"]["body"],
            "E10 dropped by 2.0p to 142.9p (saves £1.00 per tank).",
        )

        # A rise on drops_only must be filtered out
        rise_only = build_station_alert_payload(
            brand="Shell",
            trading_name="Shell Express",
            node_id="node-2",
            changes=[{"fuel_type": "E10", "old_price": 142.9, "new_price": 144.4}],
            trigger_mode="drops_only",
            fuel_scope="default_fuel",
            default_fuel="E10",
            tank_litres=50.0,
        )
        self.assertIsNone(rise_only)

    def test_combined_multi_grade_and_jitter_filter(self):
        changes = [
            {"fuel_type": "E10", "old_price": 142.9, "new_price": 140.9},
            {"fuel_type": "B7_STANDARD", "old_price": 149.9, "new_price": 151.4},
            {"fuel_type": "E5", "old_price": 155.9, "new_price": 155.92},  # < 0.05p ignored
        ]
        payload = build_station_alert_payload(
            brand="",
            trading_name="ASDA Staines",
            node_id="node-3",
            changes=changes,
            trigger_mode="all_changes",
            fuel_scope="all_grades",
            default_fuel="E10",
            tank_litres=50.0,
        )
        self.assertIsNotNone(payload)
        self.assertEqual(payload["aps"]["alert"]["title"], "Price Update at ASDA Staines")
        body = payload["aps"]["alert"]["body"]
        self.assertIn("E10 dropped by 2.0p to 140.9p (saves £1.00/tank)", body)
        self.assertIn("B7 rose by 1.5p to 151.4p (+£0.75/tank)", body)
        self.assertNotIn("E5", body)


if __name__ == "__main__":
    unittest.main()
