"""The golden dataset: trusted emails with the right answers."""

import json
import os
import re
from collections import Counter
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import Field, ValidationError, model_validator

from .models import Category, Email, NonBlank, Strict, fingerprint

MIN_CASES = 50
MAX_CASES = 100
MIN_PER_CATEGORY = 8
MIN_PER_TRAIT = 3


class GoldenError(Exception):
    """The dataset file is missing or wrong."""


class EmptyEmail(Exception):
    """An email in an import file has no text."""


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class Trait(StrEnum):
    """What makes a case tricky."""

    TWO_CATEGORIES = "two_categories"
    VERY_SHORT = "very_short"
    TYPOS = "typos"
    MIXED_LANGUAGES = "mixed_languages"
    SARCASM = "sarcasm"


class Case(Strict):
    """One email. The answer fields may be empty until someone fills them in."""

    id: str = Field(pattern=r"^[a-z]+\d{3,}$")
    email: Email
    category: Category | None = None
    summary: NonBlank | None = None
    difficulty: Difficulty | None = None
    traits: list[Trait] = Field(default_factory=list)
    why: NonBlank | None = None
    checked_by_person: bool = False

    @property
    def has_answer(self) -> bool:
        return self.category is not None and self.summary is not None

    @property
    def answer_hash(self) -> str:
        """Changes when the email or its right answer changes, but not when notes do."""
        return fingerprint(self, include={"email", "category", "summary"})

    @model_validator(mode="after")
    def _checked_means_complete(self) -> Self:
        if self.checked_by_person and None in (
            self.category,
            self.summary,
            self.difficulty,
            self.why,
        ):
            raise ValueError("a checked case needs a category, summary, difficulty and why")
        return self


class Dataset(Strict):
    cases: list[Case]

    @model_validator(mode="after")
    def _no_repeats(self) -> Self:
        for label, values in (
            ("ID", [c.id for c in self.cases]),
            ("email", [_same_email_key(c.email) for c in self.cases]),
        ):
            repeated = [value for value, count in Counter(values).items() if count > 1]
            if repeated:
                raise ValueError(f"the same {label} appears twice: {repeated[0]!r}")
        return self

    @property
    def usable(self) -> list[Case]:
        """The cases that have a right answer to score against."""
        return [c for c in self.cases if c.has_answer]

    def contains(self, email: Email) -> bool:
        return _same_email_key(email) in {_same_email_key(c.email) for c in self.cases}

    def next_id(self) -> str:
        numbers = [int(re.sub(r"\D", "", c.id)) for c in self.cases]
        return f"case{max(numbers, default=0) + 1:03}"

    def with_case(self, case: Case) -> "Dataset":
        """A copy with this case added, or replaced if its ID is already there."""
        if case.id in {c.id for c in self.cases}:
            return Dataset(cases=[case if c.id == case.id else c for c in self.cases])
        return Dataset(cases=[*self.cases, case])


def _same_email_key(email: Email) -> str:
    return " ".join(f"{email.subject} {email.body}".lower().split())


def load_dataset(path: Path) -> Dataset:
    try:
        return Dataset.model_validate_json(path.read_bytes())
    except OSError as exc:
        raise GoldenError(f"cannot read {path}: {exc.strerror}") from exc
    except ValidationError as exc:
        raise GoldenError(f"{path} is not a valid dataset: {exc}") from exc


def save_dataset(dataset: Dataset, path: Path) -> None:
    """Write to a second file, then swap, so a crash can't destroy the owner's work."""
    temporary = path.with_suffix(".tmp")
    text = json.dumps(dataset.model_dump(mode="json"), indent=2, ensure_ascii=False)
    temporary.write_text(text + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def split_emails(text: str) -> list[Email]:
    """Read many emails from one text file, separated by lines holding only '---'."""
    parts = re.split(r"^---[ \t]*$", text, flags=re.MULTILINE)
    emails = []
    for number, part in enumerate((p for p in parts if p.strip()), 1):
        try:
            emails.append(parse_email(part))
        except ValidationError as exc:
            first_line = part.strip().splitlines()[0]
            raise EmptyEmail(f"email {number} ({first_line}) has a subject but no text") from exc
    return emails


def parse_email(text: str) -> Email:
    """Read an email whose first line may be 'Subject: ...'."""
    first, _, rest = text.lstrip().partition("\n")
    if first.lower().startswith("subject:"):
        return Email(subject=first[len("subject:") :].strip(), body=rest)
    return Email(body=text)


def missing_kinds(dataset: Dataset) -> tuple[dict[Category, int], dict[Trait, int]]:
    """How many more checked cases each category and each tricky kind needs."""
    checked = [c for c in dataset.cases if c.checked_by_person]
    by_category = Counter(c.category for c in checked)
    by_trait = Counter(t for c in checked for t in set(c.traits))
    return (
        {
            c: MIN_PER_CATEGORY - by_category[c]
            for c in Category
            if by_category[c] < MIN_PER_CATEGORY
        },
        {t: MIN_PER_TRAIT - by_trait[t] for t in Trait if by_trait[t] < MIN_PER_TRAIT},
    )


def gaps(dataset: Dataset) -> list[str]:
    """What is still missing, counting only cases a person has checked."""
    checked = [c for c in dataset.cases if c.checked_by_person]
    missing = []
    if len(checked) < MIN_CASES:
        missing.append(f"{MIN_CASES - len(checked)} more checked cases (at least {MIN_CASES})")
    categories, traits = missing_kinds(dataset)
    missing += [f"{short} more {category} cases" for category, short in categories.items()]
    missing += [f"{short} more with {t.replace('_', ' ')}" for t, short in traits.items()]
    if not any(c.difficulty is Difficulty.HARD for c in checked):
        missing.append("some hard cases")
    return missing
