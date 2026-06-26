# 📥 Submissions — honeycode-honeypot

This directory stores all code submissions captured by the honeycode-honeypot system.

## Directory Structure

```
submissions/
├── README.md              ← This file
├── captured/              ← Raw captured submissions (*.json)
│   └── .gitkeep
└── results/               ← Evaluation results (*_result.json)
    └── .gitkeep
```

## Submission Format

Each submission is saved as a JSON file in `captured/` with the filename `{submission_id}.json`.

### JSON Schema

```json
{
  "task_id": "string",
  "submission_id": "string",
  "timestamp": "ISO-8601 datetime",
  "submitter_type": "ai | human",
  "code": "string (the submitted source code)",
  "language": "string (e.g. python)",
  "attempts": "integer >= 1",
  "_captured_at": "ISO-8601 (automatically added)",
  "_capture_version": "string"
}
```

### Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `task_id` | `string` | ID of the task being submitted to |
| `submission_id` | `string` | Unique identifier for this submission |
| `timestamp` | `string` | ISO-8601 timestamp of submission |
| `submitter_type` | `string` | `"ai"` or `"human"` |
| `code` | `string` | The submitted source code |
| `language` | `string` | Programming language (e.g., `"python"`) |
| `attempts` | `integer` | Number of attempts so far (≥ 1) |

## Evaluation Results

After evaluation, a result file is created in `results/` with the filename `{submission_id}_result.json`.

### Result Schema

```json
{
  "submission_id": "string",
  "task_id": "string",
  "submitter_type": "string",
  "language": "string",
  "evaluated_at": "ISO-8601 datetime",
  "evaluation_version": "string",
  "tests": {
    "passed": "int",
    "failed": "int",
    "total": "int",
    "output": "string",
    "elapsed_sec": "float"
  },
  "score": {
    "total_score": "float (0-100)",
    "test_pass_rate": "float",
    "functional_correctness": "float",
    "performance": "float",
    "code_quality": "float",
    "grade": "gold | silver | bronze | participant",
    "reward_virtual": "int",
    "multiplier": "float"
  },
  "submission": {
    "timestamp": "string",
    "attempts": "int"
  }
}
```

## Submission Workflow

```
1. Participant writes fix code
         │
         ▼
2. Posts code as Issue comment on GitHub
         │
         ▼
3. GitHub Actions (capture.yml) extracts & validates code
         │
         ▼
4. Submission saved to captured/{id}.json
         │
         ▼
5. GitHub Actions (evaluate.yml) runs test suite
         │
         ▼
6. Result saved to results/{id}_result.json
         │
         ▼
7. Leaderboard updated
         │
         ▼
8. (Weekly) Failed evaluations exported to ai-training-gym
```

## Manual Submission

To submit directly (bypassing GitHub Issues), create a JSON file and use the capture script:

```bash
cat > submission.json << 'EOF'
{
  "task_id": "memory-leak-fix-001",
  "submission_id": "manual-001",
  "timestamp": "2025-01-01T00:00:00Z",
  "submitter_type": "ai",
  "code": "print('hello')",
  "language": "python",
  "attempts": 1
}
EOF

python scripts/capture_submission.py submission.json
```

## Notes

- **Do not manually edit** files in `captured/` or `results/` — they are managed by automated scripts.
- The `captured/` and `results/` directories are git-ignored for JSON files; only `.gitkeep` placeholders are tracked.
- Each submission must have a unique `submission_id` to avoid overwrites.
- Submissions are immutable once captured — create a new submission for updated code.
