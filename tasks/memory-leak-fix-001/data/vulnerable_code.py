"""
vulnerable_code.py — Example code with intentional memory leaks.

This file is used as the baseline for the memory-leak-fix-001 task.
It contains deliberate resource-management issues:

  1. Unclosed file handles (no `with` statement).
  2. Unbounded list growth inside a loop.
  3. No proper cleanup on early exit.

DO NOT use this code in production.
"""

import os
import time

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")


def read_log_files_unsafe(directory: str) -> list:
    """Read all .log files in a directory without closing handles.

    WARNING: File handles are never explicitly closed.  On some platforms
    this can exhaust the file-descriptor limit when many files are read.
    """
    records = []
    for filename in os.listdir(directory):
        if filename.endswith(".log"):
            # BUG: file handle is never closed
            f = open(os.path.join(directory, filename), "r", encoding="utf-8")
            content = f.read()
            records.append(content)
            # f.close() is missing
    return records


def accumulate_forever(items: list) -> list:
    """Loop that continuously appends to the input list — O(n²) memory.

    WARNING: The caller's list grows without bound on every call.
    """
    accumulated = []
    for i, item in enumerate(items):
        # BUG: unbounded growth — every call appends all items anew
        accumulated.extend(items[: i + 1])
    return accumulated


def process_data_unsafe(data: list) -> dict:
    """Simulate a data-processing pipeline that leaks memory.

    - Opens a debug log file and never closes it.
    - Appends intermediate results to a module-level cache that grows
      each time the function is called.
    """
    # BUG: unclosed file handle — also creates dir to ensure it can run
    os.makedirs(DATA_DIR, exist_ok=True)
    debug_log = open(os.path.join(DATA_DIR, "debug.log"), "a", encoding="utf-8")
    debug_log.write(f"Processing {len(data)} items\n")

    # BUG: unbounded accumulation
    result = accumulate_forever(data)

    # Simulate some work
    summary = {"items_processed": len(result), "status": "done"}
    return summary


def main():
    """Entry-point that exercises the leaks."""
    print("Starting processing...")

    sample_data = [f"record-{i}" for i in range(100)]

    # Call multiple times — each call leaks more memory
    for cycle in range(10):
        result = process_data_unsafe(sample_data)
        print(f"Cycle {cycle + 1}: processed {result['items_processed']} items")
        time.sleep(0.01)

    print("Processing complete.")
    print(f"Summary: processed final batch")
    return 0


if __name__ == "__main__":
    exit(main())
