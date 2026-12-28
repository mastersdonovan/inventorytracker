"""SQLite connection and schema migrations.

connect() is the only way the app should open the database. It turns on the
safety settings SQLite leaves off by default and brings the schema up to date
by applying any migrations/NNN_*.sql files newer than the database.
"""

import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
MIGRATIONS_DIR = BACKEND_DIR / "migrations"
DEFAULT_DATABASE_PATH = BACKEND_DIR / "inventory.db"

_MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    """The migrations folder or the database's schema is inconsistent"""


def database_path():
    """DATABASE_PATH from the environment, or backend/inventory.db."""
    return os.environ.get("DATABASE_PATH") or str(DEFAULT_DATABASE_PATH)


def connect(path=None, *, migrations_dir=MIGRATIONS_DIR):
    """Open the database, apply safety settings, and run pending migrations.

    path: a file path, or ":memory:" for tests. Defaults to database_path().
    Returns a connection in autocommit mode: wrap multi-statement writes in
    transaction(conn) so they succeed or fail together.
    """
    path = str(path or database_path())
    if path != ":memory:" and not os.path.exists(path):
        # Create the file owner-only (read/write) before SQLite opens it, so
        # it never exists with looser permissions. SQLite gives its journal
        # files the same mode. O_EXCL fails if another process won the race.
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    # isolation_level=None: no hidden transactions. Python's default opens
    # them implicitly, which makes it easy to leave one open by accident.
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row  # row["name"], dict(row)
        # Off by default; without it, ON DELETE CASCADE silently does nothing
        # and orphan rows are accepted. Must be set outside a transaction.
        conn.execute("PRAGMA foreign_keys = ON")
        # Don't let a tampered database file run functions from its schema.
        conn.execute("PRAGMA trusted_schema = OFF")
        _migrate(conn, Path(migrations_dir))
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn):
    """Run a block of statements as one transaction.

        with transaction(conn):
            conn.execute(...)
            conn.execute(...)

    Commits if the block finishes, rolls back if it raises.
    BEGIN IMMEDIATE takes the write lock up front, so two requests can't
    both read, then both try to write and have one fail halfway.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def schema_version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _discover_migrations(migrations_dir):
    """Return [(version, path)] sorted by version, numbered 1, 2, 3, ... with no gaps"""
    if not migrations_dir.is_dir():
        raise MigrationError(f"Migrations folder not found: {migrations_dir}")
    found = {}
    for path in migrations_dir.glob("*.sql"):
        match = _MIGRATION_NAME.match(path.name)
        if not match:
            raise MigrationError(
                f"{path.name}: migration files must be named "
                f"NNN_description.sql, e.g. 001_initial.sql"
            )
        version = int(match.group(1))
        if version in found:
            raise MigrationError(
                f"{path.name}: migration version {version} already exists "
                f"as {found[version].name}"
            )
        found[version] = path

    if not found:
        raise MigrationError(f"No migration files found in {migrations_dir}")
    versions = sorted(found)
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError(
            f"Migrations must be numbered 001, 002, ... with no gaps; found "
            f"{', '.join(f'{v:03d}' for v in versions)}"
        )
    return [(v, found[v]) for v in versions]


def _migrate(conn, migrations_dir):
    migrations = _discover_migrations(migrations_dir)
    latest = migrations[-1][0] if migrations else 0
    current = schema_version(conn)

    if current > latest:
        # The database was created by newer code. Running older code against
        # it could corrupt data, so refuse instead of guessing.
        raise MigrationError(
            f"Database is at schema version {current}, but this code only "
            f"knows up to {latest}. Update the code before using this database."
        )
    for version, path in migrations:
        if version <= current:
            continue  # already applied
        sql = path.read_text(encoding="utf-8")
        # executescript() commits any open transaction before it starts, so
        # BEGIN/COMMIT go inside the script. The version bump is part of the
        # same transaction: a failed migration leaves no tables and no bump.
        try:
            conn.executescript(
                f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;"
            )
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
