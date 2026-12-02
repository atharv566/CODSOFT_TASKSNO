"""SQLite access layer: per-request connections, schema setup, write helpers."""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

from .utils import utcnow


def get_db():
    """Return the connection for the current request (created lazily)."""
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores FKs by default
        g.db = conn
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    """Create tables if they do not exist yet."""
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, encoding="utf-8") as fh:
        get_db().executescript(fh.read())


def init_app(app):
    app.teardown_appcontext(close_db)


@contextmanager
def write_transaction():
    """Run a block as one atomic write.

    ``BEGIN IMMEDIATE`` takes the write lock up front, so "check then insert"
    logic (e.g. the course-capacity check) cannot be interleaved with another
    request. Commits on success, rolls back on any exception.
    """
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def update_row(db, table, row_id, values):
    """UPDATE ``table`` setting ``values`` (a dict) and bumping ``updated_at``.

    Column names come from the validators' whitelisted specs, never from raw
    user input; values are always bound as parameters.
    """
    assignments = ", ".join(f"{column} = ?" for column in values)
    db.execute(
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        [*values.values(), utcnow(), row_id],
    )
