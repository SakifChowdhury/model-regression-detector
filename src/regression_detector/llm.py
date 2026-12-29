"""The one doorway to a language model, with a real version and a fake one."""

import re
from collections.abc import Callable
from typing import Any, Literal, Protocol, TypedDict

from pydantic import BaseModel

DEFAULT_TIMEOUT_S = 120.0

FAKE_ANSWER = '{"category": "general", "summary": "Fixed answer from the fake model."}'


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class Reply(BaseModel):
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float | None = None  # set when the time around the call would be misleading


class ModelError(Exception):
    """The model gave no usable reply."""


class ModelTimeout(ModelError):
    """The model took too long."""


class ModelUnavailable(ModelError):
    """Asking again now is pointless: a daily limit, no key or no internet. Stop, continue later."""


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


def make_model(spec: str, timeout_s: float = DEFAULT_TIMEOUT_S) -> Model:
    """Turn a setting such as 'fake' or 'openrouter:<name>:free' into a model."""
    kind, _, name = spec.partition(":")
    if spec == "fake":
        return FakeModel()
    if kind == "openrouter":
        from .openrouter import OpenRouterModel

        return OpenRouterModel(name, timeout_s)
    if kind == "wordmatch" and re.fullmatch(r"\d{0,2}", name):
        from .wordmatch import WordMatch

        return WordMatch(int(name or 0))
    raise ModelSettingError(
        f"unknown model '{spec}': use 'fake', 'wordmatch' or 'openrouter:<name>:free'"
    )
