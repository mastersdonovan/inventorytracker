"""Tests for the recommendation math. These run offline, with no database.

cd backend
python -m unittest tests.test_calculations -v
"""

import unittest

import numpy as np

from calculations import (
    DAYS_PER_WEEK,
    MIN_WEEKS,
    WEEKS_PER_MONTH,
    NotEnoughData,
    check_enough_weeks,
    purchase_plan,
    round_for_display,
    weighted_average,
)

ITEM = {"name": "x", "unit_cost": 1.0}


class TestWeightedAverage(unittest.TestCase):
    def test_readme_example(self):
        # Margins 1 and 3 -> weights 0.25 / 0.75 -> 10*0.25 + 20*0.75 = 17.5
        np.testing.assert_allclose(weighted_average([[10], [20]], [1, 3]), [17.5])

    def test_multiple_items(self):
        A = [[10, 100], [20, 200]]
        np.testing.assert_allclose(weighted_average(A, [1, 3]), [17.5, 175.0])

    def test_negative_margins_count_as_zero(self):
        # The -5 week gets no weight, so only the 20-unit week counts.
        np.testing.assert_allclose(weighted_average([[10], [20]], [-5, 2]), [20.0])

    def test_all_non_positive_margins_fall_back_to_equal_weights(self):
        np.testing.assert_allclose(weighted_average([[10], [20]], [0, -3]), [15.0])

    def test_single_week_is_allowed_here(self):
        # The 2-week minimum is a product rule, enforced by purchase_plan.
        np.testing.assert_allclose(weighted_average([[7, 3]], [4]), [7.0, 3.0])

    def test_scaling_margins_does_not_change_result(self):
        A = [[10, 1], [20, 5], [30, 2]]
        np.testing.assert_allclose(
            weighted_average(A, [1, 2, 3]), weighted_average(A, [100, 200, 300])
        )

    def test_result_stays_within_observed_range(self):
        rng = np.random.default_rng(0)
        A = rng.uniform(0, 100, size=(12, 4))
        b = rng.uniform(-50, 200, size=12)
        result = weighted_average(A, b)
        self.assertTrue(np.all(result >= A.min(axis=0) - 1e-9))
        self.assertTrue(np.all(result <= A.max(axis=0) + 1e-9))

    def test_does_not_modify_inputs(self):
        A = np.array([[10.0], [20.0]])
        b = np.array([-1.0, 3.0])
        weighted_average(A, b)
        np.testing.assert_array_equal(A, [[10.0], [20.0]])
        np.testing.assert_array_equal(b, [-1.0, 3.0])

    def test_rejects_malformed_input(self):
        bad = {
            "1-D A": ([1, 2, 3], [1, 2, 3]),
            "2-D b": ([[1], [2]], [[1], [2]]),
            "more weeks in A": ([[1], [2], [3]], [1, 2]),
            "more margins": ([[1]], [1, 2]),
            "no weeks": (np.zeros((0, 2)), []),
        }
        for label, (A, b) in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                weighted_average(A, b)

    def test_malformed_input_is_not_reported_as_not_enough_data(self):
        # Shape mismatches are bugs (500), not a user-facing 400.
        with self.assertRaises(ValueError) as ctx:
            weighted_average([[1], [2]], [1])
        self.assertNotIsInstance(ctx.exception, NotEnoughData)


class TestCheckEnoughWeeks(unittest.TestCase):
    def test_default_minimum(self):
        check_enough_weeks(MIN_WEEKS)
        with self.assertRaises(NotEnoughData):
            check_enough_weeks(MIN_WEEKS - 1)

    def test_message_matches_api_contract(self):
        with self.assertRaisesRegex(
            NotEnoughData, "^Need at least 2 weeks of data to calculate$"
        ):
            check_enough_weeks(1)


