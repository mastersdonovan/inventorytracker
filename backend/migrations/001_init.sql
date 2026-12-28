-- 001_init.sql: initial schema.
-- Applied by db.py when PRAGMA user_version < 1. Never edit this file after
-- it has been applied anywhere; add 002_*.sql instead.
--
-- Limits mirror backend/validation.py, so the database rejects bad data even
-- if a bug skips validation. Keep the two in sync (test_db.py checks this).
--
-- SQLite-specific (STRICT, WITHOUT ROWID, AUTOINCREMENT): Postgres will get
-- its own version of this file at launch.

CREATE TABLE items (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT    NOT NULL
              CHECK (length(name) BETWEEN 1 AND 100 AND name = trim(name)),
    unit_cost REAL    NOT NULL
              CHECK (unit_cost BETWEEN 0 AND 1000000)
) STRICT;

CREATE TABLE weeks (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    margin REAL    NOT NULL
           CHECK (margin BETWEEN -1000000000 AND 1000000000)
) STRICT;

CREATE TABLE weekly_usage (
    week_id INTEGER NOT NULL REFERENCES weeks (id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items (id) ON DELETE CASCADE,
    units   REAL    NOT NULL
            CHECK (units BETWEEN 0 AND 1000000),
    PRIMARY KEY (week_id, item_id)
) STRICT, WITHOUT ROWID;

-- The primary key already covers lookups by week. This covers lookups and
-- cascading deletes by item, which would otherwise scan the whole table.
CREATE INDEX weekly_usage_item_id ON weekly_usage (item_id);