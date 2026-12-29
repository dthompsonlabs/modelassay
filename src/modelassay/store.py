"""SQLite storage. All values are bound parameters, never built into the SQL text."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from modelassay.schemas import Dataset, ExperimentRequest, PolicyRequest

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT NOT NULL, version INTEGER NOT NULL, document TEXT NOT NULL, sha256 TEXT NOT NULL,
  builtin INTEGER NOT NULL, added_at TEXT NOT NULL, PRIMARY KEY (id, version)
);
CREATE TABLE IF NOT EXISTS experiments (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, dataset_id TEXT NOT NULL, dataset_version INTEGER NOT NULL,
  repeats INTEGER NOT NULL, models TEXT NOT NULL, budget_usd REAL NOT NULL, status TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('measured', 'recorded', 'replay')),
  spent_usd REAL NOT NULL DEFAULT 0, hardware TEXT NOT NULL, settings TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, finished_at TEXT,
  FOREIGN KEY (dataset_id, dataset_version) REFERENCES datasets (id, version)
);
CREATE TABLE IF NOT EXISTS samples (
  experiment_id TEXT NOT NULL REFERENCES experiments (id) ON DELETE CASCADE,
  connection TEXT NOT NULL, model TEXT NOT NULL, case_id TEXT NOT NULL, repeat INTEGER NOT NULL,
  reply TEXT NOT NULL, outcome TEXT NOT NULL, reason TEXT NOT NULL, total_ms REAL NOT NULL,
  first_token_ms REAL, input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
  PRIMARY KEY (experiment_id, connection, model, case_id, repeat)
);
CREATE TABLE IF NOT EXISTS policies (
  version INTEGER PRIMARY KEY AUTOINCREMENT,
  experiment_id TEXT NOT NULL REFERENCES experiments (id) ON DELETE CASCADE,
  min_pass_rate REAL NOT NULL, max_p95_ms REAL, local_only INTEGER NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS route_tests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, policy_version INTEGER NOT NULL,
  case_id TEXT NOT NULL, result TEXT NOT NULL
);
"""

SAMPLE_COLUMNS = (
    "connection", "model", "case_id", "repeat", "reply", "outcome", "reason",
    "total_ms", "first_token_ms", "input_tokens", "output_tokens", "cost_usd",
)  # fmt: skip


class NotFound(Exception):
    """The requested record does not exist."""


