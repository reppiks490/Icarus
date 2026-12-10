"""Independent synthetic numerical acceptance; no Qlib dependency or native skips."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from tools.verify_external_qlib_native_acceptance import (
    AcceptanceRejected,
    PREDICTION_COLUMNS,
    RAW_COLUMNS,
    verify_synthetic_results,
)


class NativeNumericalAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "raw").mkdir()
        start = datetime(2026, 1, 5, 14, 30, tzinfo=timezone.utc)
        self.times = [(start + timedelta(minutes=5 * i)).isoformat().replace("+00:00", "Z")
                      for i in range(24)]
        raw = []
        observations = []
        predictions = []
        previous_close = None
        for index, timestamp in enumerate(self.times):
            opening = 100.0 + index / 4.0
            feature = (index % 7 + 1) / 4.0
            closing = opening + feature
            row = {"timestamp": timestamp, "contract_id": "NQH2026", "open": opening,
                   "high": closing + 1.0, "low": opening - 1.0, "close": closing,
                   "volume": index * 11}
            raw.append(row)
            observations.append({**row, "factor": 1.0, "lag_close": previous_close})
            previous_close = closing
            if index >= 16:
                predictions.append({"timestamp": timestamp, "contract_id": "NQH2026",
                                    "feature": feature, "label": feature + 2.0,
                                    "prediction": feature + 2.0})
        self.write_csv("raw/synthetic-bars.csv", RAW_COLUMNS, raw)
        self.write_csv("predictions.csv", PREDICTION_COLUMNS, predictions)
        self.write_json("model.json", {
            "schema_version": "icarus-qlib-native-model-v1",
            "model_class": "qlib.contrib.model.linear.LinearModel",
            "parameters": {"estimator": "ols", "alpha": 0.0, "fit_intercept": True,
                           "include_valid": False},
            "coefficients": [1.0], "intercept": 2.0,
            "train_timestamps": self.times[:16], "test_timestamps": self.times[16:],
            "feature_expressions": ["$close-$open"], "label_expression": "$high-$low",
        })
        self.write_json("experiment_plan.json", {
            "schema_version": "icarus-qlib-synthetic-plan-v1",
            "fixture_id": "icarus-qlib-synthetic-bars-v1",
            "claim_scope": "synthetic_api_interoperability",
            "feature": "same_bar_close_minus_open", "label": "same_bar_high_minus_low",
            "feature_expression": "$close-$open", "label_expression": "$high-$low",
            "rows": 24, "train_rows": 16, "test_rows": 8,
            "frequency": "5min", "contract_id": "NQH2026",
            "train_timestamps": self.times[:16], "test_timestamps": self.times[16:],
            "expected_relation": {"slope": 1.0, "intercept": 2.0},
            "no_hyperparameter_search": True, "test_used_for_fit": False, "forecasting_validated": False,
        })
        self.write_json("readback.json", {
            "schema_version": "icarus-qlib-native-readback-v1",
            "calendar": self.times, "instruments": ["NQH2026"], "observations": observations,
        })

    def write_csv(self, name, fields, rows):
        with (self.root / name).open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def read_csv(self, name):
        with (self.root / name).open(encoding="utf-8", newline="") as source:
            return list(csv.DictReader(source))

    def write_json(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def change_json(self, name, mutate):
        value = json.loads((self.root / name).read_text(encoding="utf-8"))
        mutate(value)
        self.write_json(name, value)

    def assert_rejected(self):
        with self.assertRaises(AcceptanceRejected):
            verify_synthetic_results(self.root)

    def test_recomputes_all_rows_and_predictions_without_native_dependency(self):
        receipt = verify_synthetic_results(self.root)
        self.assertEqual(receipt["rows_independently_rechecked"], 24)
        self.assertEqual(receipt["held_out_predictions_rechecked"], 8)
        self.assertEqual(receipt["synthetic_identity_max_absolute_error"], 0.0)
        self.assertFalse(receipt["forecasting_validated"])
        self.assertFalse(receipt["market_validated"])

    def test_missing_prediction_fails(self):
        self.write_csv("predictions.csv", PREDICTION_COLUMNS, self.read_csv("predictions.csv")[:-1])
        self.assert_rejected()

    def test_corrupt_prediction_fails(self):
        rows = self.read_csv("predictions.csv")
        rows[-1]["prediction"] = "27.0"
        self.write_csv("predictions.csv", PREDICTION_COLUMNS, rows)
        self.assert_rejected()

    def test_future_prediction_timestamp_fails(self):
        rows = self.read_csv("predictions.csv")
        rows[0]["timestamp"] = self.times[17]
        self.write_csv("predictions.csv", PREDICTION_COLUMNS, rows)
        self.assert_rejected()

    def test_nan_prediction_fails(self):
        rows = self.read_csv("predictions.csv")
        rows[0]["prediction"] = "NaN"
        self.write_csv("predictions.csv", PREDICTION_COLUMNS, rows)
        self.assert_rejected()

    def test_test_row_in_training_split_fails(self):
        self.change_json("model.json", lambda value: value["train_timestamps"].__setitem__(15, self.times[16]))
        self.assert_rejected()

    def test_incorrect_coefficient_fails(self):
        self.change_json("model.json", lambda value: value.update(coefficients=[0.5]))
        self.assert_rejected()

    def test_predeclared_test_split_mismatch_fails(self):
        self.change_json("experiment_plan.json", lambda value: value["test_timestamps"].reverse())
        self.assert_rejected()

    def test_integer_model_parameter_cannot_masquerade_as_boolean(self):
        self.change_json("model.json", lambda value: value["parameters"].update(fit_intercept=1))
        self.assert_rejected()

    def test_boolean_coefficient_is_not_a_number(self):
        self.change_json("model.json", lambda value: value.update(coefficients=[True]))
        self.assert_rejected()

    def test_incorrect_lagged_expression_fails(self):
        self.change_json("readback.json", lambda value: value["observations"][8].update(lag_close=0.0))
        self.assert_rejected()

    def test_incorrect_native_price_fails(self):
        self.change_json("readback.json", lambda value: value["observations"][2].update(close=0.0))
        self.assert_rejected()

    def test_non_raw_factor_fails(self):
        self.change_json("readback.json", lambda value: value["observations"][3].update(factor=2.0))
        self.assert_rejected()

    def test_instrument_alias_fails(self):
        self.change_json("readback.json", lambda value: value.update(instruments=["NQ"]))
        self.assert_rejected()

    def test_missing_raw_timestamp_fails(self):
        rows = self.read_csv("raw/synthetic-bars.csv")
        rows[8]["timestamp"] = self.times[9]
        self.write_csv("raw/synthetic-bars.csv", RAW_COLUMNS, rows)
        self.assert_rejected()

    def test_forecasting_claim_fails(self):
        self.change_json("experiment_plan.json", lambda value: value.update(claim_scope="financial_forecast"))
        self.assert_rejected()

    def test_holdout_fit_flag_fails(self):
        self.change_json("experiment_plan.json", lambda value: value.update(test_used_for_fit=True))
        self.assert_rejected()

    def test_duplicate_model_json_key_fails(self):
        path = self.root / "model.json"
        text = path.read_text(encoding="utf-8")
        path.write_text(text[:-1] + ',"coefficients":[1.0]}', encoding="utf-8")
        self.assert_rejected()


if __name__ == "__main__":
    unittest.main()
