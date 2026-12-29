"""Small, tested statistics. Every figure on screen comes from here."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

Z95 = 1.959963984540054


def percentile(values: Sequence[float], fraction: float) -> float | None:
    """Nearest-rank percentile: always a time that was really measured."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def wilson(passed: int, total: int) -> tuple[float, float]:
    """95% range for a pass rate. Honest about small samples."""
    if total == 0:
        return (0.0, 1.0)
    rate = passed / total
    scale = 1 + Z95**2 / total
    middle = (rate + Z95**2 / (2 * total)) / scale
    spread = Z95 * math.sqrt(rate * (1 - rate) / total + Z95**2 / (4 * total**2)) / scale
    return (max(0.0, middle - spread), min(1.0, middle + spread))


def summarise(samples: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Summarise samples by task. A task passes only when every repeat passes.

    Repeats of one task are near copies of each other, so counting them as separate
    evidence would make a pass rate look more certain than it is.
    """
    rows = list(samples)
    tasks: dict[str, list[str]] = {}
    for row in rows:
        tasks.setdefault(row["case_id"], []).append(row["outcome"])
    total = len(tasks)
    passed = sum(all(outcome == "passed" for outcome in outcomes) for outcomes in tasks.values())
    answered = [row for row in rows if row["outcome"] in {"passed", "wrong", "cut_off"}]
    times = [row["total_ms"] for row in answered]
    speeds = [
        row["output_tokens"] / (row["total_ms"] / 1000)
        for row in answered
        if row["output_tokens"] and row["total_ms"] > 0
    ]
    costs = [row["cost_usd"] for row in rows]
    cost = sum(costs) if rows and all(value is not None for value in costs) else None
    low, high = wilson(passed, total)
    return {
        "total": total,
        "passed": passed,
        "pass_rate": passed / total if total else None,
        "low": low,
        "high": high,
        "no_answer": sum(bool({"error", "timeout"} & set(outcomes)) for outcomes in tasks.values()),
        "p50_ms": percentile(times, 0.5),
        "p95_ms": percentile(times, 0.95),
        "tokens_per_second": percentile(speeds, 0.5),
        "cost_usd": cost,
        "cost_per_pass_usd": cost / passed if cost is not None and passed else None,
    }
