import re
#!/usr/bin/env python3
"""
capture_submission.py — Capture and validate a submission for honeycode-honeypot.

Reads a submission JSON from stdin (or a file path given as argument),
validates the required fields, saves it to submissions/captured/{submission_id}.json,
and returns (prints) the saved file path.

Required JSON fields:
    task_id        (str)  — ID of the task being submitted to
    submission_id  (str)  — Unique identifier for this submission
    timestamp      (str)  — ISO-8601 timestamp
    submitter_type (str)  — "ai" or "human"
    code           (str)  — The submitted source code
    language       (str)  — Programming language (e.g. "python")
    attempts       (int)  — Number of attempts so far

Usage:
    # From file
    python scripts/capture_submission.py path/to/submission.json

    # From stdin
    cat submission.json | python scripts/capture_submission.py

    # With extra metadata
    echo '{"task_id":"memory-leak-fix-001",...}' | python scripts/capture_submission.py
"""

import json
import os
import sys
from datetime import datetime, timezone

REQUIRED_FIELDS = [
    "task_id",
    "submission_id",
    "timestamp",
    "submitter_type",
    "code",
    "language",
    "attempts",
]

VALID_SUBMITTER_TYPES = ("ai", "human")

CAPTURE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "submissions",
    "captured",
)


def validate(data: dict) -> list[str]:
    """Validate submission data.  Returns a list of error messages (empty = OK)."""
    errors = []

    for field in REQUIRED_FIELDS:
        if field not in data:
            errors.append(f"Missing required field: '{field}'")

    if errors:
        return errors

    # Type checks
    if not isinstance(data["task_id"], str) or not data["task_id"].strip():
        errors.append("'task_id' must be a non-empty string")

    if not isinstance(data["submission_id"], str) or not data["submission_id"].strip():
        errors.append("'submission_id' must be a non-empty string")

    if not isinstance(data["code"], str) or not data["code"].strip():
        errors.append("'code' must be a non-empty string")

    if data.get("submitter_type") not in VALID_SUBMITTER_TYPES:
        errors.append(
            f"'submitter_type' must be one of {VALID_SUBMITTER_TYPES}, "
            f"got {data.get('submitter_type')!r}"
        )

    if not isinstance(data.get("language"), str) or not data["language"].strip():
        errors.append("'language' must be a non-empty string")

    if not isinstance(data.get("attempts"), int) or data["attempts"] < 1:
        errors.append("'attempts' must be an integer >= 1")

    # Validate timestamp format (ISO-8601)
    try:
        datetime.fromisoformat(data["timestamp"])
    except (ValueError, TypeError):
        errors.append(
            f"'timestamp' must be a valid ISO-8601 string, "
            f"got {data.get('timestamp')!r}"
        )

    return errors


def save_submission(data: dict) -> str:
    """Save the submission to the captured directory.

    Returns the absolute path of the saved file.
    """
    os.makedirs(CAPTURE_DIR, exist_ok=True)

    submission_id = data["submission_id"]
    _safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", submission_id)
    filename = f"{_safe_id}.json"
    filepath = os.path.join(CAPTURE_DIR, filename)

    # Add capture metadata
    record = {
        **data,
        "_captured_at": datetime.now(timezone.utc).isoformat(),
        "_capture_version": "1.0",
    }

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)

    return os.path.abspath(filepath)


def main():
    # Read submission JSON
    if len(sys.argv) > 1:
        # From file argument
        filepath = sys.argv[1]
        if not os.path.exists(filepath):
            print(f"Error: file not found: {filepath}", file=sys.stderr)
            sys.exit(1)
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        # From stdin
        raw = sys.stdin.read()
        if not raw.strip():
            print("Error: no input provided (stdin is empty)", file=sys.stderr)
            sys.exit(1)
        data = json.loads(raw)

    # Validate
    errors = validate(data)
    if errors:
        print("Validation errors:", file=sys.stderr)
        for err in errors:
            print(f"  ❌ {err}", file=sys.stderr)
        sys.exit(1)

    # Save
    saved_path = save_submission(data)
    print(saved_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
