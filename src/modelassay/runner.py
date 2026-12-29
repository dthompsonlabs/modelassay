"""Runs experiments one at a time on a background thread."""

from __future__ import annotations

import logging
import queue
import threading
from typing import Any

from modelassay.config import CloudModel, Settings
from modelassay.providers import MAX_OUTPUT_TOKENS, Providers, Reply
from modelassay.schemas import Case, Dataset
from modelassay.scoring import score
from modelassay.store import Store

log = logging.getLogger(__name__)
WARM_UP = Case.model_validate(
    {"id": "warm-up", "suite": "warm-up", "title": "Warm-up", "prompt": "Reply with the word ready.",
     "check": {"type": "exact", "accepted": ["ready"]}}
)  # fmt: skip


def worst_cost(case: Case, price: CloudModel) -> float:
    """The most one request could cost. One token per character is a deliberate over-estimate."""
    characters = len(case.system.encode()) + len(case.prompt.encode()) + 100
    return (characters * price.input_usd + MAX_OUTPUT_TOKENS * price.output_usd) / 1_000_000


def actual_cost(connection: str, reply: Reply, price: CloudModel | None) -> float | None:
    """Provider charges for one reply. Unknown stays unknown and is never shown as zero."""
    if connection != "cloud":
        return 0.0
    if price is None or reply.input_tokens is None or reply.output_tokens is None:
        return None
    return (reply.input_tokens * price.input_usd + reply.output_tokens * price.output_usd) / 1_000_000


def to_sample(connection: str, model: str, case: Case, repeat: int, reply: Reply, cost: float | None) -> dict[str, Any]:
    if reply.status == "ok":
        verdict = score(case.check, reply.text)
        outcome, reason = ("passed" if verdict.passed else "wrong"), verdict.reason
    else:
        outcome, reason = reply.status, reply.detail
    return {
        "connection": connection, "model": model, "case_id": case.id, "repeat": repeat, "reply": reply.text,
        "outcome": outcome, "reason": reason, "total_ms": reply.total_ms, "first_token_ms": reply.first_token_ms,
        "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens, "cost_usd": cost,
    }  # fmt: skip


class Runner:
    def __init__(self, store: Store, providers: Providers, settings: Settings) -> None:
        self._store = store
        self._providers = providers
        self._prices = {price.id: price for price in settings.cloud_models}
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._cancelled: set[str] = set()
        self._closing = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="modelassay-runner", daemon=True)

    def start(self) -> None:
        self._store.mark_interrupted()
        self._thread.start()

    def close(self) -> None:
        self._closing.set()
        self._queue.put(None)
        self._thread.join(timeout=10)

    def submit(self, experiment_id: str) -> None:
        self._cancelled.discard(experiment_id)
        self._queue.put(experiment_id)

    def cancel(self, experiment_id: str) -> None:
        self._cancelled.add(experiment_id)

    def _loop(self) -> None:
        while (experiment_id := self._queue.get()) is not None and not self._closing.is_set():
            try:
                self._run(experiment_id)
            except Exception:
                log.exception("Run %s stopped unexpectedly", experiment_id)
                self._store.set_status(experiment_id, "failed", "Stopped by an unexpected error. See the app log.")

    def _stopped(self, experiment_id: str) -> bool:
        return self._closing.is_set() or experiment_id in self._cancelled

    def _run(self, experiment_id: str) -> None:
        if not self._store.claim(experiment_id):
            return
        experiment = self._store.experiment(experiment_id)
        dataset = self._store.dataset(experiment["dataset_id"], experiment["dataset_version"])
        existing = self._store.samples(experiment_id)
        done = {(row["connection"], row["model"], row["case_id"], row["repeat"]) for row in existing}
        spent: float = experiment["spent_usd"]
        for ref in experiment["models"]:
            connection, model = ref["connection"], ref["model"]
            todo = [
                (case, repeat)
                for repeat in range(1, experiment["repeats"] + 1)
                for case in dataset.cases
                if (connection, model, case.id, repeat) not in done
            ]
            if not todo:
                continue
            if connection == "replay":
                if not self._replay(experiment_id, model, dataset, todo):
                    return self._stop(experiment_id)
                continue
            if connection != "cloud":
                self._providers.ask(connection, model, WARM_UP, lambda: self._stopped(experiment_id))
            for case, repeat in todo:
                if self._stopped(experiment_id):
                    return self._stop(experiment_id)
                price = self._prices.get(model) if connection == "cloud" else None
                worst = worst_cost(case, price) if price else 0.0
                if connection == "cloud" and price is None:
                    note = f"{model} no longer has a price in your .env file. Add it back, then resume."
                    return self._store.set_status(experiment_id, "failed", note)
                if connection == "cloud" and spent + worst > experiment["budget_usd"]:
                    note = f"The next request could pass the ${experiment['budget_usd']:.2f} limit, so the run stopped."
                    return self._store.set_status(experiment_id, "budget_reached", note)
                # Reserve the worst case first. It is given back only when the real cost is known,
                # so a stop, a crash or a missing token count can never hide spending.
                if worst:
                    self._store.add_spend(experiment_id, worst)
                    spent += worst
                reply = self._providers.ask(connection, model, case, lambda: self._stopped(experiment_id))
                if reply.status == "cancelled":
                    return self._stop(experiment_id)
                cost = actual_cost(connection, reply, price)
                if worst and cost is not None:
                    self._store.add_spend(experiment_id, cost - worst)
                    spent += cost - worst
                self._store.add_samples(experiment_id, [to_sample(connection, model, case, repeat, reply, cost)])
        self._store.set_status(experiment_id, "done")

    def _stop(self, experiment_id: str) -> None:
        if self._closing.is_set():
            note = "The app closed before this run finished. Resume to complete it."
            return self._store.set_status(experiment_id, "interrupted", note)
        self._cancelled.discard(experiment_id)
        return self._store.set_status(experiment_id, "cancelled", "Stopped by you. Resume to complete it.")

    def _replay(self, experiment_id: str, model: str, dataset: Dataset, todo: list[tuple[Case, int]]) -> bool:
        """Score saved answers again, one by one, with the timings they were recorded with."""
        source = self._store.recorded_models(dataset.id, dataset.version).get(model)
        saved = {
            (row["case_id"], row["repeat"]): row
            for row in (self._store.samples(source) if source else [])
            if row["model"] == model
        }
        for case, repeat in todo:
            if self._closing.wait(0.04) or self._stopped(experiment_id):
                return False
            row = saved.get((case.id, repeat))
            if row is None:
                sample = to_sample("replay", model, case, repeat, Reply("", "error", "No recorded answer", 0), None)
            else:
                sample = rescore(row, case) | {"connection": "replay"}
            self._store.add_samples(experiment_id, [sample])
        return True


def rescore(row: dict[str, Any], case: Case) -> dict[str, Any]:
    """Work the verdict out again from the saved text instead of trusting the saved verdict."""
    if row["outcome"] not in {"passed", "wrong"}:
        return dict(row)
    verdict = score(case.check, row["reply"])
    return row | {"outcome": "passed" if verdict.passed else "wrong", "reason": verdict.reason}
