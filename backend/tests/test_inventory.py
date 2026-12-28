"""Tests for Optimization on SQLite. These run offline (in-memory or temp files).

cd backend
python -m unittest tests.test_inventory -v
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np

import db
from optimization import DataIntegrityError, Optimization, _snapshot

A_DATA = [[100, 2.0, 20], [120, 1.8, 15], [90, 2.2, 30], [110, 2.0, 10]]
B_DATA = [95, 110, 80, 105]
VARS_DATA = [
    {"name": "units_purchased", "unit_cost": 2.0},
    {"name": "unit_cost", "unit_cost": 1.0},
    {"name": "current_stock", "unit_cost": 0.0},
]


def seed(opt, A=A_DATA, b=B_DATA, variables=VARS_DATA):
    for v in variables:
        opt.add_variable(v["name"], v["unit_cost"])
    for row, margin in zip(A, b):
        opt.add_week(row, margin)
    return opt


class OptimizationTestCase(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.opt = Optimization(self.conn)

    def seeded(self):
        return seed(self.opt)

    def assertNoOpenTransaction(self):
        self.assertFalse(self.conn.in_transaction)


# ---------------------------------------------------------------------------
# Construction / persistence
# ---------------------------------------------------------------------------


class TestPersistence(OptimizationTestCase):
    def test_initial_shape(self):
        A, b = self.seeded().get_matrix()
        self.assertEqual(A.shape, (4, 3))
        self.assertEqual(len(b), 4)

    def test_fresh_database_is_empty(self):
        A, b = self.opt.get_matrix()
        self.assertEqual(A.shape, (0, 0))
        self.assertEqual(len(b), 0)
        self.assertEqual(self.opt.get_variables(), [])
        self.assertEqual(self.opt.get_weeks(), [])

    def test_data_persists_across_connections(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.db"
            first = db.connect(path)
            seed(Optimization(first))
            first.close()

            second = db.connect(path)
            self.addCleanup(second.close)
            A, b, variables = Optimization(second).snapshot()
            np.testing.assert_array_equal(A, A_DATA)
            np.testing.assert_array_equal(b, B_DATA)
            self.assertEqual(variables, VARS_DATA)


# ---------------------------------------------------------------------------
# Weeks
# ---------------------------------------------------------------------------


class TestWeeks(OptimizationTestCase):
    def test_add_week(self):
        self.seeded().add_week([105, 2.1, 12], 100)
        A, b = self.opt.get_matrix()
        self.assertEqual(A.shape, (5, 3))
        np.testing.assert_array_equal(A[-1], [105, 2.1, 12])
        self.assertEqual(b[-1], 100)

    def test_add_week_wrong_length(self):
        self.seeded()
        with self.assertRaises(ValueError):
            self.opt.add_week([1, 2], 50)
        self.assertEqual(len(self.opt.get_weeks()), 4)
        self.assertNoOpenTransaction()

    def test_add_week_is_all_or_nothing(self):
        # The last value breaks a CHECK constraint after the week row and the
        # first usage rows were inserted. None of it may be kept.
        self.seeded()
        with self.assertRaises(sqlite3.IntegrityError):
            self.opt.add_week([1, 2, 2_000_000], 50)
        A, b = self.opt.get_matrix()
        self.assertEqual(A.shape, (4, 3))
        self.assertNoOpenTransaction()

    def test_update_week(self):
        self.seeded().update_week(0, [99, 2.05, 25], 90)
        A, b = self.opt.get_matrix()
        np.testing.assert_array_almost_equal(A[0], [99, 2.05, 25])
        self.assertAlmostEqual(b[0], 90)
        np.testing.assert_array_equal(A[1:], A_DATA[1:])  # others untouched

    def test_update_week_out_of_range(self):
        self.seeded()
        with self.assertRaises(IndexError):
            self.opt.update_week(99, [99, 2.05, 25], 90)
        self.assertNoOpenTransaction()

    def test_update_week_checks_index_before_length(self):
        # The API returns 404 for a bad index even if the body is also wrong.
        self.seeded()
        with self.assertRaises(IndexError):
            self.opt.update_week(99, [1], 90)

    def test_remove_week(self):
        self.seeded().remove_week(0)
        A, b = self.opt.get_matrix()
        self.assertEqual(A.shape, (3, 3))
        self.assertEqual(len(b), 3)

    def test_remove_middle_week_shifts_later_positions(self):
        self.seeded().remove_week(1)
        A, b = self.opt.get_matrix()
        np.testing.assert_array_equal(A, [A_DATA[0], A_DATA[2], A_DATA[3]])
        np.testing.assert_array_equal(b, [B_DATA[0], B_DATA[2], B_DATA[3]])

    def test_remove_week_removes_its_usage_rows(self):
        self.seeded().remove_week(0)
        n = self.conn.execute("SELECT count(*) FROM weekly_usage").fetchone()[0]
        self.assertEqual(n, 3 * 3)

    def test_remove_week_out_of_range(self):
        self.seeded()
        with self.assertRaises(IndexError):
            self.opt.remove_week(-1)

    def test_get_weeks(self):
        weeks = self.seeded().get_weeks()
        self.assertEqual(len(weeks), 4)
        self.assertEqual(weeks[0]["units"], [100, 2.0, 20])
        self.assertEqual(weeks[0]["margin"], 95)

    def test_get_weeks_returns_plain_floats(self):
        # The API turns these into JSON, so no NumPy types may leak out.
        week = self.seeded().get_weeks()[0]
        self.assertTrue(all(type(u) is float for u in week["units"]))
        self.assertIs(type(week["margin"]), float)


# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------


class TestVariables(OptimizationTestCase):
    def test_add_variable_adds_zero_column(self):
        self.seeded().add_variable("new", 1.5)
        A, _ = self.opt.get_matrix()
        self.assertEqual(A.shape, (4, 4))
        np.testing.assert_array_equal(A[:, 3], np.zeros(4))

    def test_add_variable_returns_all_variables(self):
        result = self.opt.add_variable("a", 1.0)
        self.assertEqual(result, [{"name": "a", "unit_cost": 1.0}])

    def test_add_variable_is_all_or_nothing(self):
        # Make the backfill step fail after the item row is inserted. A
        # temporary trigger exists only on this connection, for this test.
        self.seeded()
        self.conn.execute(
            """
            CREATE TEMP TRIGGER fail_backfill BEFORE INSERT ON weekly_usage
            BEGIN SELECT RAISE(ABORT, 'simulated failure'); END
            """
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "simulated failure"):
            self.opt.add_variable("new", 1.5)
        self.conn.execute("DROP TRIGGER fail_backfill")
        self.assertEqual(self.opt.get_variables(), VARS_DATA)  # item not kept
        self.opt.get_matrix()  # and no week is missing a value
        self.assertNoOpenTransaction()

    def test_update_variable(self):
        result = self.seeded().update_variable(1, "renamed", 9.5)
        self.assertEqual(result[1], {"name": "renamed", "unit_cost": 9.5})
        self.assertEqual(result[0], VARS_DATA[0])  # others untouched

    def test_update_variable_out_of_range(self):
        self.seeded()
        with self.assertRaises(IndexError):
            self.opt.update_variable(99, "x", 1.0)

    def test_remove_variable(self):
        self.seeded().remove_variable(0)
        A, _ = self.opt.get_matrix()
        self.assertEqual(A.shape, (4, 2))
        self.assertEqual(len(self.opt.get_variables()), 2)

    def test_remove_middle_variable_removes_its_column(self):
        self.seeded().remove_variable(1)
        A, _ = self.opt.get_matrix()
        np.testing.assert_array_equal(A, np.array(A_DATA)[:, [0, 2]])
        names = [v["name"] for v in self.opt.get_variables()]
        self.assertEqual(names, ["units_purchased", "current_stock"])

    def test_remove_last_variable_clears_weeks(self):
        self.seeded()
        for _ in range(3):
            self.opt.remove_variable(0)
        A, b = self.opt.get_matrix()
        self.assertEqual(A.shape, (0, 0))
        self.assertEqual(len(b), 0)

    def test_add_variable_and_week_after_clear(self):
        self.seeded()
        for _ in range(3):
            self.opt.remove_variable(0)
        self.opt.add_variable("a", 1.0)
        self.opt.add_week([5], 10)
        A, _ = self.opt.get_matrix()
        self.assertEqual(A.shape, (1, 1))

    def test_get_variables_returns_copies(self):
        self.seeded().get_variables()[0]["name"] = "changed"
        self.assertEqual(self.opt.get_variables()[0]["name"], "units_purchased")

    def test_clear_deletes_weeks_but_keeps_items(self):
        self.seeded().clear()
        self.assertEqual(self.opt.get_weeks(), [])
        self.assertEqual(self.opt.get_variables(), VARS_DATA)


# ---------------------------------------------------------------------------
# Positions: negative indexes and stray weeks
# ---------------------------------------------------------------------------


class TestPositions(OptimizationTestCase):
    def test_negative_index_never_touches_the_first_row(self):
        # SQLite treats OFFSET -1 as OFFSET 0; position -1 must not mean 0.
        self.seeded()
        calls = {
            "update_variable": lambda: self.opt.update_variable(-1, "x", 1.0),
            "remove_variable": lambda: self.opt.remove_variable(-1),
            "update_week": lambda: self.opt.update_week(-1, [1, 2, 3], 1),
            "remove_week": lambda: self.opt.remove_week(-1),
        }
        for label, call in calls.items():
            with self.subTest(label), self.assertRaises(IndexError):
                call()
        A, b, variables = self.opt.snapshot()
        np.testing.assert_array_equal(A, A_DATA)
        np.testing.assert_array_equal(b, B_DATA)
        self.assertEqual(variables, VARS_DATA)
        self.assertNoOpenTransaction()

    def test_stray_week_with_no_items_is_hidden_then_reset(self):
        # Old behavior: a week added with no items is invisible, and adding
        # the first item starts from a clean slate.
        self.opt.add_week([], 10)
        self.assertEqual(self.opt.get_weeks(), [])
        self.opt.add_variable("a", 1.0)
        self.assertEqual(self.opt.get_weeks(), [])


# ---------------------------------------------------------------------------
# Every week has a value for every item
# ---------------------------------------------------------------------------


class TestIntegrity(OptimizationTestCase):
    def _delete_one_usage_row(self):
        """Simulate a bug: remove week 0's value for the last item."""
        self.conn.execute(
            """
            DELETE FROM weekly_usage
            WHERE week_id = (SELECT min(id) FROM weeks)
              AND item_id = (SELECT max(id) FROM items)
            """
        )

    def test_missing_value_raises_instead_of_shifting_columns(self):
        self.seeded()
        self._delete_one_usage_row()
        with self.assertRaisesRegex(DataIntegrityError, "1 weekly_usage value"):
            self.opt.get_matrix()
        with self.assertRaises(DataIntegrityError):
            self.opt.get_weeks()
        self.assertNoOpenTransaction()

    def test_update_week_repairs_a_missing_value(self):
        self.seeded()
        self._delete_one_usage_row()
        self.opt.update_week(0, [1, 2, 3], 50)
        A, _ = self.opt.get_matrix()
        np.testing.assert_array_equal(A[0], [1, 2, 3])


