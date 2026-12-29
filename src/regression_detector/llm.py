"""The one doorway to a language model, with a real version and a fake one."""

import os
import re
from collections.abc import Callable
from typing import Any, Literal, Protocol, TypedDict

import httpx
from pydantic import BaseModel

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT_S = 120.0

FAKE_ANSWER = '{"category": "general", "summary": "Fixed answer from the fake model."}'


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class Reply(BaseModel):
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ModelError(Exception):
    """The model gave no usable reply."""


class ModelTimeout(ModelError):
    """The model took too long."""


class ModelSettingError(ValueError):
    """The model setting makes no sense."""


class Model(Protocol):
    name: str

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        """Return the model's reply, or raise ModelError."""
        ...


class FakeModel:
    """Returns a fixed reply. Pass a function to vary it by input or to raise an error."""

    name = "fake"

    def __init__(self, reply: str | Callable[[list[Message]], str] = FAKE_ANSWER) -> None:
        self._reply = reply

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        return Reply(text=self._reply if isinstance(self._reply, str) else self._reply(messages))


class OllamaModel:
    def __init__(
        self,
        model: str,
        base_url: str = DEFAULT_OLLAMA_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = f"ollama:{model}"
        self._model = model
        self._timeout_s = timeout_s
        # trust_env=False: a proxy set on this PC must not catch calls to the local model.
        self._client = httpx.Client(
            base_url=base_url, timeout=timeout_s, transport=transport, trust_env=False
        )

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        payload = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "format": schema,
            # Fixed settings, so that a changed answer comes from a changed prompt or model.
            "options": {"temperature": 0, "seed": 0, "num_ctx": 4096, "num_predict": 256},
        }
        try:
            response = self._client.post("/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
            return Reply(
                text=data["message"]["content"],
                input_tokens=data.get("prompt_eval_count"),
                output_tokens=data.get("eval_count"),
            )
        except httpx.TimeoutException as exc:
            raise ModelTimeout(f"no reply within {self._timeout_s:g} seconds") from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300]
            raise ModelError(f"Ollama returned {exc.response.status_code}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise ModelError(f"could not reach Ollama: {exc}") from exc
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ModelError(f"Ollama sent a reply that could not be read: {exc!r}") from exc


def _is_web_address(url: str) -> bool:
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.host)


def make_model(spec: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Model:
    """Turn a setting such as 'fake' or 'ollama:llama3.2:3b' into a model."""
    kind, _, name = spec.partition(":")
    if spec == "fake":
        return FakeModel()
    if kind == "ollama" and name:
        url = os.environ.get("REGRESS_OLLAMA_URL", DEFAULT_OLLAMA_URL)
        if not _is_web_address(url):
            raise ModelSettingError(
                f"REGRESS_OLLAMA_URL must look like {DEFAULT_OLLAMA_URL}, got '{url}'"
            )
        return OllamaModel(name, base_url=url, timeout_s=timeout_s)
    if kind == "wordmatch" and re.fullmatch(r"\d{0,2}", name):
        from .wordmatch import WordMatch

        return WordMatch(int(name or 0))
    raise ModelSettingError(
        f"unknown model '{spec}': use 'ollama:<model name>', 'wordmatch' or 'fake'"
    )
