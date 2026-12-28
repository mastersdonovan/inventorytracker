"""Tests for db.py and the schema. These run offline (in-memory or temp files).

cd backend
python -m unittest tests.test_db -v
"""

import os
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import db
from validation import MAX_ABS_MARGIN, MAX_NAME_LENGTH, MAX_UNIT_COST, MAX_UNITS


def add_item(conn, name="flour", unit_cost=2.5):
    return conn.execute(
        "INSERT INTO items (name, unit_cost) VALUES (?, ?)", (name, unit_cost)
    ).lastrowid


def add_week(conn, margin=100.0):
    return conn.execute("INSERT INTO weeks (margin) VALUES (?)", (margin,)).lastrowid


def add_usage(conn, week_id, item_id, units=5.0):
    conn.execute(
        "INSERT INTO weekly_usage (week_id, item_id, units) VALUES (?, ?, ?)",
        (week_id, item_id, units),
    )


def open_db(test, *args, **kwargs):
    """Connect, and close the connection when the test finishes."""
    conn = db.connect(*args, **kwargs)
    test.addCleanup(conn.close)
    return conn


def count(conn, table):
    # Table names can't be placeholders; only call this with fixed names.
    assert table in {"items", "weeks", "weekly_usage"}
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write_migrations(self, files):
        mdir = self.tmp / "migrations"
        mdir.mkdir(exist_ok=True)
        for name, sql in files.items():
            (mdir / name).write_text(sql, encoding="utf-8")
        return mdir


# ---------------------------------------------------------------------------
# Connection settings
# ---------------------------------------------------------------------------


class TestConnect(TempDirTestCase):
    def test_fresh_database_gets_schema_and_version(self):
        conn = open_db(self, ":memory:")
        names = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
            )
        }
        self.assertEqual(
            names, {"items", "weeks", "weekly_usage", "weekly_usage_item_id"}
        )
        self.assertEqual(db.schema_version(conn), 1)

    def test_foreign_keys_are_on(self):
        conn = open_db(self, ":memory:")
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_trusted_schema_is_off(self):
        conn = open_db(self, ":memory:")
        self.assertEqual(conn.execute("PRAGMA trusted_schema").fetchone()[0], 0)

    def test_rows_support_access_by_column_name(self):
        conn = open_db(self, ":memory:")
        add_item(conn, "eggs", 3.0)
        row = conn.execute("SELECT name, unit_cost FROM items").fetchone()
        self.assertEqual((row["name"], row["unit_cost"]), ("eggs", 3.0))
        self.assertEqual(dict(row), {"name": "eggs", "unit_cost": 3.0})

    def test_no_transaction_left_open(self):
        conn = open_db(self, ":memory:")
        self.assertFalse(conn.in_transaction)

    def test_reconnecting_to_a_file_keeps_data_and_version(self):
        path = self.tmp / "test.db"
        conn = db.connect(path)
        add_item(conn)
        conn.close()
        conn = db.connect(path)
        self.assertEqual(db.schema_version(conn), 1)
        self.assertEqual(count(conn, "items"), 1)
        conn.close()

    @unittest.skipIf(os.name == "nt", "POSIX file permissions")
    def test_new_database_file_is_owner_only(self):
        path = self.tmp / "test.db"
        db.connect(path).close()
        self.assertEqual(stat.S_IMODE(path.stat().st_mode) & 0o077, 0)

    def test_database_path_env_var(self):
        path = str(self.tmp / "from_env.db")
        with mock.patch.dict(os.environ, {"DATABASE_PATH": path}):
            self.assertEqual(db.database_path(), path)
            db.connect().close()
        self.assertTrue(os.path.exists(path))

    def test_database_path_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(db.database_path(), str(db.DEFAULT_DATABASE_PATH))


# ---------------------------------------------------------------------------
# Migrations
# ---------------------------------------------------------------------------


