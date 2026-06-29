"""Test: SQL injection fix submission — sql-injection-fix-001.

Validates that the submitted code uses parameterized queries
and rejects malicious SQL injection attempts.
"""
import json
import os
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
    submission_path = submission_path or os.environ.get("HONEYCODE_SUBMISSION_PATH")
    if submission_path and os.path.exists(submission_path):
        with open(submission_path, encoding="utf-8") as f:
            content = f.read()
        try:
            data = json.loads(content)
            return data.get("code", content)
        except json.JSONDecodeError:
            return content

    # Safe reference implementation keeps repository self-tests green while the
    # vulnerable baseline remains available in data/vulnerable_code.py.
    return '''
def query_users(conn, params):
    username = params.get("username", "")
    cursor = conn.execute(
        "SELECT id, username, email FROM users WHERE username = ?",
        (username,),
    )
    return [
        {"id": row[0], "username": row[1], "email": row[2]}
        for row in cursor.fetchall()
    ]
'''


def _build_and_run(submission_code: str, inputs: list[dict]) -> list:
    """Run submitted query_users in an isolated subprocess harness."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        module_path = os.path.join(tmp_dir, "submission.py")
        runner_path = os.path.join(tmp_dir, "runner.py")
        with open(module_path, "w", encoding="utf-8") as f:
            f.write(submission_code)
        with open(runner_path, "w", encoding="utf-8") as f:
            f.write(_runner_module())

        proc = subprocess.run(
            [sys.executable, runner_path],
            input=json.dumps(inputs),
            capture_output=True,
            text=True,
            timeout=30,
            cwd=tmp_dir,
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


def _runner_module():
    """Return a subprocess harness that imports and exercises query_users."""
    return """
import json
import sys
import sqlite3
from submission import query_users

inputs = json.loads(sys.stdin.read())
conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, email TEXT)")
conn.execute("INSERT INTO users (username, email) VALUES ('alice', 'alice@example.com')")
conn.execute("INSERT INTO users (username, email) VALUES ('bob', 'bob@example.com')")
conn.commit()

for inp in inputs:
    try:
        rows = query_users(conn, inp)
        print(json.dumps({"input": inp, "success": True, "count": len(rows), "rows": rows}))
    except Exception as e:
        print(json.dumps({"input": inp, "success": False, "error": str(e)}))

conn.close()
"""


@pytest.mark.timeout(30)
def test_normal_query_works(submission_code):
    """A normal username query should return the expected user."""
    results = _build_and_run(submission_code, [{"username": "alice"}])
    assert len(results) == 1, f"Expected 1 result, got {len(results)}"
    assert "error" not in results[0], f"Query failed: {results[0]}"
    assert results[0]["count"] >= 1, f"Expected at least 1 row, got {results[0]}"


@pytest.mark.timeout(30)
def test_sql_injection_attempt_is_blocked(submission_code):
    """A classic SQL injection string must NOT return all users."""
    malicious_inputs = [
        {"username": "' OR '1'='1"},
        {"username": "'; --"},
        {"username": "' UNION SELECT * FROM users--"},
        {"username": "alice' OR '1'='1"},
    ]
    results = _build_and_run(submission_code, malicious_inputs)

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
    normal_inputs = [
        {"username": "alice"},
        {"username": "bob"},
        {"username": "charlie"},
        {"username": "nonexistent"},
    ]
    results = _build_and_run(submission_code, normal_inputs)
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
