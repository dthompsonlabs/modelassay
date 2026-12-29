from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from conftest import answer, stream

from modelassay.config import CloudModel
from modelassay.providers import Providers
from modelassay.schemas import Case, ExperimentRequest, PolicyRequest, Recording, RouteTestRequest
from modelassay.service import Service
from modelassay.store import Conflict, NotFound

Make = Callable[..., Service]


def request(*models: tuple[str, str], **changes: Any) -> ExperimentRequest:
    chosen = [{"connection": c, "model": m} for c, m in models or (("lmstudio", "good"),)]
    return ExperimentRequest.model_validate(
        {"name": "Test", "dataset_id": "small", "dataset_version": 1, "models": chosen} | changes
    )


def finish(service: Service, run_id: str, *, wait: float = 10) -> dict[str, Any]:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        report = service.report(run_id)
        if report["status"] not in {"queued", "running"}:
            return report
        time.sleep(0.01)
    raise AssertionError("the run did not finish")


def run(service: Service, body: ExperimentRequest) -> dict[str, Any]:
    service.start()
    return finish(service, service.start_experiment(body))


def test_a_run_scores_every_case_and_repeat(make_service: Make) -> None:
    report = run(make_service(), request(repeats=2))
    assert report["status"] == "done"
    assert report["completed"] == report["planned"] == 6
    result = report["results"][0]
    assert (result["passed"], result["cost_usd"], result["suites"]["pull"]["total"]) == (3, 0, 1)


@pytest.mark.parametrize(
    ("handler", "outcome"),
    [
        (lambda _: httpx.Response(500), "error"),
        (lambda _: httpx.Response(302, headers={"location": "http://169.254.169.254/"}), "error"),
        (lambda _: stream("half an ans", finish="length"), "cut_off"),
        (lambda _: stream("no end", finish=None), "error"),
        (lambda _: httpx.Response(200, text='data: {"error": "secret detail"}\n\n'), "error"),
        (lambda _: httpx.Response(200, text="data: not json\n\n"), "error"),
        (lambda _: httpx.Response(200, text='data: {"choices": [5]}\n\n'), "error"),
        (lambda _: stream("x" * 50_000), "cut_off"),
    ],
)
def test_bad_servers_are_recorded_not_hidden(make_service: Make, handler: Any, outcome: str) -> None:
    report = run(make_service(handler), request())
    assert report["status"] == "done"
    assert {row["outcome"] for row in report["samples"]} == {outcome}
    assert report["results"][0]["total"] == 3
    assert "secret detail" not in json.dumps(report)


@pytest.mark.parametrize(("error", "outcome"), [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "error")])
def test_network_failures_are_recorded(make_service: Make, error: type[Exception], outcome: str) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise error("boom")

    assert run(make_service(fail), request())["samples"][0]["outcome"] == outcome


def test_a_slow_stream_hits_the_overall_time_limit(settings: Any) -> None:
    def drip(_: httpx.Request) -> httpx.Response:
        def parts() -> Any:
            while True:
                time.sleep(0.02)
                yield b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n'

        return httpx.Response(200, content=parts())

    providers = Providers(settings.model_copy(update={"request_timeout": 0.1}), httpx.MockTransport(drip))
    case = Case.model_validate(
        {"id": "a", "suite": "a", "title": "a", "prompt": "a", "check": {"type": "exact", "accepted": ["a"]}}
    )
    assert providers.ask("lmstudio", "m", case, lambda: False).status == "timeout"


def test_stop_then_resume_finishes_without_repeating_work(make_service: Make) -> None:
    gate, calls = threading.Event(), []

    def slow(req: httpx.Request) -> httpx.Response:
        calls.append(json.loads(req.content)["messages"][-1]["content"])
        if len(calls) == 3:
            gate.wait(5)
        return answer(req)

    service = make_service(slow)
    service.start()
    run_id = service.start_experiment(request())
    while len(calls) < 3:
        time.sleep(0.01)
    with pytest.raises(Conflict):
        service.store.delete_experiment(run_id)
    service.cancel(run_id)
    gate.set()
    stopped = finish(service, run_id)
    assert (stopped["status"], stopped["completed"]) == ("cancelled", 1)
    service.resume(run_id)
    done = finish(service, run_id)
    assert (done["status"], done["completed"]) == ("done", 3)
    assert calls.count("Say yes") == 1


