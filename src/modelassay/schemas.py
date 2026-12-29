"""Validated shapes for datasets, experiments, recordings and policies."""

from __future__ import annotations

import math
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Slug = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")]
Outcome = Literal["passed", "wrong", "cut_off", "timeout", "error"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Scalar = Annotated[str, Field(max_length=200)] | bool | int | float | None
Milliseconds = Annotated[float, Field(ge=0, le=7_200_000)]
Tokens = Annotated[int, Field(ge=0, le=10_000_000)]
MAX_DEPTH = 12
MAX_VALUES = 500


def _check_json(value: dict[str, Any]) -> None:
    """Refuse answers that are too deep, too large, or that can't be written back out as JSON."""
    waiting: list[tuple[Any, int]] = [(value, 1)]
    seen = 0
    while waiting:
        item, depth = waiting.pop()
        seen += 1
        if depth > MAX_DEPTH or seen > MAX_VALUES:
            raise ValueError(f"the expected answer is limited to {MAX_DEPTH} levels and {MAX_VALUES} values")
        if isinstance(item, dict):
            waiting += [(part, depth + 1) for pair in item.items() for part in pair]
        elif isinstance(item, list):
            waiting += [(part, depth + 1) for part in item]
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("numbers must be finite")
        elif isinstance(item, int) and abs(item) > 2**53:
            raise ValueError("whole numbers must be between -2^53 and 2^53")
        elif isinstance(item, str) and any("\ud800" <= letter <= "\udfff" for letter in item):
            raise ValueError("text contains broken characters")


class ExactCheck(Strict):
    type: Literal["exact"]
    accepted: list[Annotated[str, Field(min_length=1, max_length=500)]] = Field(min_length=1, max_length=20)


class JsonCheck(Strict):
    type: Literal["json_equals"]
    expected: dict[str, Any]

    @field_validator("expected")
    @classmethod
    def _plain_and_small(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_json(value)
        return value


Check = Annotated[ExactCheck | JsonCheck, Field(discriminator="type")]


class Case(Strict):
    id: Slug
    suite: Slug
    title: str = Field(min_length=1, max_length=120)
    system: str = Field(default="", max_length=8_000)
    prompt: str = Field(min_length=1, max_length=20_000)
    check: Check


class Suite(Strict):
    id: Slug
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=300)


class Dataset(Strict):
    format: Literal["modelassay.dataset/1"]
    id: Slug
    name: str = Field(min_length=1, max_length=80)
    version: int = Field(ge=1, le=100_000)
    description: str = Field(default="", max_length=600)
    suites: list[Suite] = Field(min_length=1, max_length=12)
    cases: list[Case] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _consistent(self) -> Dataset:
        suites = [suite.id for suite in self.suites]
        cases = [case.id for case in self.cases]
        if len(set(suites)) != len(suites):
            raise ValueError("suite ids must be unique")
        if len(set(cases)) != len(cases):
            raise ValueError("case ids must be unique")
        unknown = {case.suite for case in self.cases} - set(suites)
        if unknown:
            raise ValueError(f"cases use suites that are not defined: {', '.join(sorted(unknown))}")
        empty = set(suites) - {case.suite for case in self.cases}
        if empty:
            raise ValueError(f"suites have no cases: {', '.join(sorted(empty))}")
        return self


class ModelRef(Strict):
    connection: Literal["lmstudio", "ollama", "cloud", "replay"]
    model: str = Field(min_length=1, max_length=200)


class ExperimentRequest(Strict):
    name: str = Field(min_length=1, max_length=80)
    dataset_id: Slug
    dataset_version: int = Field(ge=1)
    models: list[ModelRef] = Field(min_length=1, max_length=6)
    repeats: int = Field(default=1, ge=1, le=5)
    budget_usd: float = Field(default=0, ge=0, le=100)

    @model_validator(mode="after")
    def _no_duplicates(self) -> ExperimentRequest:
        if len({(m.connection, m.model) for m in self.models}) != len(self.models):
            raise ValueError("each model can be chosen once")
        return self


class RecordedSample(Strict):
    """One answer as the model gave it. The verdict is worked out again on import."""

    connection: Literal["lmstudio", "ollama", "cloud"]
    model: str = Field(min_length=1, max_length=200)
    case_id: Slug
    repeat: int = Field(ge=1, le=5)
    reply: str = Field(max_length=40_000)
    outcome: Outcome
    detail: str = Field(default="", max_length=500)
    total_ms: Milliseconds
    first_token_ms: Milliseconds | None = None
    input_tokens: Tokens | None = None
    output_tokens: Tokens | None = None
    cost_usd: float | None = Field(default=None, ge=0, le=100_000)


class Recording(Strict):
    """A finished experiment in a file that can be shared and replayed."""

    format: Literal["modelassay.recording/1"]
    name: str = Field(min_length=1, max_length=80)
    recorded_on: date
    hardware: str = Field(default="", max_length=200)
    settings: dict[Annotated[str, Field(max_length=60)], Scalar] = Field(default_factory=dict, max_length=20)
    dataset_id: Slug
    dataset_version: int = Field(ge=1)
    repeats: int = Field(ge=1, le=5)
    samples: list[RecordedSample] = Field(min_length=1, max_length=15_000)


class PolicyRequest(Strict):
    """The rules a model must meet before it may handle a kind of task."""

    experiment_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    min_pass_rate: float = Field(default=0.85, ge=0, le=1)
    max_p95_ms: float | None = Field(default=None, gt=0, le=600_000)
    local_only: bool = True


class RouteTestRequest(Strict):
    case_id: Slug
    live: bool = False
    unavailable: list[ModelRef] = Field(default_factory=list, max_length=6)
