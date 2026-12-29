"""Loads prompt versions from YAML files."""

import re
from datetime import date
from pathlib import Path

import yaml
from pydantic import ValidationError

from .models import Answer, Email, NonBlank, Strict, fingerprint

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class PromptError(Exception):
    """A prompt version is missing or its file is wrong."""


class Example(Strict):
    email: Email
    answer: Answer


class Prompt(Strict):
    id: str
    date: date
    description: str = ""
    system: NonBlank
    examples: list[Example]

    @property
    def content_hash(self) -> str:
        """Changes when what the model sees changes, even if the ID stays the same."""
        return fingerprint(self, include={"system", "examples"})


def list_prompt_ids(folder: Path) -> list[str]:
    return sorted(path.stem for path in folder.glob("*.yaml"))


def load_prompt(prompt_id: str, folder: Path) -> Prompt:
    # The ID becomes a file name, so it must not be able to point outside the folder.
    if not _ID.fullmatch(prompt_id):
        raise PromptError(f"'{prompt_id}' is not a valid prompt ID")
    path = folder / f"{prompt_id}.yaml"
    if not path.is_file():
        known = ", ".join(list_prompt_ids(folder)) or "none"
        raise PromptError(f"no prompt '{prompt_id}' in {folder} (available: {known})")
    try:
        prompt = Prompt.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise PromptError(f"{path} is not a valid prompt file: {exc}") from exc
    if prompt.id != prompt_id:
        raise PromptError(f"{path} says its ID is '{prompt.id}'; it must match the file name")
    return prompt
