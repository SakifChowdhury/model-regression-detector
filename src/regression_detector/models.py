"""The typed data that moves between the parts of the system."""

import hashlib
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def fingerprint(item: BaseModel, include: set[str]) -> str:
    """A short code that changes when any of these fields changes."""
    text = item.model_dump_json(include=include)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


class Category(StrEnum):
    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    GENERAL = "general"


class Email(Strict):
    subject: str = ""
    body: NonBlank


class Answer(Strict):
    """What the model must reply with."""

    category: Category
    summary: NonBlank


class Status(StrEnum):
    OK = "ok"
    BAD_OUTPUT = "bad_output"  # the model replied, but not in the agreed shape
    TIMEOUT = "timeout"
    MODEL_ERROR = "model_error"  # no usable reply: not running, model missing, and so on


class Result(Strict):
    """One attempt at classifying one email. Failures are recorded here, never raised."""

    prompt_id: str
    model: str
    status: Status
    answer: Answer | None = None
    error: str | None = None
    raw_output: str | None = None
    latency_ms: float
    # None means the model did not report it, which is different from zero.
    input_tokens: int | None = None
    output_tokens: int | None = None

    @model_validator(mode="after")
    def _status_matches_contents(self) -> Self:
        ok = self.status is Status.OK
        if ok != (self.answer is not None) or ok != (self.error is None):
            raise ValueError("an ok result needs an answer; any other needs an error")
        return self
