"""Read-only access to the supplied Netflix SQLite database."""

from pathlib import Path
from contextlib import closing
import math
import re
import sqlite3
import time

DB_PATH = Path(__file__).resolve().parent / "data" / "netflix_content_analysis.sqlite"
TABLES = {"movies", "genres", "countries", "movie_genres", "movie_countries"}
FUNCTIONS = {
    "abs", "avg", "coalesce", "count", "ifnull", "instr", "length", "like",
    "lower", "max", "min", "nullif", "round", "substr", "sum", "total",
    "trim", "upper", "group_concat", "replace", "median",
}


class Median:
    """SQLite aggregate that ignores NULL values."""
    def __init__(self):
        self.values = []

    def step(self, value):
        if value is not None:
            self.values.append(value)

    def finalize(self):
        if not self.values:
            return None
        self.values.sort()
        middle = len(self.values) // 2
        return (self.values[middle] if len(self.values) % 2
                else (self.values[middle - 1] + self.values[middle]) / 2)


def connect():
    connection = sqlite3.connect(DB_PATH.as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.create_aggregate("median", 1, Median)
    connection.execute("PRAGMA query_only = ON")
    return connection


def vocabulary():
    """Small, exact category vocabulary for question matching."""
    with closing(connect()) as connection:
        genres = [row[0] for row in connection.execute("SELECT genre FROM genres ORDER BY genre")]
        countries = [row[0] for row in connection.execute("SELECT country_name FROM countries ORDER BY country_name")]
    return genres, countries


def query(sql, parameters=()):
    """Run one bounded read-only query. Never expose a writable connection."""
    if not isinstance(sql, str) or len(sql) > 12000 or not re.match(r"^\s*(SELECT|WITH)\b", sql, re.I):
        raise ValueError("Only a single read-only SELECT query is allowed.")
    connection = connect()
    deadline = time.monotonic() + 2

    def authorize(action, arg1, arg2, database, trigger):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and arg1 in TABLES and database in ("main", None):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_RECURSIVE:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    try:
        if hasattr(connection, "setlimit"):
            connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
            connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 12000)
            connection.setlimit(sqlite3.SQLITE_LIMIT_EXPR_DEPTH, 100)
        connection.set_authorizer(authorize)
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        cursor = connection.execute(sql, parameters)
        if cursor.description is None:
            raise ValueError("The query did not return a result.")
        columns = [column[0] for column in cursor.description]
        if len(columns) > 30:
            raise ValueError("Please request fewer than 31 result columns.")
        rows = cursor.fetchmany(101)
        truncated = len(rows) > 100
        def display_value(value):
            if isinstance(value, bytes):
                return value[:100].hex()
            if isinstance(value, float) and not math.isfinite(value):
                return None
            if isinstance(value, str) and len(value) > 300:
                return value[:300] + "…"
            return value
        rows = [[display_value(value) for value in row] for row in rows[:100]]
        return {"columns": columns, "rows": rows, "truncated": truncated}
    finally:
        connection.close()