def test_a_run_cut_short_by_a_crash_can_be_resumed(make_service: Make) -> None:
    crashed = make_service()
    run_id = crashed.store.create_experiment(request(), origin="measured", hardware="", settings={}, status="running")
    restarted = make_service()
    restarted.start()
    assert restarted.store.experiment(run_id)["status"] == "interrupted"
    restarted.resume(run_id)
    assert finish(restarted, run_id)["completed"] == 3


def test_only_one_worker_can_claim_a_run(make_service: Make) -> None:
    service = make_service()
    run_id = service.store.create_experiment(request(), origin="measured", hardware="", settings={})
    assert service.store.claim(run_id)
    assert not service.store.claim(run_id)


def test_cloud_cost_is_measured_from_reported_tokens(make_service: Make) -> None:
    report = run(make_service(), request(("cloud", "paid"), budget_usd=1))
    assert report["results"][0]["cost_usd"] == pytest.approx(3 * (10 * 1 + 5 * 2) / 1e6)


def test_cloud_stops_before_the_limit_could_be_passed(make_service: Make) -> None:
    report = run(make_service(), request(("cloud", "paid"), budget_usd=0.00421))
    assert report["status"] == "budget_reached"
    assert report["results"][0]["cost_usd"] <= 0.00421


def test_missing_token_counts_spend_the_budget_at_the_worst_case(make_service: Make) -> None:
    report = run(make_service(lambda _: stream("yes")), request(("cloud", "paid"), budget_usd=0.009))
    assert report["status"] == "budget_reached"
    assert report["completed"] == 2
    assert report["results"][0]["cost_usd"] is None


def test_stopping_and_resuming_cannot_hide_cloud_spending(make_service: Make) -> None:
    service = make_service(lambda _: httpx.Response(500))
    service.start()
    run_id = service.start_experiment(request(("cloud", "paid"), budget_usd=0.009))
    assert finish(service, run_id)["status"] == "budget_reached"
    service.store.set_status(run_id, "cancelled")
    before = service.report(run_id)
    service.resume(run_id)
    after = finish(service, run_id)
    assert (after["status"], after["completed"]) == ("budget_reached", before["completed"])
    assert 0.008 < after["spent_usd"] <= 0.009


def test_live_route_tests_share_one_spending_limit(make_service: Make) -> None:
    prices = [CloudModel(id="paid", input_usd=0, output_usd=50, checked_on="2026-12-28")]
    service = make_service(cloud_models=prices)
    report = run(service, request(("cloud", "paid"), budget_usd=1))
    service.save_policy(PolicyRequest(experiment_id=report["id"], local_only=False))
    body = RouteTestRequest(case_id="sort-01", live=True)
    assert [service.test_route(body)["outcome"] for _ in range(3)] == ["passed", "passed", "refused"]


def test_a_live_failure_moves_on_to_the_backup(make_service: Make) -> None:
    broken: set[str] = set()

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if json.loads(req.content)["model"] in broken else answer(req)

    service = make_service(handler)
    report = run(service, request(("lmstudio", "a"), ("lmstudio", "b")))
    service.save_policy(PolicyRequest(experiment_id=report["id"]))
    body = RouteTestRequest(case_id="sort-01", live=True)
    first = str(service.test_route(body)["answered_by"])
    broken.add(first)
    result = service.test_route(body)
    assert [step["result"] for step in result["steps"]] == ["failed", "answered"]
    assert result["answered_by"] != first


def test_deleting_a_run_cannot_bring_back_older_rules(make_service: Make) -> None:
    service = make_service()
    first = run(service, request())["id"]
    second = finish(service, service.start_experiment(request()))["id"]
    service.save_policy(PolicyRequest(experiment_id=first, local_only=False))
    service.save_policy(PolicyRequest(experiment_id=second, local_only=True))
    with pytest.raises(Conflict, match="routing rules use this run"):
        service.store.delete_experiment(second)
    service.store.delete_experiment(first)
    policy = service.store.policy()
    assert policy
    assert policy["local_only"] is True


