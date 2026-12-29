from __future__ import annotations

import copy
import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from conftest import SMALL
from fastapi.testclient import TestClient

from modelassay.app import create_app
from modelassay.service import Service

JSON = {"content-type": "application/json"}
KEY = "test-key-do-not-leak"


@pytest.fixture
def client(make_service: Callable[..., Service]) -> Iterator[TestClient]:
    service = make_service()
    with TestClient(create_app(service.settings, service), base_url="http://127.0.0.1:4501") as test_client:
        yield test_client


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1.evil.example", "", "[bad"])
def test_other_host_names_are_refused(client: TestClient, host: str) -> None:
    response = client.get("/api/runs", headers={"host": host})
    assert response.status_code in {400, 403}
    assert "error" in response.json()


@pytest.mark.parametrize("host", ["127.0.0.1:4501", "localhost:9", "[::1]:4501"])
def test_local_host_names_work(client: TestClient, host: str) -> None:
    assert client.get("/api/health", headers={"host": host}).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://evil.example"},
        {"origin": "null"},
        {"origin": "http://127.0.0.1:9999"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
def test_other_websites_cannot_make_changes(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/api/datasets", json=SMALL, headers=headers).status_code == 403


def test_body_type_and_size_limits(client: TestClient) -> None:
    assert client.post("/api/datasets", data={"a": "b"}).status_code == 415
    assert client.post("/api/datasets", content=b"{" + b" " * 8_400_000).status_code == 413
    assert client.post("/api/datasets", content=iter([b"{}"])).status_code == 411


def test_security_headers_are_on_every_kind_of_response(client: TestClient) -> None:
    for response in (client.get("/api/health"), client.get("/api/none"), client.get("/", headers={"host": "x"})):
        policy = response.headers["content-security-policy"]
        assert "default-src 'none'" in policy
        assert "unsafe" not in policy
        assert response.headers["x-content-type-options"] == "nosniff"


def test_the_cloud_key_never_leaves_settings(client: TestClient) -> None:
    pages = [client.get(path).text for path in ("/api/connections", "/api/runs", "/api/routing", "/api/openapi.json")]
    assert KEY not in "".join(pages)
    assert KEY not in repr(client.app)
    cloud = client.get("/api/connections").json()[2]
    assert (cloud["state"], cloud["local"]) == ("ready", False)


def test_web_requests_cannot_choose_an_address(client: TestClient) -> None:
    body = {
        "name": "x",
        "dataset_id": "small",
        "dataset_version": 1,
        "models": [{"connection": "http://169.254.169.254", "model": "x"}],
    }
    assert client.post("/api/runs", json=body).status_code == 422
    body["models"] = [{"connection": "lmstudio", "model": "x", "url": "http://169.254.169.254"}]
    assert client.post("/api/runs", json=body).status_code == 422


def test_dataset_import_is_validated_and_versions_never_change(client: TestClient) -> None:
    assert client.post("/api/datasets", json=SMALL).json()["added"] is False
    changed = copy.deepcopy(SMALL)
    changed["name"] = "Changed"
    clash = client.post("/api/datasets", json=changed)
    assert clash.status_code == 409
    assert "Raise the version" in clash.json()["error"]["message"]
    changed["version"] = 2
    assert client.post("/api/datasets", json=changed).status_code == 201
    changed["version"] = 3
    changed["cases"][0]["suite"] = "missing"
    assert "not defined" in client.post("/api/datasets", json=changed).json()["error"]["message"]
    changed["id"] = "../../etc"
    assert client.post("/api/datasets", json=changed).status_code == 422


def nested(levels: int) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for _ in range(levels):
        value = {"a": value}
    return value


@pytest.mark.parametrize("expected", ['{"a": NaN}', '{"a": 1e999}', '{"a": "\\ud800"}', '{"a": 99999999999999999999}'])
def test_expected_answers_that_cannot_be_saved_are_refused(client: TestClient, expected: str) -> None:
    body = json.dumps(SMALL | {"version": 5}).replace('{"count": 3}', expected)
    assert client.post("/api/datasets", content=body, headers=JSON).status_code == 422


def test_deeply_nested_files_are_refused(client: TestClient) -> None:
    for levels in (20, 300, 900):
        changed = copy.deepcopy(SMALL) | {"version": 6}
        changed["cases"][2]["check"]["expected"] = nested(levels)
        assert client.post("/api/datasets", json=changed).status_code == 422
    assert client.post("/api/datasets", content="[" * 200_000, headers=JSON).status_code in {400, 422}


@pytest.mark.parametrize(
    ("outer", "inner"),
    [
        ({"settings": nested(900)}, {}),
        ({"settings": {"a": float("nan")}}, {}),
        ({"recorded_on": "9999-99-99"}, {}),
        ({}, {"total_ms": float("inf")}),
        ({}, {"input_tokens": 99999999999999999999}),
    ],
)
def test_a_hostile_recording_is_refused_and_leaves_nothing_behind(
    client: TestClient, outer: dict[str, Any], inner: dict[str, Any]
) -> None:
    sample = {"connection": "ollama", "model": "m", "repeat": 1, "reply": "yes", "outcome": "passed", "total_ms": 1}
    recording = {
        "format": "modelassay.recording/1",
        "name": "x",
        "recorded_on": "2026-12-28",
        "dataset_id": "small",
        "dataset_version": 1,
        "repeats": 1,
        "samples": [sample | {"case_id": name} for name in ("sort-01", "sort-02", "pull-01")],
    }
    assert client.post("/api/recordings", content=json.dumps(recording), headers=JSON).status_code == 201
    recording["samples"][0] |= inner
    bad = client.post("/api/recordings", content=json.dumps(recording | outer), headers=JSON)
    assert bad.status_code == 422
    assert len(client.get("/api/runs").json()) == 1


def test_ids_are_checked_before_use(client: TestClient) -> None:
    assert client.get("/api/runs/' OR 1=1 --").status_code == 422
    assert client.get(f"/api/runs/{'0' * 32}").status_code == 404
    assert client.get("/api/datasets/small/9").status_code == 404
    assert client.delete(f"/api/runs/{'0' * 32}").status_code == 404


def test_a_run_through_the_api(client: TestClient) -> None:
    body = {
        "name": "Via API",
        "dataset_id": "small",
        "dataset_version": 1,
        "models": [{"connection": "ollama", "model": "good"}],
    }
    run_id = client.post("/api/runs", json=body).json()["id"]
    for _ in range(500):
        report = client.get(f"/api/runs/{run_id}").json()
        if report["status"] == "done":
            break
    assert report["results"][0]["passed"] == 3
    assert client.get(f"/api/runs/{run_id}/export.json").json()["format"] == "modelassay.recording/1"
    assert client.get(f"/api/runs/{run_id}/export.csv").headers["content-type"].startswith("text/csv")
    policy = {"experiment_id": run_id, "min_pass_rate": 0.9}
    assert len(client.post("/api/routing/policy", json=policy).json()["decisions"]) == 2
    assert client.post("/api/routing/test", json={"case_id": "sort-01"}).json()["outcome"] == "passed"
    assert client.post(f"/api/runs/{run_id}/cancel").status_code == 409
    assert client.delete(f"/api/runs/{run_id}").status_code == 409
