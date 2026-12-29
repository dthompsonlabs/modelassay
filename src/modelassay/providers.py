"""The only code that talks to model servers.

Addresses come from settings, never from a web request, so the app cannot be
steered into calling some other machine.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from modelassay.config import Settings
from modelassay.schemas import Case

MAX_OUTPUT_TOKENS = 2048
MAX_REPLY_CHARS = 40_000
SEED = 7
Connection = Literal["lmstudio", "ollama", "cloud"]
NAMES = {"lmstudio": "LM Studio", "ollama": "Ollama", "cloud": "Cloud provider", "replay": "Recorded answers"}


@dataclass(frozen=True)
class Reply:
    text: str
    status: Literal["ok", "cut_off", "timeout", "error", "cancelled"]
    detail: str
    total_ms: float
    first_token_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class Providers:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._client = httpx.Client(transport=transport, follow_redirects=False, trust_env=False)

    def close(self) -> None:
        self._client.close()

    def _base(self, connection: Connection) -> tuple[str, dict[str, str]]:
        if connection == "cloud":
            key = self._settings.cloud_key.get_secret_value()
            return self._settings.cloud_url, {"Authorization": f"Bearer {key}"}
        url = self._settings.lmstudio_url if connection == "lmstudio" else self._settings.ollama_url
        return url, {}

    def discover(self, connection: Connection) -> dict[str, Any]:
        """List the models a connection offers, or say plainly why it cannot."""
        name = NAMES[connection]
        base: dict[str, Any] = {"id": connection, "name": name, "local": connection != "cloud"}
        if connection == "cloud":
            if not self._settings.cloud_enabled:
                return base | {
                    "state": "off",
                    "detail": "Not set up. Local models work without it.",
                    "models": [],
                }
            models = [m.model_dump() for m in self._settings.cloud_models]
            return base | {"state": "ready", "detail": "Key loaded from your .env file.", "models": models}
        url, headers = self._base(connection)
        try:
            response = self._client.get(f"{url}/models", headers=headers, timeout=3)
            response.raise_for_status()
            found = [str(item["id"])[:200] for item in response.json()["data"]]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return base | {"state": "offline", "detail": f"{name} is not running at {url}.", "models": []}
        chat = sorted(name for name in found if "embed" not in name.lower())
        return base | {"state": "ready", "detail": url, "models": [{"id": model} for model in chat[:200]]}

    def ask(self, connection: Connection, model: str, case: Case, cancelled: Callable[[], bool]) -> Reply:
        """Send one task and time the answer from the first byte to the last."""
        url, headers = self._base(connection)
        messages = [{"role": "system", "content": case.system}] if case.system else []
        messages.append({"role": "user", "content": case.prompt})
        payload = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "seed": SEED,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        limit = self._settings.request_timeout
        started = time.perf_counter()
        parts: list[str] = []
        size = 0
        first: float | None = None
        finish: str | None = None
        usage: dict[str, Any] = {}

        def reply(status: Literal["ok", "cut_off", "timeout", "error", "cancelled"], detail: str = "") -> Reply:
            return Reply(
                text="".join(parts)[:MAX_REPLY_CHARS],
                status=status,
                detail=detail,
                total_ms=(time.perf_counter() - started) * 1000,
                first_token_ms=first,
                input_tokens=_count(usage.get("prompt_tokens")),
                output_tokens=_count(usage.get("completion_tokens")),
            )

        try:
            with self._client.stream(
                "POST", f"{url}/chat/completions", json=payload, headers=headers, timeout=limit
            ) as response:
                if response.status_code != 200:
                    return reply("error", f"The server answered with status {response.status_code}")
                for line in response.iter_lines():
                    if cancelled():
                        return reply("cancelled", "Stopped by you")
                    if time.perf_counter() - started > limit:
                        return reply("timeout", f"No complete answer within {limit:.0f} seconds")
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    event = json.loads(line[5:])
                    if event.get("error"):
                        return reply("error", "The server reported an error while answering")
                    usage = event.get("usage") or usage
                    for choice in event.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if first is None and any(delta.get(k) for k in ("content", "reasoning", "reasoning_content")):
                            first = (time.perf_counter() - started) * 1000
                        text = delta.get("content") or ""
                        size += len(text)
                        if size <= MAX_REPLY_CHARS:
                            parts.append(text)
                        finish = choice.get("finish_reason") or finish
        except httpx.TimeoutException:
            return reply("timeout", f"No complete answer within {limit:.0f} seconds")
        except httpx.HTTPError:
            return reply("error", "The connection to the model server failed")
        except (ValueError, TypeError, AttributeError):
            return reply("error", "The server sent a reply that could not be read")
        if finish == "length" or size > MAX_REPLY_CHARS:
            return reply("cut_off", f"Hit the {MAX_OUTPUT_TOKENS}-token limit before finishing")
        if finish is None:
            return reply("error", "The connection closed before the answer was complete")
        return reply("ok")


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
