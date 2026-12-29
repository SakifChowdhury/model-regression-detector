import json
import sqlite3

import pytest
from conftest import write_settings

from regression_detector import cli, run_cli
from regression_detector.golden import Case, Dataset, save_dataset
from regression_detector.llm import FakeModel, ModelError, ModelTimeout
from regression_detector.models import Status
from regression_detector.prompts import Prompt
from regression_detector.runner import RunError, dataset_hash, run_all
from regression_detector.scoring import agreement, by_category, total
from regression_detector.settings import SettingsError, load_settings
from regression_detector.store import Store, StoreError

PROMPT = Prompt.model_validate({"id": "p", "date": "2026-01-01", "system": "S", "examples": []})


def case(number, category="billing", **fields):
    data = {
        "id": f"case{number:03}",
        "email": {"body": f"email {number}"},
        "category": category,
        "summary": f"ideal {number}",
    }
    return Case.model_validate(data | fields)


CASES = Dataset(cases=[case(1), case(2), case(3, "account"), case(4, "general"), case(5)])


def reply_with(replies):
    """A fake model that looks up its reply by the email's number."""

    def reply(messages):
        found = replies[int(messages[-1]["content"].split("email ")[1].split()[0])]
        if isinstance(found, Exception):
            raise found
        return found

    return FakeModel(reply)


def answer(category):
    return json.dumps({"category": category, "summary": "said"})


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "new" / "results.db") as opened:
        yield opened


def test_wrong_answer_timeout_and_broken_output_are_all_saved(store):
    model = reply_with(
        {
            1: answer("billing"),
            2: answer("technical"),
            3: ModelTimeout("slow"),
            4: "not json",
            5: ModelError("down"),
        }
    )
    run_id = run_all(PROMPT, CASES, "g", model, None, store)
    saved = store.cases(run_id)
    assert [(c.status, c.correct) for c in saved] == [
        (Status.OK, True),
        (Status.OK, False),
        (Status.TIMEOUT, False),
        (Status.BAD_OUTPUT, False),
        (Status.MODEL_ERROR, False),
    ]
    assert (saved[2].error, saved[3].raw_output) == ("slow", "not json")
    totals = total(saved)
    assert (totals.cases, totals.correct, totals.accuracy) == (5, 1, 20.0)
    assert (totals.mean_score, totals.tokens) == (None, None)
    assert {k: (v.correct, v.cases) for k, v in by_category(saved).items()} == {
        "billing": (1, 3),
        "account": (0, 1),
        "general": (0, 1),
    }


def test_judge_scores_only_real_summaries_and_its_failures_are_not_scores(store):
    model = reply_with(dict.fromkeys(range(1, 5), answer("billing")) | {5: "broken"})
    judge = reply_with(
        {
            1: '{"reason": "r", "score": 5}',
            2: '{"reason": "r", "score": 6}',
            3: ModelTimeout("slow judge"),
            4: '{"reason": "r", "score": 2}',
        }
    )
    run_id = run_all(PROMPT, CASES, "g", model, judge, store)
    saved = store.cases(run_id)
    assert [c.summary_score for c in saved] == [5, None, None, 2, None]
    assert [c.judge_error is not None for c in saved] == [False, True, True, False, False]
    assert (total(saved).mean_score, total(saved).judged) == (3.5, 2)
    assert store.run(run_id).judge.startswith("fake#")


def test_run_gives_up_when_the_model_is_down_and_stays_unfinished(store):
    calls = []

    def down(messages):
        calls.append(1)
        raise ModelError("refused")

    with pytest.raises(RunError, match="refused"):
        run_all(PROMPT, CASES, "g", FakeModel(down), None, store)
    assert len(calls) == 3
    assert store.runs()[0].finished_at is None


def test_cases_without_an_answer_are_skipped(store):
    waiting = Case.model_validate({"id": "case009", "email": {"body": "email 9"}})
    run_id = run_all(PROMPT, CASES.with_case(waiting), "g", FakeModel(), None, store)
    assert len(store.cases(run_id)) == 5
    with pytest.raises(RunError, match="no cases"):
        run_all(PROMPT, Dataset(cases=[waiting]), "g", FakeModel(), None, store)


