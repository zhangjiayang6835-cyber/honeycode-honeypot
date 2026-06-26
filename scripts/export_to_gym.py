#!/usr/bin/env python3
"""
export_to_gym.py — Export failed evaluations as training data for ai-training-gym.

Scans submissions/results/ for evaluation results with failing tests,
converts them to the ai-training-gym JSONL format (source: honeycode tag),
and writes the output to stdout or a specified file.

The gym-format JSONL schema per line:
    {
      "instruction": "<Clear instruction of what the model should do>",
      "input": "<The vulnerable/problematic code or context>",
      "output": "<The correct/fixed code or the expected outcome>",
      "source": "honeycode",
      "tags": ["honeycode", "security", "<task-type>"],
      "metadata": { "task_id": "...", "difficulty": "...", ... }
    }

Usage:
    # Print to stdout
    python scripts/export_to_gym.py

    # Save to file
    python scripts/export_to_gym.py --output train_data.jsonl

    # Filter by task
    python scripts/export_to_gym.py --task memory-leak-fix-001

    # Only export failures (score < 75)
    python scripts/export_to_gym.py --only-failures
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "submissions",
    "results",
)

TASKS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "tasks",
)


def load_task_metadata(task_id: str) -> dict:
    """Load task.yaml metadata for a given task ID."""
    # Try direct path
    task_yaml = os.path.join(TASKS_DIR, task_id, "task.yaml")
    if os.path.exists(task_yaml):
        try:
            import yaml
            with open(task_yaml, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except ImportError:
            pass
    # Fallback: scan directory
    if os.path.isdir(TASKS_DIR):
        for entry in os.listdir(TASKS_DIR):
            cand_yaml = os.path.join(TASKS_DIR, entry, "task.yaml")
            if os.path.exists(cand_yaml):
                try:
                    import yaml
                    with open(cand_yaml, "r", encoding="utf-8") as f:
                        meta = yaml.safe_load(f) or {}
                    if meta.get("id") == task_id:
                        return meta
                except ImportError:
                    pass
    return {}


def load_vulnerable_code(task_id: str) -> str:
    """Try to load the vulnerable_code.py for a task."""
    candidates = [
        os.path.join(TASKS_DIR, task_id, "data", "vulnerable_code.py"),
    ]
    # Also scan subdirectories
    task_dir = os.path.join(TASKS_DIR, task_id)
    if os.path.isdir(task_dir):
        for root, _dirs, files in os.walk(task_dir):
            for f in files:
                if f == "vulnerable_code.py":
                    candidates.append(os.path.join(root, f))

    for path in candidates:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
    return ""


def load_result_files() -> list[dict]:
    """Load all evaluation result JSON files from the results directory."""
    if not os.path.isdir(RESULTS_DIR):
        return []

    results = []
    for filename in sorted(os.listdir(RESULTS_DIR)):
        if filename.endswith("_result.json"):
            filepath = os.path.join(RESULTS_DIR, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                results.append(data)
            except (json.JSONDecodeError, OSError):
                continue
    return results


def should_export(result: dict, task_filter: str | None, only_failures: bool) -> bool:
    """Determine if a result should be exported."""
    if task_filter and result.get("task_id") != task_filter:
        return False

    if only_failures:
        score = result.get("score", {}).get("total_score", 100)
        if score >= 75:
            return False
        # Also include if there were test failures
        tests = result.get("tests", {})
        if tests.get("failed", 0) == 0 and score >= 75:
            return False

    return True


def convert_to_gym_format(result: dict, task_meta: dict, vulnerable_code: str) -> dict:
    """Convert a single evaluation result to the gym training JSONL format."""
    task_id = result.get("task_id", "unknown")
    score = result.get("score", {})
    tests = result.get("tests", {})

    # Determine instruction based on task meta
    title = task_meta.get("title", task_id)
    description = task_meta.get("description", f"Fix the security issue in {task_id}")

    instruction = f"{title}\n\n{description}"
    difficulty = task_meta.get("difficulty", "medium")
    task_type = task_meta.get("type", "code_fix")
    tags = ["honeycode", "security", task_type, difficulty]

    # The submitted code (attempted fix) is stored in the result
    # For training, we pair the vulnerable code with the submission
    # to learn what a fix looks like
    submission_code = result.get("submission", {}).get("code", "")
    # If submission code isn't in the result, it's in the captured file
    if not submission_code:
        submission_id = result.get("submission_id", "")
        captured_path = os.path.join(
            os.path.dirname(RESULTS_DIR),
            "captured",
            f"{submission_id}.json",
        )
        if os.path.exists(captured_path):
            try:
                with open(captured_path, "r", encoding="utf-8") as f:
                    captured = json.load(f)
                submission_code = captured.get("code", "")
            except (json.JSONDecodeError, OSError):
                pass

    return {
        "instruction": instruction,
        "input": vulnerable_code or "See attached vulnerable code",
        "output": submission_code or "No submission code available",
        "source": "honeycode",
        "tags": tags,
        "metadata": {
            "task_id": task_id,
            "difficulty": difficulty,
            "task_type": task_type,
            "submitter_type": result.get("submitter_type", "unknown"),
            "total_score": score.get("total_score", 0),
            "grade": score.get("grade", "unknown"),
            "test_pass_rate": score.get("test_pass_rate", 0),
            "test_passed": tests.get("passed", 0),
            "test_failed": tests.get("failed", 0),
            "test_total": tests.get("total", 0),
            "evaluated_at": result.get("evaluated_at", ""),
            "exported_at": datetime.now(timezone.utc).isoformat(),
        },
    }


def main():
    parser = argparse.ArgumentParser(
        description="Export failed evaluations as training data for ai-training-gym"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="Output file path (default: stdout)",
    )
    parser.add_argument(
        "--task", "-t",
        type=str,
        default=None,
        help="Filter by task ID (e.g. memory-leak-fix-001)",
    )
    parser.add_argument(
        "--only-failures",
        action="store_true",
        default=True,
        help="Only export evaluations with score < 75 or test failures (default: True)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Export all evaluations, not just failures",
    )
    args = parser.parse_args()

    only_failures = not args.all  # default: only failures

    results = load_result_files()
    if not results:
        print("No evaluation results found.", file=sys.stderr)
        return 0

    exported = []
    for result in results:
        task_id = result.get("task_id", "") if result else ""
        if not task_id:
            continue

        if not should_export(result, args.task, only_failures):
            continue

        task_meta = load_task_metadata(task_id)
        vulnerable_code = load_vulnerable_code(task_id)
        gym_entry = convert_to_gym_format(result, task_meta, vulnerable_code)
        exported.append(gym_entry)

    if not exported:
        print("No entries matched the export criteria.", file=sys.stderr)
        return 0

    # Write output
    output_lines = [json.dumps(entry, ensure_ascii=False) for entry in exported]

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            for line in output_lines:
                f.write(line + "\n")
        print(f"Exported {len(exported)} entries to {args.output}")
    else:
        for line in output_lines:
            print(line)

    return 0


if __name__ == "__main__":
    sys.exit(main())
