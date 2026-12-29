from __future__ import annotations

import json
from importlib import resources
from pathlib import Path

import pytest
from pydantic import ValidationError

from modelassay import cli
from modelassay.config import Settings
from modelassay.schemas import Dataset, Recording
from modelassay.scoring import score

DATA = resources.files("modelassay") / "data"


@pytest.mark.parametrize("url", ["http://192.168.1.5:1234/v1", "http://127.0.0.1.evil.example", "file:///etc/passwd"])
def test_local_servers_must_be_on_this_machine(url: str) -> None:
    with pytest.raises(ValidationError, match="loopback"):
        Settings(_env_file=None, lmstudio_url=url)


def test_cloud_needs_https_a_key_and_a_price() -> None:
    with pytest.raises(ValidationError, match="https"):
        Settings(_env_file=None, cloud_url="http://cloud.example")
    assert not Settings(_env_file=None, cloud_url="https://cloud.example", cloud_key="k").cloud_enabled


def test_the_key_is_hidden_when_settings_are_printed() -> None:
    assert "hunter2" not in repr(Settings(_env_file=None, cloud_key="hunter2"))


def test_bad_settings_name_the_problem_without_the_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MODELASSAY_CLOUD_URL", "http://user:hunter2@cloud.example")
    with pytest.raises(SystemExit) as stop:
        cli.main(["--check-config"])
    output = capsys.readouterr().err
    assert stop.value.code == 2
    assert "MODELASSAY_CLOUD_URL" in output
    assert "hunter2" not in output


def test_the_built_in_set_has_forty_cases_and_its_own_answers_pass() -> None:
    dataset = Dataset.model_validate_json((DATA / "office-automation-v1.json").read_text(encoding="utf-8"))
    assert len(dataset.cases) == 40
    for case in dataset.cases:
        ideal = case.check.accepted[0] if case.check.type == "exact" else json.dumps(case.check.expected)
        assert score(case.check, ideal).passed, case.id


def test_shipped_recordings_still_get_the_same_verdicts() -> None:
    """The regression gate: a scoring change that moves any published result fails here."""
    dataset = Dataset.model_validate_json((DATA / "office-automation-v1.json").read_text(encoding="utf-8"))
    checks = {case.id: case.check for case in dataset.cases}
    recordings = [item for item in DATA.iterdir() if item.name.startswith("recording-")]
    assert recordings
    for item in recordings:
        for sample in Recording.model_validate_json(item.read_text(encoding="utf-8")).samples:
            if sample.outcome in {"passed", "wrong"}:
                assert score(checks[sample.case_id], sample.reply).passed == (sample.outcome == "passed"), sample


def test_terminal_run_uses_the_minimum_as_its_exit_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MODELASSAY_DATA_DIR", str(tmp_path / "untouched"))
    recording = next(item for item in DATA.iterdir() if item.name.startswith("recording-"))
    model = Recording.model_validate_json(recording.read_text(encoding="utf-8")).samples[0].model
    command = ["run", "--model", f"replay:{model}", "--min-pass"]
    with pytest.raises(SystemExit) as passed:
        cli.main([*command, "0.1"])
    assert passed.value.code == 0
    with pytest.raises(SystemExit) as failed:
        cli.main([*command, "1.0"])
    assert failed.value.code == 1
    assert "of 40 passed" in capsys.readouterr().out
    assert not (tmp_path / "untouched").exists()


@pytest.mark.parametrize("extra", [["--model", "nocolon"], ["--model", "lmstudio:x", "--dataset", "missing.json"]])
def test_terminal_run_explains_bad_input(extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(["run", *extra])
    assert stop.value.code == 2
    assert "Could not start" in capsys.readouterr().err
