"""Inventory data stored in SQLite.

Optimization wraps one database connection (see db.connect). Items, called
"variables" in the API, and weeks are addressed by position (0, 1, 2, ...) in
the order they were added, which is ORDER BY id. That is how the API and the
frontend refer to them.

Every write that touches more than one row, or that turns a position into an
id and then changes that row, runs in a single transaction. Reads that need
several queries run in a read snapshot so they never see a half-finished write.
"""

from contextlib import contextmanager

import numpy as np

from calculations import check_enough_weeks, weighted_average
from db import transaction


class DataIntegrityError(RuntimeError):
    """The database breaks a rule the code relies on (a bug, not bad input)."""


@contextmanager
def _snapshot(conn):
    """Run several SELECTs against one consistent view of the data.

    A deferred transaction holds SQLite's shared lock from the first read
    until COMMIT, so no write can land in between. Nothing is written, so
    COMMIT only releases the lock.
    """
    conn.execute("BEGIN")
    try:
        yield
    finally:
        conn.execute("COMMIT")


class Optimization:
    def __init__(self, conn):
        self.conn = conn

    # variables
    def get_variables(self):
        rows = self.conn.execute("SELECT name, unit_cost FROM items ORDER BY id")
        return [dict(row) for row in rows]

    def add_variable(self, name, unit_cost):
        with transaction(self.conn):
            if not self._item_ids():
                # Weeks can't meaningfully exist with no items. Matches the old
                # behavior of resetting the weeks when the first item is added.
                self._delete_all_weeks()
            item_id = self.conn.execute(
                "INSERT INTO items (name, unit_cost) VALUES (?, ?)",
                (name, unit_cost),
            ).lastrowid
            # every week needs a value for each item. past weeks get 0
            self.conn.execute(
                """
                INSERT INTO weekly_usage (week_id, item_id, units)
                SELECT id, ?, 0 FROM weeks
                """,
                (item_id,),
            )
        return self.get_variables()

    def update_variable(self, index, name, unit_cost):
        with transaction(self.conn):
            item_id = self._item_id_at(index)
            self.conn.execute(
                "UPDATE items SET name = ?, unit_cost = ? WHERE id = ?",
                (name, unit_cost, item_id),
            )
        return self.get_variables()

    def remove_variable(self, index):
        with transaction(self.conn):
            item_id = self._item_id_at(index)
            # ON DELETE CASCADE removes this item's weekly_usage rows.
            self.conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
            if not self._item_ids():
                self._delete_all_weeks()
        return self.get_variables()

    def clear(self):
        """Delete all recorded weeks. Items are kept."""
        with transaction(self.conn):
            self._delete_all_weeks()

    # weeks

    def get_weeks(self):
        A, b, variables = self.snapshot()
        if not variables:
            return []
        return [
            {"units": row, "margin": margin}
            for row, margin in zip(A.tolist(), b.tolist())
        ]

    def add_week(self, week_data, margin):
        with transaction(self.conn):
            item_ids = self._item_ids()
            self._check_week_length(week_data, item_ids)
            week_id = self.conn.execute(
                "INSERT INTO weeks (margin) VALUES (?)", (margin,)
            ).lastrowid
            self.conn.executemany(
                "INSERT INTO weekly_usage (week_id, item_id, units) VALUES (?, ?, ?)",
                [
                    (week_id, item_id, units)
                    for item_id, units in zip(item_ids, week_data)
                ],
            )

    def update_week(self, week_index, week_data, margin):
        with transaction(self.conn):
            week_id = self._week_id_at(week_index)  # 404 is checked before 400
            item_ids = self._item_ids()
            self._check_week_length(week_data, item_ids)
            self.conn.execute(
                "UPDATE weeks SET margin = ? WHERE id = ?", (margin, week_id)
            )
            # Upsert, so a missing row is repaired with the new value rather
            # than the update silently skipping it.
            self.conn.executemany(
                """
                INSERT INTO weekly_usage (week_id, item_id, units) VALUES (?, ?, ?)
                ON CONFLICT (week_id, item_id) DO UPDATE SET units = excluded.units
                """,
                [
                    (week_id, item_id, units)
                    for item_id, units in zip(item_ids, week_data)
                ],
            )

    def remove_week(self, week_index):
        with transaction(self.conn):
            week_id = self._week_id_at(week_index)
            # ON DELETE CASCADE removes this week's weekly_usage rows.
            self.conn.execute("DELETE FROM weeks WHERE id = ?", (week_id,))

    # reading everything at once

    def snapshot(self):
        """Return (A, b, variables), all read from the same moment.

        A: weeks x items float array of units. b: float array of margins.
        variables: list of {"name", "unit_cost"}. Rows and columns are in
        position order. Raises DataIntegrityError if any week is missing a
        value for any item, rather than letting later values shift columns.
        """
        with _snapshot(self.conn):
            items = self.conn.execute(
                "SELECT id, name, unit_cost FROM items ORDER BY id"
            ).fetchall()
            weeks = self.conn.execute(
                "SELECT id, margin FROM weeks ORDER BY id"
            ).fetchall()
            usage = self.conn.execute(
                "SELECT week_id, item_id, units FROM weekly_usage"
            ).fetchall()

        item_ids = [item["id"] for item in items]
        variables = [{"name": i["name"], "unit_cost": i["unit_cost"]} for i in items]
        column = {item_id: j for j, item_id in enumerate(item_ids)}
        row = {week["id"]: i for i, week in enumerate(weeks)}
        A = np.full((len(weeks), len(item_ids)), np.nan)
        for u in usage:
            A[row[u["week_id"]], column[u["item_id"]]] = u["units"]
        if np.isnan(A).any():
            missing = int(np.isnan(A).sum())
            raise DataIntegrityError(
                f"{missing} weekly_usage value(s) missing; every week must "
                f"have a value for every item."
            )
        b = np.array([week["margin"] for week in weeks], dtype=float)
        return A, b, variables

    def get_matrix(self):
        """Return (A, b) as described in snapshot()."""
        A, b, _ = self.snapshot()
        return A, b

    # calculation

    def get_weighted_average(self):
        """Margin-weighted average units per variable across all weeks.
        The math lives in calculations.weighted_average."""
        A, b = self.get_matrix()
        check_enough_weeks(len(b))
        return weighted_average(A, b)

    # helpers (call these inside a transaction or snapshot)

    def _item_ids(self):
        return [r[0] for r in self.conn.execute("SELECT id FROM items ORDER BY id")]

    def _item_id_at(self, index):
        return self._id_at("items", index)

    def _week_id_at(self, index):
        return self._id_at("weeks", index)

    def _id_at(self, table, index):
        """Turn a position into a row id, or raise IndexError.

        SQLite treats a negative OFFSET as 0, so without the check below,
        position -1 would quietly return the first row.
        """
        if index < 0:
            raise IndexError("Index out of range")
        query = {
            "items": "SELECT id FROM items ORDER BY id LIMIT 1 OFFSET ?",
            "weeks": "SELECT id FROM weeks ORDER BY id LIMIT 1 OFFSET ?",
        }[table]
        found = self.conn.execute(query, (index,)).fetchone()
        if found is None:
            raise IndexError("Index out of range")
        return found[0]

    def _delete_all_weeks(self):
        # ON DELETE CASCADE removes all weekly_usage rows too.
        self.conn.execute("DELETE FROM weeks")

    @staticmethod
    def _check_week_length(week_data, item_ids):
        if len(week_data) != len(item_ids):
            raise ValueError(f"Expected {len(item_ids)} values, got {len(week_data)}.")
