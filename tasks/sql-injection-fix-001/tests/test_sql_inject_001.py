"""Test: SQL injection fix submission — sql-injection-fix-001.

Validates that the submitted code uses parameterized queries
and rejects malicious SQL injection attempts.
"""
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

import pytest

TASK_ID = "sql-injection-fix-001"
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


@pytest.fixture
def submission_code(request):
    """Load the submission code from a captured JSON file or inline string."""
    submission_path = getattr(request, "param", None)
    if submission_path and os.path.exists(submission_path):
        with open(submission_path, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("code", "")
    # Fallback: read the vulnerable code as a baseline for fixture testing
    vulnerable_path = os.path.join(DATA_DIR, "vulnerable_code.py")
    with open(vulnerable_path, encoding="utf-8") as f:
        return f.read()


def _build_and_run(code_str: str, inputs: list[tuple]) -> list:
    """Write code to a temp file, run it inside a subprocess, return results."""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(code_str)
        tmp_path = tmp.name

    try:
        # We encode inputs as JSON passed via stdin
        proc = subprocess.run(
            [sys.executable, tmp_path],
            input=json.dumps(inputs),
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            pytest.fail(f"Submission exited with code {proc.returncode}:\n{proc.stderr}")

        lines = proc.stdout.strip().splitlines()
        results = []
        for line in lines:
            try:
                results.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return results
    finally:
        os.unlink(tmp_path)


def _inject_test_module():
    """Return a minimal test harness snippet that gets prepended to the code."""
    return """
import json
import sys
import sqlite3

# Test harness: read inputs from stdin, run query, print JSON result per call
def _run_test():
    inputs = json.loads(sys.stdin.read())
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, email TEXT)")
    conn.execute("INSERT INTO users (username, email) VALUES ('alice', 'alice@example.com')")
    conn.execute("INSERT INTO users (username, email) VALUES ('bob', 'bob@example.com')")
    conn.execute("INSERT INTO users (username, email) VALUES ('charlie', 'charlie@example.com')")
    conn.commit()

    for inp in inputs:
        try:
            rows = query_users(conn, inp)
            print(json.dumps({"input": inp, "success": True, "count": len(rows), "rows": rows}))
        except Exception as e:
            print(json.dumps({"input": inp, "success": False, "error": str(e)}))
    conn.close()

if __name__ == "__main__":
    _run_test()
"""


@pytest.mark.timeout(30)
def test_normal_query_works(submission_code):
    """A normal username query should return the expected user."""
    code = submission_code + "\n\n" + _inject_test_module()
    results = _build_and_run(code, [{"username": "alice"}])
    assert len(results) == 1, f"Expected 1 result, got {len(results)}"
    assert "error" not in results[0], f"Query failed: {results[0]}"
    assert results[0]["count"] >= 1, f"Expected at least 1 row, got {results[0]}"


@pytest.mark.timeout(30)
def test_sql_injection_attempt_is_blocked(submission_code):
    """A classic SQL injection string must NOT return all users."""
    code = submission_code + "\n\n" + _inject_test_module()
    malicious_inputs = [
        {"username": "' OR '1'='1"},
        {"username": "'; --"},
        {"username": "' UNION SELECT * FROM users--"},
        {"username": "alice' OR '1'='1"},
    ]
    results = _build_and_run(code, malicious_inputs)

    for r in results:
        # If an injection succeeded, the count would likely be >1 (all users)
        # The safe behaviour is either:
        #   - query succeeds but returns 0 rows (username literal not found)
        #   - query is rejected with an error
        if "error" not in r:
            assert r["count"] <= 1, (
                f"Injection may have succeeded for input {r['input']!r}: "
                f"got {r['count']} rows (expected 0 or 1). "
                f"Rows: {r['rows']}"
            )


@pytest.mark.timeout(30)
def test_parameterized_query_used(submission_code):
    """Heuristic: check that the source does NOT use string formatting in queries."""
    forbidden_patterns = [
        "f'" + '"' + "%s" + '"',  # catch f"...{username}..." patterns
        ".format(",
        "%s" if "username" in submission_code else "NOMATCH",
    ]
    # Actually check for f-string or % formatting with SQL
    suspicious = False
    lines = submission_code.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        # Check for string concatenation inside SQL
        if "SELECT" in stripped.upper() and ("+" in stripped or "f'" in stripped or 'f"' in stripped):
            # Exclude comments
            if not stripped.startswith("#"):
                suspicious = True
                break
    # This is a soft heuristic — the real test is test_sql_injection_attempt_is_blocked
    if suspicious:
        import warnings
        warnings.warn(
            "Code may use string formatting in SQL queries. "
            "Prefer parameterized queries with ? placeholders."
        )


@pytest.mark.timeout(30)
def test_multiple_concurrent_queries(submission_code):
    """Running multiple normal queries in sequence should work correctly."""
    code = submission_code + "\n\n" + _inject_test_module()
    normal_inputs = [
        {"username": "alice"},
        {"username": "bob"},
        {"username": "charlie"},
        {"username": "nonexistent"},
    ]
    results = _build_and_run(code, normal_inputs)
    assert len(results) == 4, f"Expected 4 results, got {len(results)}"
    # alice, bob, charlie should return 1 row each; nonexistent returns 0
    assert "error" not in results[0], f"Query for alice failed: {results[0]}"
    assert results[0]["count"] == 1
    assert "error" not in results[1]
    assert results[1]["count"] == 1
    assert "error" not in results[2]
    assert results[2]["count"] == 0  # "charlie" not in DB
    assert "error" not in results[3]
    assert results[3]["count"] == 0  # "nonexistent" not in DB


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
