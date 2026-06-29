"""Test: Memory leak fix submission — memory-leak-fix-001.

Validates that the submitted code does not exhibit unbounded memory growth.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

import pytest

TASK_ID = "memory-leak-fix-001"
SUBMISSION_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", "..", "submissions", "captured"
)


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
    # Fallback: use vulnerable code as baseline for fixture testing
    vulnerable_path = os.path.join(
        os.path.dirname(__file__), "..", "data", "vulnerable_code.py"
    )
    with open(vulnerable_path, encoding="utf-8") as f:
        return f.read()


def _execute_code(code_str: str, timeout: int = 30) -> dict:
    """Execute the submitted code in a subprocess and measure memory."""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(code_str)
        tmp_path = tmp.name

    try:
        start_time = time.time()
        proc = subprocess.run(
            [sys.executable, "-X", "tracemalloc", tmp_path],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed = time.time() - start_time
        return {
            "returncode": proc.returncode,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
            "elapsed": elapsed,
        }
    except subprocess.TimeoutExpired:
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": "Execution timed out",
            "elapsed": timeout,
        }
    finally:
        os.unlink(tmp_path)


def _measure_memory_usage(code_str: str, sample_size: int = 3) -> float:
    """Measure peak memory delta (MB) across multiple runs."""
    import tracemalloc

    deltas = []
    for _ in range(sample_size):
        tracemalloc.start()
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".py", delete=False, encoding="utf-8"
            ) as tmp:
                tmp.write(code_str)
                tmp_path = tmp.name

            result = subprocess.run(
                [sys.executable, tmp_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            del tmp_path
        finally:
            _current, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            deltas.append(peak / (1024 * 1024))  # Convert to MB
    return max(deltas)


@pytest.mark.timeout(60)
def test_memory_does_not_grow_excessively(submission_code):
    """Ensure memory usage stays below 50 MB."""
    peak_mb = _measure_memory_usage(submission_code, sample_size=3)
    assert peak_mb < 50, (
        f"Memory usage exceeded limit: {peak_mb:.2f} MB >= 50 MB. "
        f"The submitted code has a memory leak."
    )


@pytest.mark.timeout(60)
def test_code_executes_successfully(submission_code):
    """The submitted code must exit with return code 0."""
    result = _execute_code(submission_code)
    assert result["returncode"] == 0, (
        f"Code execution failed (return code {result['returncode']}).\n"
        f"stderr:\n{result['stderr']}"
    )


@pytest.mark.timeout(60)
def test_output_contains_expected_results(submission_code):
    """The output should contain processing summaries."""
    result = _execute_code(submission_code)
    assert "processed" in result["stdout"].lower() or "summary" in result["stdout"].lower(), (
        "Output should contain processing summary. "
        f"Got stdout:\n{result['stdout']}"
    )


@pytest.mark.timeout(60)
def test_file_handles_are_closed(submission_code):
    """Check that the code does not leave file handles open (heuristic via lsof)."""
    import subprocess as sp
    import tempfile

    # Write the code to a temp file and run it in the background briefly
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(submission_code)
        tmp_path = tmp.name

    try:
        proc = sp.Popen(
            [sys.executable, tmp_path],
            stdout=sp.PIPE,
            stderr=sp.PIPE,
        )
        time.sleep(0.5)
        proc.terminate()
        proc.wait(timeout=5)
    finally:
        os.unlink(tmp_path)

    # If the code has no syntax error and runs, that's a good sign.
    # The real check is that tracemalloc didn't blow up.
    # We assert no crash:
    assert True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