def test_repeats_are_recognised_by_content(store):
    first, second = (
        store.run(run_all(PROMPT, CASES, "g", FakeModel(), None, store)) for _ in range(2)
    )
    edited = PROMPT.model_copy(update={"system": "Other"})
    third = store.run(run_all(edited, CASES, "g", FakeModel(), None, store))
    assert first.repeats(second)
    assert not first.repeats(third)


def test_dataset_hash_ignores_order_and_notes_but_not_answers():
    flipped = Dataset(cases=CASES.cases[::-1])
    assert dataset_hash(flipped) == dataset_hash(CASES)
    assert dataset_hash(CASES.with_case(case(1, why="note"))) == dataset_hash(CASES)
    assert dataset_hash(CASES.with_case(case(1, "account"))) != dataset_hash(CASES)


def test_results_survive_reopening(tmp_path):
    path = tmp_path / "r.db"
    with Store(path) as store:
        run_id = run_all(PROMPT, CASES, "g", FakeModel(), None, store)
        before = store.cases(run_id)
    with Store(path) as store:
        assert store.cases(run_id) == before


def test_a_file_that_is_not_a_database(tmp_path):
    path = tmp_path / "r.db"
    path.write_text("hello, not a database" * 100)
    with pytest.raises(StoreError, match="not a usable"):
        Store(path)


def test_a_database_from_an_older_version_is_explained(tmp_path):
    path = tmp_path / "r.db"
    with Store(path):
        pass
    with sqlite3.connect(path) as db:
        db.execute("ALTER TABLE runs DROP COLUMN verdict")
    db.close()
    with pytest.raises(StoreError, match="another version"):
        Store(path)


def test_agreement():
    assert agreement([]) is None
    result = agreement([(5, 5), (3, 4), (1, 4)])
    assert (result.exact, result.within_one) == (1, 2)
    assert result.judge_minus_person == pytest.approx(4 / 3)


@pytest.mark.parametrize(
    "change", [{"timeout_s": 0}, {"model": " "}, {"extra": 1}, {"warn_drop": 9}]
)
def test_bad_settings(tmp_path, change):
    with pytest.raises(SettingsError):
        load_settings(write_settings(tmp_path, **change))


def test_two_runs_are_saved_and_listed(tmp_path, capsys):
    settings = str(write_settings(tmp_path))
    save_dataset(CASES, tmp_path / "golden.json")
    assert cli.main(["--settings", settings, "run", "--prompt", "v1", "--repeat", "2"]) == 0
    out = capsys.readouterr().out
    assert "right category: 1/5 (20.0%)" in out
    assert "checked by a person: 0 of 5" in out
    assert cli.main(["--settings", settings, "runs"]) == 0
    rows = capsys.readouterr().out.splitlines()[1:]
    assert [row.split()[0] for row in rows] == ["1", "2"]


def test_run_command_with_no_cases_or_no_reply(tmp_path, capsys, monkeypatch):
    settings = str(write_settings(tmp_path))
    save_dataset(Dataset(cases=[]), tmp_path / "golden.json")
    assert cli.main(["--settings", settings, "run", "--prompt", "v1"]) == 2
    assert "no cases" in capsys.readouterr().err

    save_dataset(CASES, tmp_path / "golden.json")
    replies = dict.fromkeys(range(1, 5), answer("billing")) | {5: ModelError("down")}
    monkeypatch.setattr(run_cli, "make_model", lambda *a: reply_with(replies))
    assert cli.main(["--settings", settings, "run", "--prompt", "v1"]) == 1


def test_rating_summaries_hides_the_judge_until_the_end(tmp_path, capsys, monkeypatch):
    settings = str(write_settings(tmp_path))
    with Store(tmp_path / "runs" / "results.db") as store:
        judge = FakeModel('{"reason": "r", "score": 4}')
        run_all(PROMPT, CASES, "g", FakeModel(), judge, store)
    typed = iter(["4", "9", "2", "s", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(typed))
    assert cli.main(["--settings", settings, "rate", "1"]) == 0
    before, after = capsys.readouterr().out.split("Judge against person")
    assert "judge" not in before.lower()
    assert "same score:    1/2" in after
    assert cli.main(["--settings", settings, "rate", "99"]) == 2
