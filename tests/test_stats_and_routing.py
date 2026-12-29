from __future__ import annotations

from itertools import count
from typing import Any

import pytest

from modelassay.routing import decide
from modelassay.stats import percentile, summarise, wilson

IDS = count()


def sample(outcome: str = "passed", ms: float = 100, cost: float | None = 0, case: str | None = None) -> dict[str, Any]:
    return {
        "case_id": case or f"case-{next(IDS)}",
        "outcome": outcome,
        "total_ms": ms,
        "output_tokens": 10,
        "cost_usd": cost,
    }


def test_percentile_uses_measured_values() -> None:
    values = [float(n) for n in range(1, 21)]
    assert percentile(values, 0.5) == 10
    assert percentile(values, 0.95) == 19
    assert percentile([7], 0.95) == 7
    assert percentile([], 0.5) is None


def test_wilson_matches_known_values() -> None:
    low, high = wilson(37, 40)
    assert low == pytest.approx(0.8014, abs=1e-3)
    assert high == pytest.approx(0.9742, abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)
    assert wilson(10, 10)[1] == pytest.approx(1)


def test_failures_stay_in_the_total_but_not_in_the_times() -> None:
    result = summarise(
        [sample(ms=100), sample("wrong", ms=300), sample("error", ms=9_000), sample("timeout", ms=60_000)]
    )
    assert (result["passed"], result["total"], result["no_answer"]) == (1, 4, 2)
    assert result["pass_rate"] == 0.25
    assert result["p95_ms"] == 300


def test_repeats_do_not_inflate_the_evidence() -> None:
    steady = [sample(case="a"), sample(case="a"), sample(case="a")]
    shaky = [sample(case="b"), sample("wrong", case="b"), sample(case="b")]
    result = summarise(steady + shaky)
    assert (result["passed"], result["total"]) == (1, 2)
    assert (result["low"], result["high"]) == wilson(1, 2)


def test_one_unknown_cost_makes_the_total_unknown() -> None:
    assert summarise([sample(cost=0.5), sample(cost=None)])["cost_usd"] is None
    assert summarise([sample(cost=0.5), sample("wrong", cost=0.5)])["cost_per_pass_usd"] == 1.0


def model(name: str, connection: str = "lmstudio", **changes: Any) -> dict[str, Any]:
    base = {"passed": 9, "total": 10, "pass_rate": 0.9, "p50_ms": 1000, "p95_ms": 2000, "cost_per_pass_usd": 0.0}
    return {"connection": connection, "model": name} | base | changes


RULES = {"min_pass_rate": 0.85, "max_p95_ms": 5000, "local_only": False}


def order(result: dict[str, Any]) -> list[str]:
    return [item["model"] for item in result["order"]]


def test_cheapest_wins_then_fastest_and_unknown_cost_is_last() -> None:
    models = [
        model("unknown", "cloud", cost_per_pass_usd=None, p50_ms=1),
        model("paid", "cloud", cost_per_pass_usd=0.01),
        model("slow"),
        model("quick", p50_ms=500),
    ]
    assert order(decide("s", models, RULES)) == ["quick", "slow", "paid", "unknown"]


def test_local_only_blocks_cloud_even_when_nothing_else_is_left() -> None:
    result = decide("s", [model("paid", "cloud"), model("weak", passed=2, pass_rate=0.2)], RULES | {"local_only": True})
    assert result["order"] == []
    assert "refused" in result["why"]
    assert "local only" in result["candidates"][0]["reasons"][0]


def test_every_broken_rule_is_reported() -> None:
    result = decide("s", [model("bad", passed=1, pass_rate=0.1, p95_ms=9000)], RULES)
    assert len(result["candidates"][0]["reasons"]) == 2
    assert decide("s", [model("no time", p95_ms=None)], RULES)["order"] == []