# ---------------------------------------------------------------------------
# Two connections at once (what two simultaneous requests look like)
# ---------------------------------------------------------------------------


class TestConcurrency(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.db"
        self.conn = db.connect(path)
        self.addCleanup(self.conn.close)
        self.opt = seed(Optimization(self.conn))
        # The "other request". timeout=0: fail at once if locked, don't wait.
        self.other = sqlite3.connect(path, timeout=0, isolation_level=None)
        self.addCleanup(self.other.close)

    def test_no_write_can_land_inside_a_snapshot(self):
        with _snapshot(self.conn):
            self.conn.execute("SELECT count(*) FROM items").fetchone()
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                self.other.execute(
                    "INSERT INTO items (name, unit_cost) VALUES ('x', 1)"
                )
        # Once the snapshot ends, the same write goes through.
        self.other.execute("INSERT INTO items (name, unit_cost) VALUES ('x', 1)")

    def test_row_cannot_change_between_finding_and_updating_it(self):
        # Right after update_variable turns position 0 into an id, the other
        # connection tries to delete that row. It must be locked out, and
        # the update must land on the row that was found.
        real_id_at = self.opt._id_at
        blocked = []

        def find_then_interfere(table, index):
            found = real_id_at(table, index)
            try:
                self.other.execute("DELETE FROM items WHERE id = ?", (found,))
            except sqlite3.OperationalError as e:
                blocked.append(str(e))
            return found

        self.opt._id_at = find_then_interfere
        self.opt.update_variable(0, "renamed", 9.0)

        self.assertEqual(len(blocked), 1)
        self.assertIn("locked", blocked[0])
        self.assertEqual(
            self.opt.get_variables()[0], {"name": "renamed", "unit_cost": 9.0}
        )


# ---------------------------------------------------------------------------
# Calculation
# ---------------------------------------------------------------------------


class TestCalculation(OptimizationTestCase):
    def test_weighted_average_length(self):
        self.assertEqual(len(self.seeded().get_weighted_average()), 3)

    def test_weighted_average_favors_high_margin_weeks(self):
        seed(
            self.opt,
            A=[[10], [20]],
            b=[1, 3],
            variables=[{"name": "x", "unit_cost": 1.0}],
        )
        # weights 0.25 / 0.75  ->  10*0.25 + 20*0.75 = 17.5
        np.testing.assert_array_almost_equal(self.opt.get_weighted_average(), [17.5])

    def test_weighted_average_needs_two_weeks(self):
        self.seeded()
        for _ in range(3):
            self.opt.remove_week(0)
        with self.assertRaises(ValueError):
            self.opt.get_weighted_average()


if __name__ == "__main__":
    unittest.main(verbosity=2)
