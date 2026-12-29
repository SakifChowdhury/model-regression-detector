"""Lets a stopped command continue: every answer is saved at once and never asked for twice."""

import json
from collections import defaultdict, deque
from hashlib import sha256
from pathlib import Path
from typing import Any, Self

from pydantic import ValidationError

from .answers import SavedAnswer, question_key
from .llm import Message, Model, ModelError, ModelTimeout, Reply


class Journal:
    """The answers of one unfinished command, in a file that is removed once it succeeds."""

    def __init__(self, folder: Path, *command: object) -> None:
        """`command` is everything that makes this work different from other work."""
        name = sha256(json.dumps([str(part) for part in command]).encode()).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        self._path = folder / f"{name}.jsonl"
        # A queue per question: repeated runs ask the same thing again and need separate answers.
        self._waiting: dict[str, deque[SavedAnswer]] = defaultdict(deque)
        self.found = 0
        self._complete = True
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        good = []
        for line in self._path.read_bytes().splitlines():
            try:
                key, answer = json.loads(line)
                self._waiting[key].append(SavedAnswer.model_validate(answer))
            except (ValueError, TypeError, ValidationError):
                break  # the computer stopped while writing this line
            good.append(line + b"\n")
        self.found = len(good)
        self._path.write_bytes(b"".join(good))

    def __enter__(self) -> Self:
        self._file = self._path.open("a", encoding="utf-8", newline="\n")
        return self

    def __exit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        self._file.close()
        nothing_saved = self._path.stat().st_size == 0
        if nothing_saved or (exc_type is None and self._complete):
            self._path.unlink()

    def wrap(self, model: Model) -> "JournaledModel":
        return JournaledModel(model, self)

    def ask(self, model: Model, messages: list[Message], schema: dict[str, Any]) -> Reply:
        key = question_key(model.name, messages, schema)
        if self._waiting[key]:
            return self._waiting[key].popleft().give()
        try:
            answer = SavedAnswer(reply=model.complete(messages, schema))
        except ModelTimeout as exc:
            answer = SavedAnswer(timeout=str(exc))
        except ModelError:
            # Not an answer. Keep the file, so running the command again asks only for this one.
            self._complete = False
            raise
        self._file.write(json.dumps([key, answer.model_dump(exclude_none=True)]) + "\n")
        self._file.flush()
        return answer.give()


class JournaledModel:
    def __init__(self, model: Model, journal: Journal) -> None:
        self.name = model.name
        self._model = model
        self._journal = journal

    def complete(self, messages: list[Message], schema: dict[str, Any]) -> Reply:
        return self._journal.ask(self._model, messages, schema)
