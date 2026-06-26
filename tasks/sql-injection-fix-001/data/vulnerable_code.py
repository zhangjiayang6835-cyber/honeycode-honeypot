"""
vulnerable_code.py — Example code with intentional SQL injection vulnerability.

This file is used as the baseline for the sql-injection-fix-001 task.
It contains deliberate security issues:

  1. User input is directly concatenated into SQL query strings.
  2. No input sanitization or parameterized queries are used.

DO NOT use this code in production.
"""

import json
import sqlite3
import sys


def query_users(conn: sqlite3.Connection, params: dict) -> list:
    """Query the users table by username.

    WARNING: This function is vulnerable to SQL injection because user input
    is concatenated directly into the SQL query string.  An attacker can
    provide crafted input that modifies the query logic.

    Expected safe behaviour (after fix):
        Use parameterized queries with `?` placeholders.

    Args:
        conn:   Active SQLite connection.
        params: Dictionary containing at least a 'username' key.

    Returns:
        List of matching user rows as dicts.
    """
    username = params.get("username", "")

    # BUG: user input is interpolated directly into the SQL string
    query = f"SELECT id, username, email FROM users WHERE username = '{username}'"

    cursor = conn.execute(query)
    rows = cursor.fetchall()
    # Convert rows to list of dicts for easier serialisation
    return [
        {"id": row[0], "username": row[1], "email": row[2]}
        for row in rows
    ]


def main():
    """Simple demo that reads a username from stdin and queries the DB."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, email TEXT)"
    )
    conn.execute(
        "INSERT INTO users (username, email) VALUES ('alice', 'alice@example.com')"
    )
    conn.execute(
        "INSERT INTO users (username, email) VALUES ('bob', 'bob@example.com')"
    )
    conn.commit()

    try:
        inputs = json.loads(sys.stdin.read())
    except json.JSONDecodeError:
        inputs = [{"username": "alice"}]

    for inp in inputs:
        try:
            rows = query_users(conn, inp)
            print(json.dumps({"input": inp, "count": len(rows), "rows": rows}))
        except Exception as e:
            print(json.dumps({"input": inp, "error": str(e)}))

    conn.close()
    return 0


if __name__ == "__main__":
    exit(main())
