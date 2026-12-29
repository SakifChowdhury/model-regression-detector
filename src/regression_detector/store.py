"""Keeps every run and every answer in one SQLite file."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from .models import Strict
from .scoring import ScoredCase


class StoreError(Exception):
    """The results database can't be used, or doesn't hold what was asked for."""


class RunInfo(Strict):
    """What was tested."""

    prompt_id: str
    prompt_hash: str
    model: str
    judge: str
    dataset: str
    dataset_hash: str
    checked_cases: int


class Run(RunInfo):
    id: int
    started_at: datetime
    finished_at: datetime | None
    verdict: str | None  # from its latest comparison; empty if it was never compared

    def repeats(self, other: "Run") -> bool:
        """True when both runs tested exactly the same thing."""
        return (self.prompt_hash, self.model, self.dataset_hash) == (
            other.prompt_hash,
            other.model,
            other.dataset_hash,
        )


_RUN_COLUMNS = list(RunInfo.model_fields)
_CASE_COLUMNS = list(ScoredCase.model_fields)

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    verdict TEXT,
    {", ".join(f"{c} NOT NULL" for c in _RUN_COLUMNS)}
);
CREATE TABLE IF NOT EXISTS results (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    {", ".join(_CASE_COLUMNS)},
    PRIMARY KEY (run_id, case_id)
);
CREATE TABLE IF NOT EXISTS ratings (
    run_id INTEGER NOT NULL,
    case_id TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    PRIMARY KEY (run_id, case_id),
    FOREIGN KEY (run_id, case_id) REFERENCES results(run_id, case_id)
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _insert(table: str, columns: list[str]) -> str:
    marks = ", ".join("?" * len(columns))
    return f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({marks})"


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Each statement is saved at once, so stopping a run half way loses nothing.
        self._db = sqlite3.connect(path, autocommit=True)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            # Don't wait for the disk after every answer. The file stays valid whatever happens;
            # only a power cut could lose the last few answers.
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.execute("PRAGMA synchronous = NORMAL")
            self._db.executescript(_SCHEMA)
            outdated = self._outdated()
        except sqlite3.DatabaseError as exc:
            self._db.close()
            raise StoreError(f"{path} is not a usable results database: {exc}") from exc
        if outdated:
            self._db.close()
            raise StoreError(
                f"{path} was made by another version of this program. "
                "Rename it to keep it, and a new one will be made"
            )

    def _outdated(self) -> bool:
        expected = {"runs": set(Run.model_fields), "results": {"run_id", *_CASE_COLUMNS}}
        return any(
            {row["name"] for row in self._db.execute(f"PRAGMA table_info({table})")} != columns
            for table, columns in expected.items()
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._db.close()

    def start_run(self, info: RunInfo) -> int:
        cursor = self._db.execute(
            _insert("runs", ["started_at", *_RUN_COLUMNS]), [_now(), *info.model_dump().values()]
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def save_case(self, run_id: int, scored: ScoredCase) -> None:
        values = [run_id, *scored.model_dump(mode="json").values()]
        self._db.execute(_insert("results", ["run_id", *_CASE_COLUMNS]), values)

    def save_judgement(self, run_id: int, scored: ScoredCase) -> None:
        self._db.execute(
            "UPDATE results SET summary_score = ?, judge_error = ? WHERE run_id = ? AND case_id = ?",
            (scored.summary_score, scored.judge_error, run_id, scored.case_id),
        )

    def finish_run(self, run_id: int) -> None:
        self._db.execute("UPDATE runs SET finished_at = ? WHERE id = ?", (_now(), run_id))

    def save_verdict(self, run_id: int, verdict: str) -> None:
        self._db.execute("UPDATE runs SET verdict = ? WHERE id = ?", (verdict, run_id))

    def runs(self) -> list[Run]:
        """Every run, oldest first."""
        rows = self._db.execute("SELECT * FROM runs ORDER BY id")
        return [Run.model_validate(dict(row)) for row in rows]

    def run(self, run_id: int) -> Run:
        row = self._db.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise StoreError(f"there is no run {run_id}")
        return Run.model_validate(dict(row))

    def cases(self, run_id: int) -> list[ScoredCase]:
        rows = self._db.execute(
            f"SELECT {', '.join(_CASE_COLUMNS)} FROM results WHERE run_id = ? ORDER BY case_id",
            (run_id,),
        )
        return [ScoredCase.model_validate(dict(row)) for row in rows]

    def save_rating(self, run_id: int, case_id: str, score: int) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO ratings VALUES (?, ?, ?)", (run_id, case_id, score)
        )

    def ratings(self, run_id: int) -> dict[str, int]:
        """A person's own summary scores, by case ID."""
        rows = self._db.execute("SELECT case_id, score FROM ratings WHERE run_id = ?", (run_id,))
        return {row["case_id"]: row["score"] for row in rows}