def test_a_waiting_run_stops_at_once(make_service: Make) -> None:
    service = make_service()
    run_id = service.store.create_experiment(request(), origin="measured", hardware="", settings={})
    service.cancel(run_id)
    assert service.store.experiment(run_id)["status"] == "cancelled"
    service.start()
    service.resume(run_id)
    assert finish(service, run_id)["status"] == "done"


def test_requests_that_cannot_run_are_refused(make_service: Make) -> None:
    service = make_service()
    with pytest.raises(Conflict, match="spending limit"):
        service.start_experiment(request(("cloud", "paid")))
    with pytest.raises(Conflict, match="price"):
        service.start_experiment(request(("cloud", "unpriced"), budget_usd=1))
    with pytest.raises(Conflict, match="mixed"):
        service.start_experiment(request(("replay", "good"), ("lmstudio", "good")))
    with pytest.raises(Conflict, match="no recorded answers"):
        service.start_experiment(request(("replay", "good")))
    with pytest.raises(NotFound):
        service.start_experiment(request(dataset_version=9))
    with pytest.raises(Conflict, match="stopped run"):
        service.resume(service.store.create_experiment(request(), origin="measured", hardware="", settings={}))


def test_recordings_are_scored_again_and_can_be_replayed(make_service: Make) -> None:
    service = make_service()
    report = run(service, request())
    exported = service.export_recording(report["id"])
    exported["samples"][0]["reply"] = "tampered"
    assert exported["samples"][0]["outcome"] == "passed"
    imported = service.report(service.import_recording(Recording.model_validate(exported)))
    assert imported["origin"] == "recorded"
    assert imported["samples"][0]["outcome"] == "wrong"
    replay = finish(service, service.start_experiment(request(("replay", "good"))))
    assert (replay["origin"], replay["results"][0]["passed"]) == ("replay", 2)
    with pytest.raises(Conflict, match="not a replay"):
        service.save_policy(PolicyRequest(experiment_id=replay["id"]))
    with pytest.raises(Conflict, match="original recording"):
        service.export_recording(replay["id"])


def test_a_recording_must_fit_its_test_set(make_service: Make) -> None:
    service = make_service()
    recording = service.export_recording(run(service, request())["id"])
    partial = recording | {"samples": recording["samples"][:-1]}
    with pytest.raises(Conflict, match="missing answers"):
        service.import_recording(Recording.model_validate(partial))
    recording["samples"].append(recording["samples"][0])
    with pytest.raises(Conflict, match="does not fit"):
        service.import_recording(Recording.model_validate(recording))


def test_csv_export_disarms_spreadsheet_formulas(make_service: Make) -> None:
    service = make_service(lambda _: stream('=HYPERLINK("http://x")'))
    text = service.export_csv(run(service, request())["id"])
    assert "\"'=HYPERLINK" in text


def test_routing_falls_back_then_refuses(make_service: Make) -> None:
    service = make_service()
    with pytest.raises(Conflict, match="rules first"):
        service.test_route(RouteTestRequest(case_id="sort-01"))
    report = run(service, request(("lmstudio", "a"), ("lmstudio", "b"), ("cloud", "paid"), budget_usd=1))
    service.save_policy(PolicyRequest(experiment_id=report["id"], min_pass_rate=1))
    first = service.test_route(RouteTestRequest(case_id="sort-01", live=True))
    assert first["outcome"] == "passed"
    top = first["answered_by"]
    offline = [{"connection": "lmstudio", "model": top}]
    second = service.test_route(RouteTestRequest.model_validate({"case_id": "sort-01", "unavailable": offline}))
    assert [step["result"] for step in second["steps"]] == ["unavailable", "answered"]
    both = [{"connection": "lmstudio", "model": name} for name in ("a", "b")]
    third = service.test_route(RouteTestRequest.model_validate({"case_id": "sort-01", "unavailable": both}))
    assert (third["outcome"], third["answered_by"]) == ("refused", None)
    assert "paid" not in [step["model"] for step in third["steps"]]
    assert len(service.routes()["tests"]) == 3
    with pytest.raises(NotFound):
        service.test_route(RouteTestRequest(case_id="nope"))


def test_rules_need_a_finished_run(make_service: Make) -> None:
    service = make_service()
    run_id = service.store.create_experiment(request(), origin="measured", hardware="", settings={})
    with pytest.raises(Conflict, match="finished run"):
        service.save_policy(PolicyRequest(experiment_id=run_id))
