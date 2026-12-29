"""Reads the settings file. Every path in it is relative to the file itself."""

from pathlib import Path
from typing import Self

import yaml
from pydantic import Field, ValidationError, model_validator

from .models import NonBlank, Strict

DEFAULT_FILE = Path("regress.yaml")
_PATHS = ("prompts", "dataset", "runs", "answers")


class SettingsError(Exception):
    """The settings file is missing or wrong."""


class Settings(Strict):
    prompts: Path
    dataset: Path
    runs: Path
    answers: Path
    model: NonBlank
    judge: NonBlank
    timeout_s: float = Field(gt=0, allow_inf_nan=False)

    baseline_prompt: NonBlank
    baseline_model: NonBlank
    warn_drop: float = Field(ge=0, le=100)
    critical_drop: float = Field(ge=0, le=100)
    drift_runs: int = Field(ge=2)
    drift_limit: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _critical_is_worse_than_warn(self) -> Self:
        if self.critical_drop < self.warn_drop:
            raise ValueError("critical_drop must not be below warn_drop")
        return self

    @property
    def database(self) -> Path:
        return self.runs / "results.db"

    @property
    def unfinished(self) -> Path:
        """Answers of commands that were stopped before the end."""
        return self.runs / "unfinished"


def load_settings(path: Path) -> Settings:
    try:
        settings = Settings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise SettingsError(f"cannot use settings file {path}: {exc}") from exc
    folder = path.parent
    return settings.model_copy(update={name: folder / getattr(settings, name) for name in _PATHS})
