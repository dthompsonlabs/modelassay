from __future__ import annotations

import pytest
from pydantic import TypeAdapter

from modelassay.schemas import Check
from modelassay.scoring import score

CHECK = TypeAdapter(Check)


def exact(*accepted: str) -> Check:
    return CHECK.validate_python({"type": "exact", "accepted": list(accepted)})


def fields(**expected: object) -> Check:
    return CHECK.validate_python({"type": "json_equals", "expected": expected})


@pytest.mark.parametrize("reply", ["billing", " Billing. ", "`billing`", '"BILLING"\n'])
def test_exact_ignores_case_spacing_and_wrapping_marks(reply: str) -> None:
    assert score(exact("billing"), reply).passed


@pytest.mark.parametrize("reply", ["", "The label is billing", "billing, sales", "not billing"])
def test_exact_rejects_anything_else(reply: str) -> None:
    assert not score(exact("billing"), reply).passed


@pytest.mark.parametrize("reply", ['{"n": 3}', '```json\n{"n": 3}\n```', '{"n": 3.0}'])
def test_json_accepts_equal_values(reply: str) -> None:
    assert score(fields(n=3), reply).passed


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ('{"n": "3"}', 'N should be 3, got "3"'),
        ('{"n": true}', "N should be 3, got true"),
        ("{}", "N is missing"),
        ('{"n": 3, "extra": 1}', "Extra was not asked for"),
        ('Here you go: {"n": 3}', "The reply is not a single valid JSON value"),
        ("[3]", "The reply should be an object, got [3]"),
        ("```" + "\n" * 39_000, "The reply is not a single valid JSON value"),
        ("[" * 100_000, "The reply is not a single valid JSON value"),
    ],
)
def test_json_explains_the_first_mismatch(reply: str, reason: str) -> None:
    verdict = score(fields(n=3), reply)
    assert not verdict.passed
    assert verdict.reason == reason


def test_null_true_and_nested_values_are_compared_strictly() -> None:
    check = fields(owner=None, ready=True, names=["A", "B"], args={"id": "T-1"})
    assert score(check, '{"owner":null,"ready":true,"names":["a","b"],"args":{"id":"t-1"}}').passed
    assert not score(check, '{"owner":"","ready":true,"names":["A","B"],"args":{"id":"T-1"}}').passed
    assert not score(check, '{"owner":null,"ready":1,"names":["A","B"],"args":{"id":"T-1"}}').passed
    assert not score(check, '{"owner":null,"ready":true,"names":["B","A"],"args":{"id":"T-1"}}').passed
    assert "args.id" in score(check, '{"owner":null,"ready":true,"names":["A","B"],"args":{"id":"T-2"}}').reason.lower()
