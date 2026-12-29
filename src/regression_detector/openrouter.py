"""Free online models through OpenRouter."""

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from .llm import Message, ModelError, ModelSettingError, ModelTimeout, ModelUnavailable, Reply

URL = "https://openrouter.ai/api/v1/chat/completions"
KEY_NAME = "OPENROUTER_API_KEY"
SECONDS_BETWEEN = 3.1  # free models allow 20 requests a minute
RETRY_WAITS = (5, 15, 45)
LONGEST_WAIT = 90  # a longer wait means the daily limit, so stop and continue another time


def read_key(env_file: Path = Path(".env")) -> str:
    """The key from the environment or the .env file. Never print what this returns."""
    if key := os.environ.get(KEY_NAME, "").strip():
        return key
    try:
        lines = env_file.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = []
    for line in lines:
        name, _, value = line.partition("=")
        if name.strip() == KEY_NAME and (key := value.strip().strip("\"'")):
            return key
    raise ModelUnavailable(f"no OpenRouter key: put {KEY_NAME}=... in the .env file")


class _Refused(Exception):
    """OpenRouter answered with an error."""

    def __init__(self, code: int, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.wait = wait  # seconds until it is worth trying again, if OpenRouter said so


class OpenRouterModel:
    _next_request = 0.0  # shared, because the tested model and the judge use the same account

    def __init__(
        self,
        model: str,
        timeout_s: float,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        get_key: Callable[[], str] = read_key,
    ) -> None:
        if not model.endswith(":free") or model == ":free":
            raise ModelSettingError(
                f"'{model}' may cost money: only names ending in :free are used"
            )
        self.name = f"openrouter:{model}"
        self._model = model
        self._timeout_s = timeout_s
        self._sleep = sleep
        # Read on first use, so replaying saved answers needs no key.
        self._get_key = get_key
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        key = self._get_key()
        payload = {
            "model": self._model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": 1000,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
            # Fail clearly instead of quietly ignoring the settings above.
            "provider": {"require_parameters": True},
        }
        for wait in (*RETRY_WAITS, None):  # None: this is the last try
            try:
                return self._ask(payload, key)
            except httpx.TimeoutException as exc:
                if wait is None:
                    raise ModelTimeout(f"no reply within {self._timeout_s:g} seconds") from exc
            except httpx.HTTPError as exc:
                if wait is None:
                    problem = f"could not reach OpenRouter: {type(exc).__name__}"
                    raise ModelUnavailable(problem) from exc
            except _Refused as exc:
                wait = self._wait_or_stop(exc, wait, key)
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _wait_or_stop(self, refused: _Refused, wait: float | None, key: str) -> float:
        message = f"OpenRouter error {refused.code}: {refused}".replace(key, "***")
        if refused.code in (401, 402):
            raise ModelUnavailable(message)
        if refused.code == 429:
            if refused.wait is not None and refused.wait > LONGEST_WAIT:
                again = datetime.fromtimestamp(time.time() + refused.wait, UTC)
                raise ModelUnavailable(f"{message} (limit resets {again:%Y-%m-%d %H:%M} UTC)")
            if wait is None:
                raise ModelUnavailable(message)
            return max(wait, refused.wait or 0)
        if refused.code in (408, 500, 502, 503, 504) and wait is not None:
            return wait
        raise ModelError(message)

    def _ask(self, payload: dict[str, Any], key: str) -> Reply:
        cls = OpenRouterModel
        if (early := cls._next_request - time.monotonic()) > 0:
            self._sleep(early)
        cls._next_request = time.monotonic() + SECONDS_BETWEEN

        start = time.perf_counter()
        response = self._client.post(URL, json=payload, headers={"Authorization": f"Bearer {key}"})
        latency_ms = (time.perf_counter() - start) * 1000
        try:
            data = response.json()
        except ValueError:
            data = None
        self._raise_if_refused(response, data)
        try:
            usage = data.get("usage") or {}
            return Reply(
                # Empty when the model used up its tokens. That is a bad answer, not a missing one:
                # asking again would only give the same.
                text=data["choices"][0]["message"]["content"] or "",
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                latency_ms=latency_ms,
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            problem = f"OpenRouter sent a reply that could not be read: {type(exc).__name__}"
            raise ModelError(problem) from exc

    @staticmethod
    def _raise_if_refused(response: httpx.Response, data: Any) -> None:
        """An error can also arrive inside a reply with status 200, at the top or on the choice."""
        error = None
        if isinstance(data, dict):
            error = data.get("error")
            choices = data.get("choices")
            if not error and isinstance(choices, list) and choices and isinstance(choices[0], dict):
                error = choices[0].get("error")
        if response.status_code == 200 and not error:
            return
        details = error if isinstance(error, dict) else {}
        code = details.get("code") if response.status_code == 200 else response.status_code
        message = str(details.get("message") or "no details")[:300]
        raise _Refused(code if isinstance(code, int) else 502, message, _wait(response.headers))


def _wait(headers: httpx.Headers) -> float | None:
    try:
        if "Retry-After" in headers:  # in seconds
            return max(0.0, float(headers["Retry-After"]))
        if "X-RateLimit-Reset" in headers:  # a moment, in milliseconds since 1970
            return max(0.0, float(headers["X-RateLimit-Reset"]) / 1000 - time.time())
    except ValueError:
        pass
    return None
