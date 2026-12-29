"""Validation tests. These run offline, on a temporary SQLite file.

cd backend
python -m unittest tests.test_validation -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from validation import (
    MAX_ITEMS,
    MAX_NAME_LENGTH,
    ValidationError,
    parse_variable,
    parse_week,
)


TOO_LONG_NAME = "x" * (MAX_NAME_LENGTH + 1)

# ---------------------------------------------------------------------------
# parse_variable
# ---------------------------------------------------------------------------


class TestParseVariable(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(
            parse_variable({"name": " flour ", "unit_cost": 2.5}), ("flour", 2.5)
        )

    def test_integer_cost_becomes_float(self):
        name, cost = parse_variable({"name": "eggs", "unit_cost": 3})
        self.assertIsInstance(cost, float)

    def test_zero_cost_allowed(self):
        _, cost = parse_variable({"name": "free sample", "unit_cost": 0})
        self.assertEqual(cost, 0.0)

    def test_rejects(self):
        bad = {
            "body not an object": ["name", 1],
            "body is None": None,
            "missing name": {"unit_cost": 1},
            "blank name": {"name": "   ", "unit_cost": 1},
            "non-string name": {"name": 123, "unit_cost": 1},
            "dict name": {"name": {"a": 1}, "unit_cost": 1},
            "name too long": {"name": TOO_LONG_NAME, "unit_cost": 1},
            "missing cost": {"name": "a"},
            "null cost": {"name": "a", "unit_cost": None},
            "string cost": {"name": "a", "unit_cost": "2.5"},
            "boolean cost": {"name": "a", "unit_cost": True},
            "negative cost": {"name": "a", "unit_cost": -1},
            "NaN cost": {"name": "a", "unit_cost": float("nan")},
            "infinite cost": {"name": "a", "unit_cost": float("inf")},
            "huge cost": {"name": "a", "unit_cost": 1e12},
        }
        for label, body in bad.items():
            with self.subTest(label), self.assertRaises(ValidationError):
                parse_variable(body)


# ---------------------------------------------------------------------------
# parse_week
# ---------------------------------------------------------------------------


class TestParseWeek(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(
            parse_week({"units": [1, 2.5, 0], "margin": -40}), ([1.0, 2.5, 0.0], -40.0)
        )

    def test_negative_margin_allowed(self):
        # The weighting step treats negative margins as zero, so they are valid input.
        self.assertEqual(parse_week({"units": [1], "margin": -5})[1], -5.0)

    def test_empty_units_list_passes_here(self):
        # Length vs. item count is checked by Optimization, not here.
        self.assertEqual(parse_week({"units": [], "margin": 1})[0], [])

    def test_rejects(self):
        bad = {
            "body not an object": "hello",
            "missing units": {"margin": 1},
            "units is a string": {"units": "ab", "margin": 1},
            "units is a number": {"units": 5, "margin": 1},
            "units is an object": {"units": {"0": 1}, "margin": 1},
            "string in units": {"units": ["x"], "margin": 1},
            "numeric string": {"units": ["1"], "margin": 1},
            "null in units": {"units": [None], "margin": 1},
            "nested list": {"units": [[1]], "margin": 1},
            "boolean in units": {"units": [True], "margin": 1},
            "negative units": {"units": [-1], "margin": 1},
            "NaN in units": {"units": [float("nan")], "margin": 1},
            "too many units": {"units": [1] * (MAX_ITEMS + 1), "margin": 1},
            "missing margin": {"units": [1]},
            "string margin": {"units": [1], "margin": "nan"},
            "NaN margin": {"units": [1], "margin": float("nan")},
            "infinite margin": {"units": [1], "margin": float("-inf")},
        }
        for label, body in bad.items():
            with self.subTest(label), self.assertRaises(ValidationError):
                parse_week(body)

    def test_error_names_the_bad_index(self):
        with self.assertRaisesRegex(
            ValidationError, "^Units for item 3 must be a number"
        ):
            parse_week({"units": [1, 2, "x"], "margin": 1})


# ---------------------------------------------------------------------------
# API end to end, on a temporary database file
# ---------------------------------------------------------------------------


class TestApiValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import api

        cls.api = api
        cls.client = api.app.test_client()

    def setUp(self):
        # A fresh database file per test. Not ":memory:": each request opens
        # its own connection, and every :memory: connection is a new, empty
        # database.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.api.app.config["DATABASE_PATH"] = str(Path(tmp.name) / "test.db")
        self.addCleanup(self.api.app.config.__setitem__, "DATABASE_PATH", None)
        r = self.client.post("/api/variables", json={"name": "flour", "unit_cost": 2})
        self.assertEqual(r.status_code, 201)

    def _post_raw(self, path, raw):
        return self.client.post(path, data=raw, content_type="application/json")

    def test_valid_week_is_stored_as_numbers(self):
        r = self.client.post("/api/weeks", json={"units": [5], "margin": 10})
        self.assertEqual(r.status_code, 201)
        weeks = self.client.get("/api/weeks").get_json()
        self.assertEqual(weeks, [{"units": [5.0], "margin": 10.0}])

    def test_bad_weeks_get_400_and_store_nothing(self):
        for body in (
            {"units": ["x"], "margin": 1},
            {"units": 5, "margin": 1},
            {"units": [1], "margin": "nan"},
            ["not", "an", "object"],
        ):
            with self.subTest(body=body):
                r = self.client.post("/api/weeks", json=body)
                self.assertEqual(r.status_code, 400)
                self.assertIn("error", r.get_json())
        self.assertEqual(self.client.get("/api/weeks").get_json(), [])

    def test_nan_literal_in_raw_json_is_rejected(self):
        # Python's json module accepts the bare token NaN; we must not.
        r = self._post_raw("/api/weeks", '{"units": [1], "margin": NaN}')
        self.assertEqual(r.status_code, 400)

    def test_wrong_length_still_400(self):
        r = self.client.post("/api/weeks", json={"units": [1, 2], "margin": 1})
        self.assertEqual(r.status_code, 400)

    def test_invalid_json_body(self):
        r = self._post_raw("/api/variables", "{not json")
        self.assertEqual(r.status_code, 400)

    def test_oversized_body_is_413(self):
        body = {"name": "a", "unit_cost": 1, "pad": "x" * 70_000}
        r = self._post_raw("/api/variables", json.dumps(body))
        self.assertEqual(r.status_code, 413)

    def test_bad_variable_update_is_400_not_404(self):
        r = self.client.put("/api/variables/0", json={"name": "", "unit_cost": 1})
        self.assertEqual(r.status_code, 400)

    def test_unknown_route_is_json_404(self):
        r = self.client.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json(), {"error": "Not found"})

    def test_wrong_method_is_json_405_with_allow_header(self):
        r = self.client.patch("/api/variables")
        self.assertEqual(r.status_code, 405)
        self.assertEqual(r.get_json(), {"error": "Method not allowed"})
        self.assertIn("POST", r.headers["Allow"])

    def test_crash_is_json_500_without_details(self):
        with (
            mock.patch.object(
                self.api.Optimization,
                "get_variables",
                side_effect=RuntimeError("secret detail"),
            ),
            self.assertLogs(self.api.app.logger, "ERROR") as logs,
        ):
            r = self.client.get("/api/variables")
        self.assertEqual(r.status_code, 500)
        self.assertIn("500", r.get_json()["error"])
        self.assertNotIn("secret detail", r.get_data(as_text=True))
        self.assertIn("secret detail", "\n".join(logs.output))

    def test_responses_are_valid_json(self):
        self.client.post("/api/weeks", json={"units": [5], "margin": 10})
        raw = self.client.get("/api/weeks").get_data(as_text=True)

        def reject(token):
            raise AssertionError(f"response contains non-JSON token {token}")

        json.loads(raw, parse_constant=reject)


class TestApiDoesNotUseMongo(unittest.TestCase):
    def test_importing_api_does_not_load_mongo(self):
        import api  # noqa: F401

        self.assertNotIn("store", sys.modules)
        self.assertNotIn("pymongo", sys.modules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
