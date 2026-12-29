"""Saves a model's answers to a file and replays them where there is no model, as on GitHub."""

import json
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from .llm import Message, Model, ModelError, ModelTimeout, Reply
from .models import Strict


class SavedAnswer(Strict):
    """Either a reply or a timeout. A timeout is a result too, so it is replayed as one."""

    reply: Reply | None = None
    timeout: str | None = None

    def give(self) -> Reply:
        if self.reply is None:
            raise ModelTimeout(self.timeout or "timeout")
        return self.reply


_FILE = TypeAdapter(dict[str, SavedAnswer])


def question_key(model_name: str, messages: list[Message], schema: dict[str, Any]) -> str:
    """Any change to the model, prompt or email gives a new key, so old answers can't be reused."""
    question = json.dumps([model_name, messages, schema], sort_keys=True)
    return sha256(question.encode()).hexdigest()[:24]


class RecordingModel:
    """Asks the real model and remembers what it said."""

    def __init__(self, model: Model, saved: dict[str, SavedAnswer]) -> None:
        self.name = model.name
        self._model = model
        self._saved = saved

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        key = question_key(self.name, messages, schema)
        try:
            reply = self._model.complete(messages, schema)
        except ModelTimeout as exc:
            self._saved[key] = SavedAnswer(timeout=str(exc))
            raise
        self._saved[key] = SavedAnswer(reply=reply)
        return reply


class ReplayModel:
    """Gives the saved answers under the real model's name."""

    def __init__(self, model_name: str, saved: dict[str, SavedAnswer]) -> None:
        self.name = model_name
        self._saved = saved

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        found = self._saved.get(question_key(self.name, messages, schema))
        if found is None:
            raise ModelError("no saved answer; run the check with --record on a PC with the model")
        return found.give()


def load_answers(path: Path) -> dict[str, SavedAnswer]:
    try:
        return _FILE.validate_python(json.loads(path.read_bytes()))
    except OSError as exc:
        raise ModelError(f"cannot read the saved answers in {path}: {exc.strerror}") from exc
    except (ValueError, ValidationError) as exc:
        raise ModelError(f"{path} does not hold saved answers: {exc}") from exc


def save_answers(saved: dict[str, SavedAnswer], path: Path) -> None:
    data = _FILE.dump_python(saved, mode="json", exclude_none=True)
    text = json.dumps(data, indent=1, sort_keys=True)  # plain ASCII, safe for any reply
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
