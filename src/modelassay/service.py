"""Application rules shared by the API and the command line."""

from __future__ import annotations

import csv
import io
import platform
import threading
from collections import defaultdict
from datetime import datetime
from importlib import resources
from typing import Any

from modelassay import __version__
from modelassay.config import CloudModel, Settings
from modelassay.providers import MAX_OUTPUT_TOKENS, SEED, Providers, Reply
from modelassay.routing import decide
from modelassay.runner import Runner, rescore, to_sample, worst_cost
from modelassay.schemas import (
    Case,
    Dataset,
    ExperimentRequest,
    ModelRef,
    PolicyRequest,
    Recording,
    RouteTestRequest,
)
from modelassay.stats import summarise
from modelassay.store import SAMPLE_COLUMNS, Conflict, NotFound, Store

ROUTE_TEST_LIMIT_USD = 0.25
RUN_SETTINGS = {"temperature": 0, "seed": SEED, "max_output_tokens": MAX_OUTPUT_TOKENS, "warm_up": True}


class Service:
    def __init__(self, settings: Settings, providers: Providers | None = None) -> None:
        self.settings = settings
        self.store = Store(settings.data_dir / "modelassay.db")
        self.providers = providers or Providers(settings)
        self.runner = Runner(self.store, self.providers, settings)
        self._route_lock = threading.Lock()
        self._route_spend = 0.0
        self._seed()

    def start(self) -> None:
        self.runner.start()

    def close(self) -> None:
        self.runner.close()
        self.providers.close()

    def _seed(self) -> None:
        """Load the built-in test set and recordings on first start."""
        first_start = not self.store.datasets()
        folder = resources.files("modelassay") / "data"
        files = sorted((item for item in folder.iterdir() if item.name.endswith(".json")), key=lambda item: item.name)
        for item in files:
            if not item.name.startswith("recording-"):
                dataset = Dataset.model_validate_json(item.read_text(encoding="utf-8"))
                self.store.add_dataset(dataset, builtin=True)
        for item in files if first_start and self.settings.samples else []:
            if item.name.startswith("recording-"):
                recording = Recording.model_validate_json(item.read_text(encoding="utf-8"))
                experiment_id = self.import_recording(recording)
                self.store.add_policy(PolicyRequest(experiment_id=experiment_id))

    # Runs

    def start_experiment(self, request: ExperimentRequest) -> str:
        self.store.dataset(request.dataset_id, request.dataset_version)
        kinds = {ref.connection for ref in request.models}
        if "replay" in kinds and len(kinds) > 1:
            raise Conflict("Recorded answers can't be mixed with live models in one run")
        if "replay" in kinds:
            recorded = self.store.recorded_models(request.dataset_id, request.dataset_version)
            if any(ref.model not in recorded for ref in request.models):
                raise Conflict("There are no recorded answers from that model for this test set")
        if "cloud" in kinds:
            prices = {price.id for price in self.settings.cloud_models}
            if not self.settings.cloud_enabled or any(
                ref.model not in prices for ref in request.models if ref.connection == "cloud"
            ):
                raise Conflict("Cloud models need an address, a key and a price in your .env file")
            if request.budget_usd <= 0:
                raise Conflict("Set a spending limit above $0 to use a cloud model")
        experiment_id = self.store.create_experiment(
            request,
            origin="replay" if "replay" in kinds else "measured",
            hardware=self.settings.hardware or f"{platform.system()} {platform.machine()}",
            settings=RUN_SETTINGS | {"app_version": __version__},
        )
        self.runner.submit(experiment_id)
        return experiment_id

    def cancel(self, experiment_id: str) -> None:
        if self.store.experiment(experiment_id)["status"] not in {"queued", "running"}:
            raise Conflict("This run is not in progress")
        if not self.store.cancel_queued(experiment_id):
            self.runner.cancel(experiment_id)

    def resume(self, experiment_id: str) -> None:
        if self.store.experiment(experiment_id)["status"] not in {"interrupted", "cancelled", "failed"}:
            raise Conflict("Only a stopped run can be resumed")
        self.store.set_status(experiment_id, "queued")
        self.runner.submit(experiment_id)

    def list_experiments(self) -> list[dict[str, Any]]:
        return [self._progress(item, self.store.samples(item["id"])) for item in self.store.experiments()]

    def _progress(self, item: dict[str, Any], samples: list[dict[str, Any]]) -> dict[str, Any]:
        dataset = self.store.dataset(item["dataset_id"], item["dataset_version"])
        return item | {
            "dataset_name": dataset.name,
            "planned": len(dataset.cases) * len(item["models"]) * item["repeats"],
            "completed": len(samples),
            "results": self._summaries(item, dataset, samples),
        }

    def report(self, experiment_id: str) -> dict[str, Any]:
        item = self.store.experiment(experiment_id)
        dataset = self.store.dataset(item["dataset_id"], item["dataset_version"])
        samples = self.store.samples(experiment_id)
        return self._progress(item, samples) | {
            "dataset": dataset.model_dump(),
            "samples": samples,
        }

    @staticmethod
    def _summaries(item: dict[str, Any], dataset: Dataset, samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
        suite_of = {case.id: case.suite for case in dataset.cases}
        by_model: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in samples:
            by_model[(row["connection"], row["model"])].append(row)
        results = []
        for ref in item["models"]:
            rows = by_model[(ref["connection"], ref["model"])]
            suites = {
                suite.id: summarise(row for row in rows if suite_of[row["case_id"]] == suite.id)
                for suite in dataset.suites
            }
            results.append(ref | summarise(rows) | {"suites": suites})
        return results

    # Files

    def import_recording(self, recording: Recording) -> str:
        dataset = self.store.dataset(recording.dataset_id, recording.dataset_version)
        cases = {case.id: case for case in dataset.cases}
        models: list[ModelRef] = []
        rows = []
        seen = set()
        for sample in recording.samples:
            key = (sample.connection, sample.model, sample.case_id, sample.repeat)
            if sample.case_id not in cases or sample.repeat > recording.repeats or key in seen:
                raise Conflict(f"The recording does not fit its test set (case {sample.case_id})")
            seen.add(key)
            ref = ModelRef(connection=sample.connection, model=sample.model)
            if ref not in models:
                models.append(ref)
            row = sample.model_dump() | {"reason": sample.detail}
            rows.append(rescore(row, cases[sample.case_id]))
        if len(rows) != len(models) * len(cases) * recording.repeats:
            raise Conflict("The recording is missing answers, so its scores could mislead")
        if len(models) > 6:
            raise Conflict("A recording can hold up to 6 models")
        request = ExperimentRequest(
            name=recording.name,
            dataset_id=recording.dataset_id,
            dataset_version=recording.dataset_version,
            models=models,
            repeats=recording.repeats,
        )
        experiment_id = self.store.create_experiment(
            request,
            origin="recorded",
            hardware=recording.hardware,
            settings=recording.settings,
            status="done",
            created_at=f"{recording.recorded_on.isoformat()}T00:00:00+00:00",
            samples=rows,
        )
        return experiment_id

    def export_recording(self, experiment_id: str) -> dict[str, Any]:
        item = self.store.experiment(experiment_id)
        if item["origin"] == "replay":
            raise Conflict("This run replayed saved answers. Export the original recording instead.")
        samples = [
            {key: row[key] for key in SAMPLE_COLUMNS if key != "reason"}
            | {"detail": "" if row["outcome"] in {"passed", "wrong"} else row["reason"]}
            for row in self.store.samples(experiment_id)
        ]
        if item["status"] != "done":
            raise Conflict("Only a finished run can be saved as a recording")
        return Recording.model_validate(
            {
                "format": "modelassay.recording/1",
                "name": item["name"],
                "recorded_on": datetime.fromisoformat(item["created_at"]).astimezone().date().isoformat(),
                "hardware": item["hardware"],
                "settings": item["settings"],
                "dataset_id": item["dataset_id"],
                "dataset_version": item["dataset_version"],
                "repeats": item["repeats"],
                "samples": samples,
            }
        ).model_dump(mode="json")

    def export_csv(self, experiment_id: str) -> str:
        self.store.experiment(experiment_id)
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\r\n", quoting=csv.QUOTE_ALL)
        writer.writerow(SAMPLE_COLUMNS)
        for row in self.store.samples(experiment_id):
            writer.writerow([_safe_cell(row[column]) for column in SAMPLE_COLUMNS])
        return output.getvalue()

    # Routing

    def routes(self) -> dict[str, Any]:
        policy = self.store.policy()
        if policy is None:
            return {"policy": None, "decisions": [], "tests": []}
        item = self.store.experiment(policy["experiment_id"])
        dataset = self.store.dataset(item["dataset_id"], item["dataset_version"])
        summaries = self._summaries(item, dataset, self.store.samples(item["id"]))
        decisions = [
            decide(
                suite.id,
                [
                    {"connection": row["connection"], "model": row["model"]} | row["suites"][suite.id]
                    for row in summaries
                ],
                policy,
            )
            for suite in dataset.suites
        ]
        return {
            "policy": policy,
            "experiment": item,
            "suites": [suite.model_dump() for suite in dataset.suites],
            "cases": [{"id": case.id, "suite": case.suite, "title": case.title} for case in dataset.cases],
            "decisions": decisions,
            "tests": self.store.route_tests(),
        }

    def save_policy(self, policy: PolicyRequest) -> None:
        item = self.store.experiment(policy.experiment_id)
        if item["status"] != "done" or item["origin"] == "replay":
            raise Conflict("Rules need a finished run that is not a replay")
        self.store.add_policy(policy)

    def test_route(self, request: RouteTestRequest) -> dict[str, Any]:
        """Send one task along its route and record what happened at each step."""
        routes = self.routes()
        if routes["policy"] is None:
            raise Conflict("Save routing rules first")
        item = routes["experiment"]
        dataset = self.store.dataset(item["dataset_id"], item["dataset_version"])
        case = next((case for case in dataset.cases if case.id == request.case_id), None)
        if case is None:
            raise NotFound("That task is not in this test set")
        decision = next(row for row in routes["decisions"] if row["suite"] == case.suite)
        offline = {(ref.connection, ref.model) for ref in request.unavailable}
        saved = {
            (row["connection"], row["model"]): row
            for row in reversed(self.store.samples(item["id"]))
            if row["case_id"] == case.id
        }
        steps: list[dict[str, Any]] = []
        answer = None
        for ref in decision["order"]:
            key = (ref["connection"], ref["model"])
            if key in offline:
                steps.append(ref | {"result": "unavailable", "detail": "Treated as offline for this test"})
                continue
            sample = self._ask_live(ref, case) if request.live else saved.get(key)
            if sample is None or sample["outcome"] in {"error", "timeout", "cut_off"}:
                detail = sample["reason"] if sample else "No saved answer"
                steps.append(ref | {"result": "failed", "detail": detail})
                continue
            steps.append(ref | {"result": "answered", "detail": sample["reason"]})
            answer = sample
            break
        result = {
            "suite": case.suite,
            "title": case.title,
            "live": request.live and answer is not None,
            "steps": steps,
            "answered_by": steps[-1]["model"] if answer else None,
            "reply": answer["reply"] if answer else None,
            "outcome": answer["outcome"] if answer else "refused",
            "total_ms": answer["total_ms"] if answer else None,
        }
        self.store.add_route_test(routes["policy"]["version"], case.id, result)
        return result

    def _ask_live(self, ref: dict[str, Any], case: Case) -> dict[str, Any]:
        connection, model = ref["connection"], ref["model"]
        price = next((item for item in self.settings.cloud_models if item.id == model), None)
        if connection == "cloud" and not self._reserve(case, price):
            text = f"Cloud is off, or route tests could pass ${ROUTE_TEST_LIMIT_USD:.2f} since the app started"
            return to_sample(connection, model, case, 1, Reply("", "error", text, 0), None)
        reply = self.providers.ask(connection, model, case, lambda: False)
        return to_sample(connection, model, case, 1, reply, None)

    def _reserve(self, case: Case, price: CloudModel | None) -> bool:
        """Count a route test at its worst cost before it is sent."""
        if price is None or not self.settings.cloud_enabled:
            return False
        worst = worst_cost(case, price)
        with self._route_lock:
            if self._route_spend + worst > ROUTE_TEST_LIMIT_USD:
                return False
            self._route_spend += worst
        return True

    def connections(self) -> list[dict[str, Any]]:
        return [self.providers.discover(name) for name in ("lmstudio", "ollama", "cloud")]


def _safe_cell(value: object) -> object:
    """Stop a spreadsheet from running a model's reply as a formula."""
    if isinstance(value, str) and value.lstrip()[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    return value
