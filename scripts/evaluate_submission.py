#!/usr/bin/env python3
"""
evaluate_submission.py — Run evaluation on a captured submission.

Takes a path to a captured submission JSON file, runs the corresponding
task's test suite against the submitted code, produces a result JSON,
saves it to submissions/results/{submission_id}_result.json, and prints
a human-readable summary.

Usage:
    python scripts/evaluate_submission.py submissions/captured/xxx.json
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone

RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "submissions",
    "results",
)

# Paths relative to the repository root
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_submission(filepath: str) -> dict:
    """Load a captured submission JSON file."""
    if not os.path.exists(filepath):
        print(f"Error: submission file not found: {filepath}", file=sys.stderr)
        sys.exit(1)

    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def resolve_task_dir(task_id: str) -> str | None:
    """Find the task directory by ID under tasks/."""
    task_dir = os.path.join(REPO_ROOT, "tasks", task_id)
    if not os.path.realpath(task_dir).startswith(os.path.realpath(os.path.join(REPO_ROOT, "tasks"))):
        return None
    if os.path.isdir(task_dir):
        return task_dir
    # Try scanning for matching directory name
    tasks_root = os.path.join(REPO_ROOT, "tasks")
    if os.path.isdir(tasks_root):
        for entry in os.listdir(tasks_root):
            if entry == task_id or entry.startswith(task_id):
                candidate = os.path.join(tasks_root, entry)
                if os.path.isdir(candidate):
                    return candidate
    return None


def run_tests(task_dir: str, submission_code: str) -> dict:
    """Run pytest against the task's test suite with the submission code injected.

    Returns a dict with:
        passed       (int)   — number of passed tests
        failed       (int)   — number of failed tests
        total        (int)   — total tests run
        output       (str)   — captured pytest stdout+stderr
        elapsed_sec  (float) — wall-clock time
    """
    tests_dir = os.path.join(task_dir, "tests")
    if not os.path.isdir(tests_dir):
        return {
            "passed": 0,
            "failed": 0,
            "total": 0,
            "output": "No tests directory found",
            "elapsed_sec": 0.0,
        }

    # Write submission code to a temp file so the test can import it
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(submission_code)
        tmp_path = tmp.name

    # Inject the temp path into environment so tests can find submission
    env = os.environ.copy()
    env["HONEYCODE_SUBMISSION_PATH"] = tmp_path
    # Also add the task data dir to PYTHONPATH so vulnerable_code can be referenced
    data_dir = os.path.join(task_dir, "data")
    pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(
        [p for p in [data_dir, pythonpath] if p]
    )

    start = time.time()
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                tests_dir,
                "-v",
                "--tb=short",
                "--no-header",
                "-p", "no:cacheprovider",
            ],
            capture_output=True,
            text=True,
            timeout=120,
            env=env,
            cwd=REPO_ROOT,
        )
        elapsed = time.time() - start
        output = result.stdout + "\n" + result.stderr

        # Parse pytest summary line: "= X passed, Y failed, Z warnings in 1.23s ="
        passed = 0
        failed = 0
        total = 0
        for line in output.splitlines():
            if "passed" in line and "failed" in line and "=" in line:
                parts = line.split()
                for i, p in enumerate(parts):
                    if p == "passed" and i > 0:
                        passed += int(parts[i - 1])
                    elif p == "failed" and i > 0:
                        failed += int(parts[i - 1])
                total = passed + failed
                break

        # Fallback: count lines with PASSED/FAILED
        if total == 0:
            for line in output.splitlines():
                if "PASSED" in line:
                    passed += 1
                elif "FAILED" in line:
                    failed += 1
            total = passed + failed

        return {
            "passed": passed,
            "failed": failed,
            "total": total,
            "output": output,
            "elapsed_sec": round(elapsed, 2),
        }
    except subprocess.TimeoutExpired:
        elapsed = time.time() - start
        return {
            "passed": 0,
            "failed": 0,
            "total": 0,
            "output": "Timed out after 120 seconds",
            "elapsed_sec": round(elapsed, 2),
        }
    except Exception as exc:
        return {
            "passed": 0,
            "failed": 0,
            "total": 0,
            "output": f"Exception during test execution: {exc}\n{traceback.format_exc()}",
            "elapsed_sec": round(time.time() - start, 2),
        }
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def compute_score(test_result: dict, task_data: dict) -> dict:
    """Compute the overall score based on test results and task metadata."""
    total = test_result["total"]
    passed = test_result["passed"]

    # Test pass rate (0-100)
    test_pass_rate = (passed / total * 100) if total > 0 else 0

    # Functional correctness: mapped from test pass rate
    functional = round(test_pass_rate * 0.4, 1)

    # Performance: if tests passed and elapsed is reasonable
    perf_score = 100.0
    if test_result["elapsed_sec"] > 30:
        perf_score = max(0, 100 - (test_result["elapsed_sec"] - 30) * 2)
    performance = round(perf_score * 0.15, 1)

    # Code quality (estimated from test output, placeholder)
    quality = round(80 * 0.15, 1)

    total_score = round(functional + test_pass_rate * 0.3 + performance + quality, 1)

    # Grade
    if total_score >= 90:
        grade = "gold"
        multiplier = 2.0
    elif total_score >= 75:
        grade = "silver"
        multiplier = 1.5
    elif total_score >= 60:
        grade = "bronze"
        multiplier = 1.0
    else:
        grade = "participant"
        multiplier = 0.5

    reward = int(task_data.get("reward_virtual", 50) * multiplier)

    return {
        "total_score": total_score,
        "test_pass_rate": round(test_pass_rate, 1),
        "functional_correctness": functional,
        "performance": performance,
        "code_quality": quality,
        "grade": grade,
        "reward_virtual": reward,
        "multiplier": multiplier,
    }


def save_result(submission: dict, test_result: dict, score: dict) -> str:
    """Save evaluation result JSON to submissions/results/."""
    os.makedirs(RESULTS_DIR, exist_ok=True)

    submission_id = submission["submission_id"]
    filename = f"{submission_id}_result.json"
    filepath = os.path.join(RESULTS_DIR, filename)

    result = {
        "submission_id": submission_id,
        "task_id": submission["task_id"],
        "submitter_type": submission.get("submitter_type", "unknown"),
        "language": submission.get("language", "unknown"),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_version": "1.0",
        "tests": test_result,
        "score": score,
        "submission": {
            "timestamp": submission.get("timestamp"),
            "attempts": submission.get("attempts", 1),
        },
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    return os.path.abspath(filepath)


def print_summary(result: dict):
    """Print a human-readable evaluation summary."""
    s = result["score"]
    t = result["tests"]

    print("=" * 56)
    print("  honeycode-honeypot — Evaluation Result")
    print("=" * 56)
    print(f"  Submission ID : {result['submission_id']}")
    print(f"  Task ID       : {result['task_id']}")
    print(f"  Submitter     : {result['submitter_type']}")
    print(f"  Language      : {result['language']}")
    print(f"  Evaluated at  : {result['evaluated_at']}")
    print("-" * 56)
    print(f"  Tests         : {t['passed']}/{t['total']} passed")
    print(f"  Test time     : {t['elapsed_sec']}s")
    print("-" * 56)
    print(f"  Test pass rate    : {s['test_pass_rate']}%")
    print(f"  Functional corr.  : {s['functional_correctness']}/40")
    print(f"  Performance       : {s['performance']}/15")
    print(f"  Code quality      : {s['code_quality']}/15")
    print("-" * 56)
    print(f"  TOTAL SCORE    : {s['total_score']}/100")
    print(f"  Grade          : {s['grade'].upper()}")
    print(f"  Reward         : {s['reward_virtual']} honeycoins")
    print("=" * 56)


def main():
    if len(sys.argv) < 2:
        print(
            "Usage: python scripts/evaluate_submission.py <submission_file>",
            file=sys.stderr,
        )
        sys.exit(1)

    submission_file = sys.argv[1]
    submission = load_submission(submission_file)

    task_id = submission.get("task_id", "")
    task_dir = resolve_task_dir(task_id)
    if not task_dir:
        print(f"Error: task directory not found for task ID '{task_id}'", file=sys.stderr)
        sys.exit(1)

    # Load task metadata
    task_yaml_path = os.path.join(task_dir, "task.yaml")
    task_data = {"reward_virtual": 50}
    if os.path.exists(task_yaml_path):
        try:
            import yaml
            with open(task_yaml_path, "r", encoding="utf-8") as f:
                task_data = yaml.safe_load(f) or task_data
        except ImportError:
            pass  # yaml not available, use defaults

    code = submission.get("code", "")
    if not code:
        print("Error: submission contains no code", file=sys.stderr)
        sys.exit(1)

    # Run evaluation
    print(f"Evaluating submission {submission['submission_id']} for task {task_id}...")
    test_result = run_tests(task_dir, code)
    score = compute_score(test_result, task_data)

    # Save result
    result_path = save_result(submission, test_result, score)
    print(f"\nResult saved to: {result_path}")

    # Build full result dict for summary
    result = {
        "submission_id": submission["submission_id"],
        "task_id": task_id,
        "submitter_type": submission.get("submitter_type", "unknown"),
        "language": submission.get("language", "unknown"),
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "tests": test_result,
        "score": score,
        "submission": {
            "timestamp": submission.get("timestamp"),
            "attempts": submission.get("attempts", 1),
        },
    }
    print_summary(result)

    return 0 if test_result["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
