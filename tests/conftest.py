from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from modelassay.config import CloudModel, Settings
from modelassay.providers import Providers
from modelassay.schemas import Dataset
from modelassay.service import Service

SMALL = {
    "format": "modelassay.dataset/1",
    "id": "small",
    "name": "Small",
    "version": 1,
    "suites": [{"id": "sort", "name": "Sort"}, {"id": "pull", "name": "Pull"}],
    "cases": [
        {
            "id": "sort-01",
            "suite": "sort",
            "title": "One",
            "prompt": "Say yes",
            "check": {"type": "exact", "accepted": ["yes"]},
        },
        {
            "id": "sort-02",
            "suite": "sort",
            "title": "Two",
            "prompt": "Say no",
            "check": {"type": "exact", "accepted": ["no"]},
        },
        {
            "id": "pull-01",
            "suite": "pull",
            "title": "Three",
            "prompt": "Count",
            "check": {"type": "json_equals", "expected": {"count": 3}},
        },
    ],
}
ANSWERS = {"Say yes": "yes", "Say no": "no", "Count": '{"count": 3}'}


def stream(text: str, *, finish: str | None = "stop", usage: dict[str, int] | None = None) -> httpx.Response:
    events: list[dict[str, Any]] = [{"choices": [{"delta": {"content": part}}]} for part in text]
    events.append({"choices": [{"delta": {}, "finish_reason": finish}]})
    if usage:
        events.append({"choices": [], "usage": usage})
    body = "".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n"
    return httpx.Response(200, text=body)


def answer(request: httpx.Request) -> httpx.Response:
    """A stand-in model server that knows every answer in the small test set."""
    if request.method == "GET":
        return httpx.Response(200, json={"data": [{"id": "good"}, {"id": "text-embed-x"}]})
    prompt = json.loads(request.content)["messages"][-1]["content"]
    return stream(ANSWERS.get(prompt, "ready"), usage={"prompt_tokens": 10, "completion_tokens": 5})


Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path,
        samples=False,
        cloud_url="https://cloud.example/v1",
        cloud_key="test-key-do-not-leak",
        cloud_models=[CloudModel(id="paid", input_usd=1, output_usd=2, checked_on="2026-12-28")],
    )


@pytest.fixture
def make_service(settings: Settings) -> Iterator[Callable[..., Service]]:
    made: list[Service] = []

    def make(handler: Handler = answer, **changes: Any) -> Service:
        current = settings.model_copy(update=changes)
        service = Service(current, Providers(current, httpx.MockTransport(handler)))
        service.store.add_dataset(Dataset.model_validate(SMALL))
        made.append(service)
        return service

    yield make
    for service in made:
        if service.runner._thread.is_alive():
            service.close()
