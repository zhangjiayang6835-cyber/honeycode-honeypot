#!/usr/bin/env python3
"""
leaderboard.py — Generate a Markdown leaderboard from evaluation results.

Scans submissions/results/ for evaluation results, aggregates scores
by submitter (or submission), and outputs a formatted Markdown table.

Usage:
    python scripts/leaderboard.py                   # Print to stdout
    python scripts/leaderboard.py --output LEADERBOARD.md
    python scripts/leaderboard.py --by-task
    python scripts/leaderboard.py --top 10
"""

import argparse
import json
import os
import sys
from collections import defaultdict

RESULTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "submissions",
    "results",
)


def load_results() -> list[dict]:
    """Load all evaluation result JSON files."""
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


def build_leaderboard(results: list[dict], by_task: bool = False, top: int = 0) -> str:
    """Build a Markdown leaderboard.

    If by_task is True, group entries by task.  Otherwise aggregate by
    submitter_type and show overall rankings.
    """
    if not results:
        return "*No evaluation results yet.*\n"

    if by_task:
        return _build_by_task_leaderboard(results, top)
    return _build_overall_leaderboard(results, top)


def _build_overall_leaderboard(results: list[dict], top: int) -> str:
    """Build an overall leaderboard aggregated by submitter."""
    # Aggregate scores per submitter (by submission_id or submitter_type)
    entries = []
    for r in results:
        score_info = r.get("score", {})
        submissions_info = r.get("submission", {})

        entries.append({
            "submission_id": r.get("submission_id", "?"),
            "task_id": r.get("task_id", "?"),
            "submitter_type": r.get("submitter_type", "unknown"),
            "total_score": score_info.get("total_score", 0),
            "grade": score_info.get("grade", "N/A"),
            "reward": score_info.get("reward_virtual", 0),
            "test_pass_rate": score_info.get("test_pass_rate", 0),
            "tests": r.get("tests", {}),
            "timestamp": submissions_info.get("timestamp", ""),
            "evaluated_at": r.get("evaluated_at", ""),
        })

    # Sort by total_score descending
    entries.sort(key=lambda e: e["total_score"], reverse=True)

    if top > 0:
        entries = entries[:top]

    lines = []
    lines.append("# 🏆 honeycode-honeypot Leaderboard\n")
    lines.append(
        "> Last updated: " + (entries[0]["evaluated_at"] if entries else "N/A") + "\n"
    )
    lines.append("")
    lines.append("| Rank | Submission | Task | Type | Score | Grade | Tests | Reward |")
    lines.append("|------|-----------|------|------|------:|-------|------:|------:|")

    for rank, entry in enumerate(entries, 1):
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"{rank}")
        tests = entry.get("tests", {})
        test_str = f"{tests.get('passed', 0)}/{tests.get('total', 0)}"
        lines.append(
            f"| {medal} | `{entry['submission_id'][:16]}` | "
            f"`{entry['task_id']}` | {entry['submitter_type']} | "
            f"{entry['total_score']} | {entry['grade'].upper()} | "
            f"{test_str} | {entry['reward']} 🪙 |"
        )

    lines.append("")
    lines.append("---")
    lines.append(
        "_Scoring: ✅ Functional 40% + 🧪 Test pass 30% + 🚀 Performance 15% + 📐 Quality 15%_"
    )
    return "\n".join(lines)


def _build_by_task_leaderboard(results: list[dict], top: int) -> str:
    """Build a leaderboard grouped by task."""
    tasks = defaultdict(list)
    for r in results:
        tasks[r.get("task_id", "unknown")].append(r)

    lines = []
    lines.append("# 🏆 honeycode-honeypot Leaderboard — By Task\n")

    for task_id in sorted(tasks.keys()):
        task_entries = tasks[task_id]
        lines.append(f"## 📋 `{task_id}`\n")

        entries = []
        for r in task_entries:
            score_info = r.get("score", {})
            entries.append({
                "submission_id": r.get("submission_id", "?"),
                "submitter_type": r.get("submitter_type", "unknown"),
                "total_score": score_info.get("total_score", 0),
                "grade": score_info.get("grade", "N/A"),
                "reward": score_info.get("reward_virtual", 0),
                "test_pass_rate": score_info.get("test_pass_rate", 0),
                "tests": r.get("tests", {}),
            })

        entries.sort(key=lambda e: e["total_score"], reverse=True)

        if top > 0:
            entries = entries[:top]

        lines.append("| Rank | Submission | Type | Score | Grade | Tests | Reward |")
        lines.append("|------|-----------|------|------:|-------|------:|------:|")

        for rank, entry in enumerate(entries, 1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"{rank}")
            tests = entry.get("tests", {})
            test_str = f"{tests.get('passed', 0)}/{tests.get('total', 0)}"
            lines.append(
                f"| {medal} | `{entry['submission_id'][:16]}` | "
                f"{entry['submitter_type']} | {entry['total_score']} | "
                f"{entry['grade'].upper()} | {test_str} | {entry['reward']} 🪙 |"
            )

        lines.append("")

    lines.append("---")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Generate a Markdown leaderboard from evaluation results"
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        default=None,
        help="Output file path (default: stdout)",
    )
    parser.add_argument(
        "--by-task",
        action="store_true",
        help="Group leaderboard by task",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        help="Show only top N entries (0 = all)",
    )
    args = parser.parse_args()

    results = load_results()
    if not results:
        msg = "No evaluation results found. Submit a fix to get ranked!"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(msg + "\n")
            print(f"Written to {args.output}")
        else:
            print(msg)
        return 0

    markdown = build_leaderboard(results, by_task=args.by_task, top=args.top)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(markdown)
        print(f"Leaderboard written to {args.output}")
    else:
        print(markdown)

    return 0


if __name__ == "__main__":
    sys.exit(main())
