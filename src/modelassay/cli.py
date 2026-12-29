"""Command line: start the app, or run a test set without it."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from modelassay import __version__
from modelassay.app import STATIC, create_app
from modelassay.config import Settings
from modelassay.schemas import Dataset, ExperimentRequest
from modelassay.service import Service
from modelassay.store import Conflict, NotFound


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="modelassay", description="Test AI models on your own tasks.")
    parser.add_argument("--version", action="version", version=f"ModelAssay {__version__}")
    parser.add_argument("--port", type=int, default=4501, help="port to use (default: 4501)")
    parser.add_argument(
        "--host", default="127.0.0.1", choices=["127.0.0.1", "0.0.0.0"],  # noqa: S104  # nosec B104
        help="0.0.0.0 is for containers only; the app has no sign-in",
    )  # fmt: skip
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    parser.add_argument("--check-config", action="store_true", help="check your settings and exit")
    commands = parser.add_subparsers(dest="command", title="commands")
    run = commands.add_parser("run", help="run a test set in the terminal and exit 1 if a model misses the minimum")
    run.add_argument("--model", action="append", required=True, metavar="CONNECTION:MODEL",
                     help="for example lmstudio:openai/gpt-oss-20b or replay:openai/gpt-oss-20b")  # fmt: skip
    run.add_argument("--dataset", default="office-automation:1", metavar="ID:VERSION|FILE",
                     help="a built-in test set, or the path to your own test set file")  # fmt: skip
    run.add_argument("--repeats", type=int, default=1)
    run.add_argument("--budget", type=float, default=0, metavar="USD", help="spending limit for cloud models")
    run.add_argument("--min-pass", type=float, default=0, metavar="RATE", help="minimum pass rate from 0 to 1")
    run.add_argument("--name", default="Terminal run")
    run.add_argument("--output", type=Path, help="write the full recording to this file")
    return parser


def _run(args: argparse.Namespace, settings: Settings) -> int:
    """Run in a temporary database, so a terminal run never disturbs the open app."""
    with tempfile.TemporaryDirectory(prefix="modelassay-") as folder:
        return _run_in(args, settings.model_copy(update={"data_dir": Path(folder)}))


def _run_in(args: argparse.Namespace, settings: Settings) -> int:
    dataset_id, _, version = args.dataset.partition(":")
    own: Dataset | None = None
    try:
        if args.dataset.endswith(".json"):
            own = Dataset.model_validate_json(Path(args.dataset).read_text(encoding="utf-8"))
            dataset_id, version = own.id, str(own.version)
        models = [dict(zip(("connection", "model"), value.split(":", 1), strict=True)) for value in args.model]
        request = ExperimentRequest.model_validate(
            {"name": args.name, "dataset_id": dataset_id, "dataset_version": int(version or 1), "models": models,
             "repeats": args.repeats, "budget_usd": args.budget}
        )  # fmt: skip
    except ValueError as error:
        first = (
            error.errors()[0]["msg"] if isinstance(error, ValidationError) else "use CONNECTION:MODEL and ID:VERSION"
        )
        print(f"Could not start: {first}", file=sys.stderr)
        return 2
    except OSError:
        print(f"Could not start: {args.dataset} could not be read", file=sys.stderr)
        return 2
    service = Service(settings)
    service.start()
    try:
        if own is not None:
            service.store.add_dataset(own)
        run_id = service.start_experiment(request)
        while (report := service.report(run_id))["status"] in {"queued", "running"}:
            if sys.stderr.isatty():
                print(f"\r{report['completed']} of {report['planned']} answers", end="", file=sys.stderr, flush=True)
            time.sleep(0.5)
        print(file=sys.stderr)
        for row in report["results"]:
            typical = f"{row['p50_ms'] / 1000:.1f} s" if row["p50_ms"] is not None else "no time"
            print(f"{row['model']}: {row['passed']} of {row['total']} passed, typical answer {typical}")
        if args.output and report["status"] == "done" and report["origin"] != "replay":
            text = json.dumps(service.export_recording(run_id), indent=1, ensure_ascii=False) + "\n"
            args.output.write_text(text, encoding="utf-8", newline="\n")
        if report["status"] != "done":
            print(report["note"], file=sys.stderr)
            return 1
        return int(any((row["pass_rate"] or 0) < args.min_pass for row in report["results"]))
    except (Conflict, NotFound) as error:
        print(f"Could not start: {error}", file=sys.stderr)
        return 2
    finally:
        service.close()


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    try:
        settings = Settings()
    except ValidationError as error:
        # Name the setting and the problem, but never print the value: it may be a key.
        for item in error.errors(include_input=False, include_url=False):
            print(f"Setting MODELASSAY_{str(item['loc'][0]).upper()}: {item['msg']}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.check_config:
        print(json.dumps({"data_dir": str(Path(settings.data_dir)), "cloud": settings.cloud_enabled}))
        return
    if args.command == "run":
        raise SystemExit(_run(args, settings))
    url = f"http://127.0.0.1:{args.port}"
    if _port_in_use(args.port):
        print(f"Port {args.port} is in use. ModelAssay may already be open at {url}", file=sys.stderr)
        raise SystemExit(1)
    if not (STATIC / "index.html").is_file():
        print("The interface has not been built. Run: pnpm --dir web build", file=sys.stderr)
        raise SystemExit(1)
    print(f"ModelAssay {__version__} is running at {url}\nPress Ctrl+C to stop.")
    if not args.no_browser:
        timer = threading.Timer(1.2, webbrowser.open, [url])
        timer.daemon = True
        timer.start()
    uvicorn.run(create_app(settings), host=args.host, port=args.port, log_level="warning", server_header=False)