class Conflict(Exception):
    """The request is valid but clashes with what is stored."""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    # Datasets

    def add_dataset(self, dataset: Dataset, *, builtin: bool = False) -> bool:
        """Save a dataset version. Versions never change, so different content is refused."""
        document = dataset.model_dump_json()
        digest = hashlib.sha256(document.encode()).hexdigest()
        with self._connect() as db:
            row = db.execute(
                "SELECT sha256 FROM datasets WHERE id = ? AND version = ?", (dataset.id, dataset.version)
            ).fetchone()
            if row:
                if row["sha256"] == digest:
                    return False
                raise Conflict(
                    f"Version {dataset.version} of {dataset.id} already exists with different content. "
                    "Raise the version number and import it again."
                )
            db.execute(
                "INSERT INTO datasets VALUES (?, ?, ?, ?, ?, ?)",
                (dataset.id, dataset.version, document, digest, int(builtin), now()),
            )
        return True

    def datasets(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM datasets ORDER BY builtin DESC, id, version DESC").fetchall()
        result = []
        for row in rows:
            document = json.loads(row["document"])
            result.append(
                {key: document[key] for key in ("id", "name", "version", "description", "suites")}
                | {
                    "case_count": len(document["cases"]),
                    "sha256": row["sha256"],
                    "builtin": bool(row["builtin"]),
                }
            )
        return result

    def dataset(self, dataset_id: str, version: int) -> Dataset:
        with self._connect() as db:
            row = db.execute(
                "SELECT document FROM datasets WHERE id = ? AND version = ?", (dataset_id, version)
            ).fetchone()
        if not row:
            raise NotFound("That test set does not exist")
        return Dataset.model_validate_json(row["document"])

    # Experiments

    def create_experiment(
        self,
        request: ExperimentRequest,
        *,
        origin: str,
        hardware: str,
        settings: dict[str, Any],
        status: str = "queued",
        created_at: str | None = None,
        samples: list[dict[str, Any]] | None = None,
    ) -> str:
        experiment_id = uuid.uuid4().hex
        created = created_at or now()
        with self._connect() as db:
            db.execute(
                "INSERT INTO experiments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, '', ?, ?)",
                (
                    experiment_id, request.name, request.dataset_id, request.dataset_version, request.repeats,
                    json.dumps([model.model_dump() for model in request.models]), request.budget_usd, status,
                    origin, hardware, json.dumps(settings), created, created if status == "done" else None,
                ),
            )  # fmt: skip
            _insert_samples(db, experiment_id, samples or [])
        return experiment_id

    def add_spend(self, experiment_id: str, change: float) -> None:
        with self._connect() as db:
            db.execute("UPDATE experiments SET spent_usd = spent_usd + ? WHERE id = ?", (change, experiment_id))

    def experiments(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM experiments ORDER BY created_at DESC, rowid DESC").fetchall()
        return [_experiment(row) for row in rows]

    def experiment(self, experiment_id: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("SELECT * FROM experiments WHERE id = ?", (experiment_id,)).fetchone()
        if not row:
            raise NotFound("That run does not exist")
        return _experiment(row)

    def set_status(self, experiment_id: str, status: str, note: str = "") -> None:
        finished = now() if status not in {"queued", "running"} else None
        with self._connect() as db:
            db.execute(
                "UPDATE experiments SET status = ?, note = ?, finished_at = ? WHERE id = ?",
                (status, note, finished, experiment_id),
            )

    def claim(self, experiment_id: str) -> bool:
        """Move one run from queued to running. Only one worker can win."""
        with self._connect() as db:
            changed = db.execute(
                "UPDATE experiments SET status = 'running' WHERE id = ? AND status = 'queued'",
                (experiment_id,),
            )
            return changed.rowcount == 1

    def cancel_queued(self, experiment_id: str) -> bool:
        with self._connect() as db:
            changed = db.execute(
                "UPDATE experiments SET status = 'cancelled', finished_at = ?, "
                "note = 'Stopped by you. Resume to complete it.' WHERE id = ? AND status = 'queued'",
                (now(), experiment_id),
            )
            return changed.rowcount == 1

    def mark_interrupted(self) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE experiments SET status = 'interrupted', finished_at = ?, "
                "note = 'The app closed before this run finished. Resume to complete it.' "
                "WHERE status IN ('queued', 'running')",
                (now(),),
            )

    def delete_experiment(self, experiment_id: str) -> None:
        if self.experiment(experiment_id)["status"] in {"queued", "running"}:
            raise Conflict("Stop this run before you delete it")
        policy = self.policy()
        if policy and policy["experiment_id"] == experiment_id:
            raise Conflict("Your routing rules use this run. Base them on another run first, then delete this one.")
        with self._connect() as db:
            db.execute("DELETE FROM experiments WHERE id = ?", (experiment_id,))

    # Samples

    def add_samples(self, experiment_id: str, rows: list[dict[str, Any]]) -> None:
        with self._connect() as db:
            _insert_samples(db, experiment_id, rows)

    def samples(self, experiment_id: str) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM samples WHERE experiment_id = ? ORDER BY rowid", (experiment_id,)
            ).fetchall()
        return [{column: row[column] for column in SAMPLE_COLUMNS} for row in rows]

    def recorded_models(self, dataset_id: str, version: int) -> dict[str, str]:
        """Map each recorded model to the newest recording that holds its answers."""
        found: dict[str, str] = {}
        for item in self.experiments():
            if (item["origin"], item["dataset_id"], item["dataset_version"]) == (
                "recorded",
                dataset_id,
                version,
            ):
                for ref in item["models"]:
                    found.setdefault(ref["model"], item["id"])
        return found

    # Routing

    def add_policy(self, policy: PolicyRequest) -> int:
        self.experiment(policy.experiment_id)
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO policies (experiment_id, min_pass_rate, max_p95_ms, local_only, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    policy.experiment_id,
                    policy.min_pass_rate,
                    policy.max_p95_ms,
                    int(policy.local_only),
                    now(),
                ),
            )
            return int(cursor.lastrowid or 0)

    def policy(self) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM policies ORDER BY version DESC LIMIT 1").fetchone()
        return dict(row) | {"local_only": bool(row["local_only"])} if row else None

    def add_route_test(self, policy_version: int, case_id: str, result: dict[str, Any]) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO route_tests (created_at, policy_version, case_id, result) VALUES (?, ?, ?, ?)",
                (now(), policy_version, case_id, json.dumps(result)),
            )

    def route_tests(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM route_tests ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) | {"result": json.loads(row["result"])} for row in rows]


def _insert_samples(db: sqlite3.Connection, experiment_id: str, rows: list[dict[str, Any]]) -> None:
    values = [(experiment_id, *(row[column] for column in SAMPLE_COLUMNS)) for row in rows]
    db.executemany("INSERT OR IGNORE INTO samples VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values)


def _experiment(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row) | {"models": json.loads(row["models"]), "settings": json.loads(row["settings"])}
