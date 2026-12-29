"""Reads the settings file. Every path in it is relative to the file itself."""

from pathlib import Path

import yaml
from pydantic import Field, ValidationError

from .models import NonBlank, Strict

DEFAULT_FILE = Path("regress.yaml")


class SettingsError(Exception):
    """The settings file is missing or wrong."""


class Settings(Strict):
    prompts: Path
    dataset: Path
    runs: Path
    model: NonBlank
    judge: NonBlank
    timeout_s: float = Field(gt=0, allow_inf_nan=False)

    @property
    def database(self) -> Path:
        return self.runs / "results.db"


def load_settings(path: Path) -> Settings:
    try:
        settings = Settings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValidationError) as exc:
        raise SettingsError(f"cannot use settings file {path}: {exc}") from exc
    folder = path.parent
    return settings.model_copy(
        update={name: folder / getattr(settings, name) for name in ("prompts", "dataset", "runs")}
    )