class TestRoundForDisplay(unittest.TestCase):
    def test_value_stored_just_below_half_rounds_up(self):
        # 13.35 is stored as 13.3499999...; the API has always shown 13.4.
        # Python's round(13.35, 1) gives 13.3. Found by comparing old and
        # new API output on random data.
        self.assertEqual(round_for_display(13.35), 13.4)

    def test_exact_half_rounds_to_even(self):
        # 0.25 is stored exactly, so 2.5 rounds to the even 2 -> 0.2.
        # JavaScript's Math.round would give 0.3; a browser port must match this.
        self.assertEqual(round_for_display(0.25), 0.2)
        self.assertEqual(round_for_display(0.75), 0.8)  # 7.5 -> even 8

    def test_decimals_none_returns_value_unrounded(self):
        self.assertEqual(round_for_display(17.5 / 7, None), 17.5 / 7)

    def test_custom_decimals(self):
        self.assertEqual(round_for_display(75.8333, 2), 75.83)
        self.assertEqual(round_for_display(75.8333, 0), 76.0)

    def test_always_returns_plain_float(self):
        for value in (np.float64(13.35), np.int64(4), 3, 2.5):
            for decimals in (1, None):
                with self.subTest(value=value, decimals=decimals):
                    self.assertIs(type(round_for_display(value, decimals)), float)


class TestPurchasePlan(unittest.TestCase):
    def test_conversions_and_rounding(self):
        (row,) = purchase_plan([[10], [20]], [1, 3], [ITEM])
        self.assertEqual(
            row,
            {
                "name": "x",
                "unit_cost": 1.0,
                "daily": 2.5,  # 17.5 / 7
                "weekly": 17.5,
                "monthly": 75.8,  # 17.5 * 52/12 = 75.833...
                "weekly_cost": 17.5,
            },
        )

    def test_raw_values_when_decimals_is_none(self):
        (row,) = purchase_plan([[10], [20]], [1, 3], [ITEM], decimals=None)
        self.assertAlmostEqual(row["daily"], 17.5 / DAYS_PER_WEEK)
        self.assertAlmostEqual(row["monthly"], 17.5 * WEEKS_PER_MONTH)

    def test_values_are_plain_floats(self):
        # NumPy floats leaking into the response would be a hidden dependency.
        (row,) = purchase_plan([[10], [20]], [1, 3], [ITEM])
        for key in ("daily", "weekly", "monthly"):
            self.assertIs(type(row[key]), float)

    def test_weekly_cost_uses_unrounded_quantity(self):
        item = {"name": "x", "unit_cost": 1000.0}
        (row,) = purchase_plan([[1.04], [1.04]], [1, 1], [item])
        self.assertEqual(row["weekly"], 1.0)
        self.assertAlmostEqual(row["weekly_cost"], 1040.0)

    def test_keeps_item_order(self):
        items = [{"name": "a", "unit_cost": 1.0}, {"name": "b", "unit_cost": 2.0}]
        plan = purchase_plan([[1, 9], [1, 9]], [1, 1], items)
        self.assertEqual([r["name"] for r in plan], ["a", "b"])
        self.assertEqual([r["weekly"] for r in plan], [1.0, 9.0])

    def test_no_variables(self):
        with self.assertRaisesRegex(NotEnoughData, "^No variables defined$"):
            purchase_plan(np.zeros((0, 0)), [], [])

    def test_no_variables_is_checked_before_week_count(self):
        # Matches the old route: with no items, that's the error shown first.
        with self.assertRaisesRegex(NotEnoughData, "variables"):
            purchase_plan(np.zeros((1, 0)), [5], [])

    def test_too_few_weeks(self):
        with self.assertRaises(NotEnoughData):
            purchase_plan([[10]], [1], [ITEM])

    def test_custom_minimum(self):
        (row,) = purchase_plan([[10]], [1], [ITEM], min_weeks=1)
        self.assertEqual(row["weekly"], 10.0)

    def test_column_count_must_match_variables(self):
        with self.assertRaises(ValueError) as ctx:
            purchase_plan([[1, 2], [3, 4]], [1, 1], [ITEM])
        self.assertNotIsInstance(ctx.exception, NotEnoughData)


if __name__ == "__main__":
    unittest.main(verbosity=2)