class TestMigrations(TempDirTestCase):
    def test_applies_only_newer_migrations(self):
        mdir = self.write_migrations({"001_a.sql": "CREATE TABLE a (x INTEGER);"})
        path = self.tmp / "test.db"
        db.connect(path, migrations_dir=mdir).close()

        (mdir / "002_b.sql").write_text("CREATE TABLE b (y INTEGER);")
        conn = db.connect(path, migrations_dir=mdir)  # would fail if 001 re-ran
        self.assertEqual(db.schema_version(conn), 2)
        conn.close()

    def test_failed_migration_leaves_no_trace(self):
        mdir = self.write_migrations({"001_a.sql": "CREATE TABLE a (x INTEGER);"})
        path = self.tmp / "test.db"
        db.connect(path, migrations_dir=mdir).close()

        # 002 creates a table, then hits an error partway through.
        (mdir / "002_bad.sql").write_text(
            "CREATE TABLE half_done (y INTEGER);\nTHIS IS NOT SQL;"
        )
        with self.assertRaises(sqlite3.OperationalError):
            db.connect(path, migrations_dir=mdir)

        raw = sqlite3.connect(path)
        self.assertEqual(raw.execute("PRAGMA user_version").fetchone()[0], 1)
        tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
        self.assertNotIn("half_done", tables)
        raw.close()

    def test_refuses_database_newer_than_code(self):
        mdir = self.write_migrations({"001_a.sql": "CREATE TABLE a (x INTEGER);"})
        path = self.tmp / "test.db"
        raw = sqlite3.connect(path)
        raw.execute("PRAGMA user_version = 5")
        raw.close()
        with self.assertRaisesRegex(db.MigrationError, "version 5"):
            db.connect(path, migrations_dir=mdir)

    def test_missing_migrations_folder_fails_loudly(self):
        with self.assertRaisesRegex(db.MigrationError, "folder not found"):
            db.connect(":memory:", migrations_dir=self.tmp / "nope")

    def test_empty_migrations_folder_fails_loudly(self):
        mdir = self.write_migrations({})
        with self.assertRaisesRegex(db.MigrationError, "No migration files"):
            db.connect(":memory:", migrations_dir=mdir)

    def test_rejects_gap_in_numbering(self):
        mdir = self.write_migrations({"001_a.sql": "", "003_c.sql": ""})
        with self.assertRaisesRegex(db.MigrationError, "no gaps"):
            db.connect(":memory:", migrations_dir=mdir)

    def test_rejects_duplicate_numbers(self):
        mdir = self.write_migrations({"001_a.sql": "", "001_b.sql": ""})
        with self.assertRaisesRegex(db.MigrationError, "already exists"):
            db.connect(":memory:", migrations_dir=mdir)

    def test_rejects_badly_named_file(self):
        mdir = self.write_migrations({"init.sql": ""})
        with self.assertRaisesRegex(db.MigrationError, "must be named"):
            db.connect(":memory:", migrations_dir=mdir)

    def test_failed_connect_closes_the_connection(self):
        mdir = self.write_migrations({"001_a.sql": "", "003_c.sql": ""})
        opened = []
        real_connect = sqlite3.connect

        def recording_connect(*args, **kwargs):
            opened.append(real_connect(*args, **kwargs))
            return opened[-1]

        with mock.patch("db.sqlite3.connect", side_effect=recording_connect):
            with self.assertRaises(db.MigrationError):
                db.connect(":memory:", migrations_dir=mdir)
        self.assertEqual(len(opened), 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            opened[0].execute("SELECT 1")  # raises only if it was closed


# ---------------------------------------------------------------------------
# transaction()
# ---------------------------------------------------------------------------


class TestTransaction(unittest.TestCase):
    def setUp(self):
        self.conn = open_db(self, ":memory:")

    def test_commits_on_success(self):
        with db.transaction(self.conn):
            add_item(self.conn, "a")
            add_item(self.conn, "b")
        self.assertEqual(count(self.conn, "items"), 2)
        self.assertFalse(self.conn.in_transaction)

    def test_rolls_back_everything_on_error(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with db.transaction(self.conn):
                add_item(self.conn, "a")
                add_item(self.conn, "")  # violates CHECK
        self.assertEqual(count(self.conn, "items"), 0)
        self.assertFalse(self.conn.in_transaction)

    def test_rolls_back_on_non_database_error(self):
        with self.assertRaises(ZeroDivisionError):
            with db.transaction(self.conn):
                add_item(self.conn, "a")
                1 / 0
        self.assertEqual(count(self.conn, "items"), 0)


# ---------------------------------------------------------------------------
# Schema constraints
# ---------------------------------------------------------------------------


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.conn = open_db(self, ":memory:")
        self.item = add_item(self.conn)
        self.week = add_week(self.conn)
        add_usage(self.conn, self.week, self.item)

    def assertRejected(self, fn, *args):
        with self.assertRaises(sqlite3.IntegrityError):
            fn(self.conn, *args)

    def test_rejects_bad_items(self):
        bad = {
            "blank name": ("", 1),
            "untrimmed name": (" flour", 1),
            "name too long": ("x" * (MAX_NAME_LENGTH + 1), 1),
            "null name": (None, 1),
            "negative cost": ("a", -0.01),
            "cost too large": ("a", MAX_UNIT_COST + 1),
            "text cost": ("a", "cheap"),
            "NaN cost": ("a", float("nan")),
            "infinite cost": ("a", float("inf")),
        }
        for label, args in bad.items():
            with self.subTest(label):
                self.assertRejected(add_item, *args)

    def test_rejects_bad_weeks(self):
        for label, margin in {
            "margin too large": MAX_ABS_MARGIN + 1,
            "margin too negative": -MAX_ABS_MARGIN - 1,
            "infinite margin": float("-inf"),
            "NaN margin": float("nan"),
            "text margin": "lots",
        }.items():
            with self.subTest(label):
                self.assertRejected(add_week, margin)

    def test_rejects_bad_usage(self):
        other_item = add_item(self.conn, "eggs")
        for label, args in {
            "negative units": (self.week, other_item, -1),
            "units too large": (self.week, other_item, MAX_UNITS + 1),
            "missing week": (9999, other_item, 1),
            "missing item": (self.week, 9999, 1),
            "duplicate week and item": (self.week, self.item, 2),
        }.items():
            with self.subTest(label):
                self.assertRejected(add_usage, *args)

    def test_limits_match_validation(self):
        # Values at each limit must be accepted, so the database and
        # validation.py agree exactly. Rejection just past each limit is
        # covered above.
        item = add_item(self.conn, "x" * MAX_NAME_LENGTH, MAX_UNIT_COST)
        week = add_week(self.conn, -MAX_ABS_MARGIN)
        add_week(self.conn, MAX_ABS_MARGIN)
        add_usage(self.conn, week, item, MAX_UNITS)
        add_usage(self.conn, self.week, item, 0)
        add_item(self.conn, "free", 0)

    def test_negative_margin_allowed(self):
        add_week(self.conn, -50.0)

    def test_sql_injection_is_stored_as_text(self):
        evil = "'; DROP TABLE items; --"
        item_id = add_item(self.conn, evil)
        row = self.conn.execute(
            "SELECT name FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        self.assertEqual(row["name"], evil)
        self.assertEqual(count(self.conn, "items"), 2)

    def test_deleting_a_week_deletes_its_usage(self):
        self.conn.execute("DELETE FROM weeks WHERE id = ?", (self.week,))
        self.assertEqual(count(self.conn, "weekly_usage"), 0)
        self.assertEqual(count(self.conn, "items"), 1)

    def test_deleting_an_item_deletes_its_usage(self):
        self.conn.execute("DELETE FROM items WHERE id = ?", (self.item,))
        self.assertEqual(count(self.conn, "weekly_usage"), 0)
        self.assertEqual(count(self.conn, "weeks"), 1)

    def test_ids_are_never_reused(self):
        newest = add_item(self.conn, "eggs")
        self.conn.execute("DELETE FROM items WHERE id = ?", (newest,))
        self.assertGreater(add_item(self.conn, "milk"), newest)

    def test_new_rows_sort_last_by_id(self):
        # Step 2 maps API positions to rows with ORDER BY id.
        add_item(self.conn, "b")
        add_item(self.conn, "c")
        names = [
            r["name"] for r in self.conn.execute("SELECT name FROM items ORDER BY id")
        ]
        self.assertEqual(names, ["flour", "b", "c"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
