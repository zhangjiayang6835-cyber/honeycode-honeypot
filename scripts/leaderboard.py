#!/usr/bin/env python3
"""
leaderboard.py — Full-featured leaderboard for honeycode-honeypot.

Scans submissions/results/ for evaluation results (two JSON formats),
aggregates by submitter, and outputs a rich Markdown leaderboard + JSON.

Features:
  - Compatible with both eval-engine and test-runner result formats
  - Dual-layer: submitter overview + per-task breakdown
  - Medals, streaks, task coverage stats
  - JSON export for GitHub Pages / dashboards
  - Auto-regeneration in CI

Usage:
    python scripts/leaderboard.py                      # stdout (Markdown)
    python scripts/leaderboard.py --output LEADERBOARD.md
    python scripts/leaderboard.py --json               # stdout JSON
    python scripts/leaderboard.py --output LEADERBOARD.md --json-output leaderboard.json
    python scripts/leaderboard.py --top 5              # top 5 submitters
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional


# ── Paths ──────────────────────────────────────────────────────────────────────

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
RESULTS_DIR = os.path.join(REPO_ROOT, "submissions", "results")

# ── Format detection helpers ──────────────────────────────────────────────────


def _has_format1(data: dict) -> bool:
    """eval-engine format: results.metrics[] / results.functional_pass"""
    return "results" in data and isinstance(data["results"], dict) and "metrics" in data["results"]


def _has_format2(data: dict) -> bool:
    """test-runner format: score.total_score / tests.passed / submitter_type"""
    return "score" in data and "total_score" in data["score"]


def _get_submitter(data: dict) -> str:
    """Best-effort submitter identifier."""
    for key in ("submitter_type", "submitter", "author"):
        val = data.get(key)
        if val and isinstance(val, str) and val not in ("unknown", "?"):
            return val
    sid = data.get("submission_id", "")
    if sid:
        return sid.split("_")[0] if "_" in sid else sid
    return "anonymous"


def _get_task_id(data: dict) -> str:
    return data.get("task_id", "unknown")


def _get_timestamp(data: dict) -> str:
    """Return ISO timestamp from whichever format."""
    for key in ("evaluated_at", "timestamp"):
        val = data.get(key)
        if val:
            return val
    sub = data.get("submission", {})
    if isinstance(sub, dict):
        val = sub.get("timestamp")
        if val:
            return val
    return ""


def _get_score(data: dict) -> float:
    """Unified: return total_score 0-100."""
    if _has_format2(data):
        return float(data.get("score", {}).get("total_score", 0))
    if _has_format1(data):
        metrics = data.get("results", {}).get("metrics", [])
        if metrics:
            scores = [m.get("score", 0) for m in metrics if isinstance(m.get("score"), (int, float))]
            return (sum(scores) / len(scores) * 100) if scores else 0
    return 0


def _get_grade(data: dict) -> str:
    if _has_format2(data):
        return data.get("score", {}).get("grade", "N/A")
    score = _get_score(data)
    if score >= 90: return "gold"
    if score >= 75: return "silver"
    if score >= 60: return "bronze"
    return "participant"


def _get_test_stats(data: dict) -> tuple:
    """Return (passed, total) as ints."""
    if _has_format2(data):
        t = data.get("tests", {})
        return int(t.get("passed", 0)), int(t.get("total", 0))
    if _has_format1(data):
        metrics = data.get("results", {}).get("metrics", [])
        passed = sum(1 for m in metrics if m.get("passed"))
        return passed, len(metrics)
    return 0, 0


def _get_reward(data: dict) -> int:
    if _has_format2(data):
        return int(data.get("score", {}).get("reward_virtual", 0))
    return 0


# ── Load & normalize ─────────────────────────────────────────────────────────


def load_results(results_dir: str = RESULTS_DIR) -> list[dict]:
    """Load all _result.json files and normalize to a common schema."""
    if not os.path.isdir(results_dir):
        return []

    results = []
    for filename in sorted(os.listdir(results_dir)):
        if not filename.endswith("_result.json"):
            continue
        filepath = os.path.join(results_dir, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except (json.JSONDecodeError, OSError):
            continue

        entry = {
            "submission_id": raw.get("submission_id", filename.replace("_result.json", "")),
            "task_id": _get_task_id(raw),
            "submitter": _get_submitter(raw),
            "timestamp": _get_timestamp(raw),
            "score": _get_score(raw),
            "grade": _get_grade(raw),
            "reward": _get_reward(raw),
            "tests_passed": _get_test_stats(raw)[0],
            "tests_total": _get_test_stats(raw)[1],
        }
        results.append(entry)
    return results


# ── Aggregation ──────────────────────────────────────────────────────────────


def aggregate_by_submitter(results: list[dict]) -> list[dict]:
    """Group by submitter, return ranked list with stats."""
    groups = defaultdict(list)
    for r in results:
        groups[r["submitter"]].append(r)

    leaderboard = []
    for submitter, entries in groups.items():
        best = max(entries, key=lambda e: e["score"])
        total_tasks = len(set(e["task_id"] for e in entries))
        total_submissions = len(entries)
        avg_score = sum(e["score"] for e in entries) / total_submissions
        total_reward = sum(e["reward"] for e in entries)

        # Streak: count consecutive days with submissions
        dates = sorted(set(e["timestamp"][:10] for e in entries if e["timestamp"]))
        streak = 0
        if dates:
            try:
                today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                # Walk backwards from today/today-1
                from datetime import timedelta
                check = datetime.strptime(dates[-1], "%Y-%m-%d")
                today_dt = datetime.strptime(today, "%Y-%m-%d")
                if (today_dt - check).days <= 2:  # allow 1-day gap
                    streak = 1
                    for i in range(len(dates) - 2, -1, -1):
                        d = datetime.strptime(dates[i], "%Y-%m-%d")
                        if (check - d).days <= 2:  # allow weekend gap
                            streak += 1
                            check = d
                        else:
                            break
            except ValueError:
                streak = 1

        grade_counts = defaultdict(int)
        for e in entries:
            grade_counts[e["grade"]] += 1

        leaderboard.append({
            "submitter": submitter,
            "best_score": best["score"],
            "avg_score": round(avg_score, 1),
            "grade": best["grade"],
            "total_submissions": total_submissions,
            "tasks_covered": total_tasks,
            "total_reward": total_reward,
            "streak": streak,
            "grade_counts": dict(grade_counts),
            "best_entry": best,
        })

    leaderboard.sort(key=lambda x: (-x["best_score"], -x["total_submissions"]))
    return leaderboard


def aggregate_by_task(results: list[dict]) -> dict:
    """Group by task_id, return dict of sorted entries per task."""
    tasks = defaultdict(list)
    for r in results:
        tasks[r["task_id"]].append(r)

    output = {}
    for tid, entries in tasks.items():
        entries.sort(key=lambda e: (-e["score"], e["timestamp"]))
        output[tid] = entries
    return dict(sorted(output.items()))


# ── Medals ───────────────────────────────────────────────────────────────────


def _medal(rank: int) -> str:
    return {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"#{rank}")


def _grade_emoji(grade: str) -> str:
    return {"gold": "🥇", "silver": "🥈", "bronze": "🥉", "participant": "📋"}.get(grade, "📋")


def _streak_icon(streak: int) -> str:
    if streak >= 7: return "🔥"
