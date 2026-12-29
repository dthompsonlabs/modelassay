"""Choose a model for each kind of task from measured results and stated rules."""

from __future__ import annotations

import math
from typing import Any


def _seconds(value: float) -> str:
    return f"{value / 1000:.1f} s"


def judge(summary: dict[str, Any], policy: dict[str, Any]) -> list[str]:
    """Return every reason a model may not take this work. An empty list means it may."""
    reasons = []
    if policy["local_only"] and summary["connection"] == "cloud":
        reasons.append("Runs in the cloud, and the rules say local only")
    if summary["pass_rate"] is None or summary["pass_rate"] < policy["min_pass_rate"]:
        reasons.append(
            f"Passed {summary['passed']} of {summary['total']}, below the {policy['min_pass_rate']:.0%} minimum"
        )
    limit = policy["max_p95_ms"]
    if limit is not None and (summary["p95_ms"] is None or summary["p95_ms"] > limit):
        measured = "no time measured" if summary["p95_ms"] is None else _seconds(summary["p95_ms"])
        reasons.append(f"Slow answers take {measured}, over the {_seconds(limit)} limit")
    return reasons


def decide(suite: str, summaries: list[dict[str, Any]], policy: dict[str, Any]) -> dict[str, Any]:
    """Rank the models allowed to do this work: cheapest first, then fastest."""
    candidates = [summary | {"reasons": judge(summary, policy)} for summary in summaries]
    allowed = [item for item in candidates if not item["reasons"]]
    allowed.sort(
        key=lambda item: (
            math.inf if item["cost_per_pass_usd"] is None else item["cost_per_pass_usd"],
            math.inf if item["p50_ms"] is None else item["p50_ms"],
            item["model"],
        )
    )
    order = [{"connection": item["connection"], "model": item["model"]} for item in allowed]
    if not order:
        why = "No model meets the rules, so this work is refused rather than sent to a weaker model."
    elif len(order) == 1:
        why = "The only model that meets the rules."
    else:
        first, second = allowed[0], allowed[1]
        tied = first["cost_per_pass_usd"] == second["cost_per_pass_usd"]
        if first["cost_per_pass_usd"] is None:
            lead = "Cost unknown, so chosen for speed"
        else:
            lead = "Costs the same as the runner-up but answers faster" if tied else "Lowest known cost"
        why = f"{lead}. {len(order)} models meet the rules."
    return {"suite": suite, "order": order, "why": why, "candidates": candidates}
