"""Stopping at a daily limit and continuing later."""

import json

import pytest
from conftest import ROOT, write_settings

from regression_detector import check_cli, cli, run_cli
from regression_detector.golden import load_dataset
from regression_detector.journal import Journal
from regression_detector.llm import FakeModel, ModelError, ModelUnavailable
from regression_detector.scoring import Judgement
from regression_detector.store import Store

CASES = len(load_dataset(ROOT / "demo" / "cases.json").cases)


class LimitedModel:
    """Answers this many questions a day. Every reply is different, so mix-ups would show."""

    name = "limited"

    def __init__(self, per_day):
        self.per_day = self.left = per_day
        self.asked = 0

    def complete(self, messages, schema):
        if self.left == 0:
            raise ModelUnavailable("daily limit")
        self.left -= 1
        self.asked += 1
        if schema == Judgement.model_json_schema():
            text = '{"reason": "r", "score": 4}'
        else:
            text = json.dumps({"category": "billing", "summary": f"reply {self.asked}"})
        return FakeModel(text).complete(messages, schema)


@pytest.fixture
def command(tmp_path, monkeypatch):
    def prepare(model, judge="none"):
        for module in (run_cli, check_cli):
            monkeypatch.setattr(module, "make_model", lambda *a: model)
        settings = write_settings(
            tmp_path,
            prompts=str(ROOT / "demo" / "prompts"),
            dataset=str(ROOT / "demo" / "cases.json"),
            baseline_prompt="good",
            judge=judge,
        )
        return lambda *args: cli.main(["--settings", str(settings), *args])

    return prepare


def days_needed(model, run, *args):
    days = 1
    while (code := run(*args)) == 2:
        days += 1
        assert days < 20
        model.left = model.per_day
    return days, code


def unfinished(tmp_path):
    return list((tmp_path / "runs" / "unfinished").iterdir())


def test_repeated_runs_continue_and_ask_nothing_twice(tmp_path, command, capsys):
    model = LimitedModel(per_day=50)
    run = command(model)
    assert run("run", "--prompt", "good", "--repeat", "3") == 2
    assert "same command again" in capsys.readouterr().err
    assert len(unfinished(tmp_path)) == 1
    model.left = 50
    assert days_needed(model, run, "run", "--prompt", "good", "--repeat", "3") == (2, 0)
    assert model.asked == 3 * CASES
    assert unfinished(tmp_path) == []

    with Store(tmp_path / "runs" / "results.db") as store:
        finished = [r.id for r in store.runs() if r.finished_at][-3:]
        summaries = [c.summary for run_id in finished for c in store.cases(run_id)]
    assert sorted(summaries) == sorted(f"reply {i + 1}" for i in range(3 * CASES))


def test_check_with_a_judge_continues_and_records_everything(tmp_path, command):
    model = LimitedModel(per_day=50)
    run = command(model, judge="limited")
    args = ("check", "--prompt", "reworded")
    assert days_needed(model, run, *args, "--record") == (4, 0)
    assert model.asked == 4 * CASES  # two prompts, each answered and judged
    model.left = 0
    assert run(*args, "--replay") == 0


def test_answers_survive_when_the_final_file_cannot_be_written(tmp_path, command):
    model = LimitedModel(per_day=1000)
    run = command(model)
    args = ("check", "--prompt", "reworded", "--record")
    (tmp_path / "answers.json").mkdir()  # a folder in the way
    assert run(*args) == 2
    (tmp_path / "answers.json").rmdir()
    assert run(*args) == 0
    assert model.asked == 2 * CASES
    assert unfinished(tmp_path) == []


def test_a_command_that_got_no_answers_leaves_no_file(tmp_path, command):
    run = command(LimitedModel(per_day=0))
    assert run("run", "--prompt", "good") == 2
    assert unfinished(tmp_path) == []


def test_only_failed_questions_are_asked_again(tmp_path, command):
    class Flaky(LimitedModel):
        def complete(self, messages, schema):
            if self.asked == 5 and not self.failed:
                self.failed = True
                raise ModelError("hiccup")
            return super().complete(messages, schema)

    model = Flaky(per_day=1000)
    model.failed = False
    run = command(model)
    assert run("run", "--prompt", "good") == 1
    assert run("run", "--prompt", "good") == 0
    assert model.asked == CASES


def test_different_work_does_not_share_answers(tmp_path, command):
    model = LimitedModel(per_day=10)
    run = command(model)
    assert run("run", "--prompt", "good") == 2
    model.left = 1000
    assert run("run", "--prompt", "reworded") == 0
    assert len(unfinished(tmp_path)) == 1  # the paused work is still there
    assert run("run", "--prompt", "good") == 0
    assert model.asked == 2 * CASES


def test_a_half_written_line_is_dropped(tmp_path):
    messages = [{"role": "user", "content": "q"}]

    def ask(journal, text):
        return journal.wrap(FakeModel(text)).complete(messages, {}).text

    with pytest.raises(KeyboardInterrupt), Journal(tmp_path, "x") as journal:
        ask(journal, "one")
        raise KeyboardInterrupt
    (path,) = tmp_path.iterdir()
    path.write_bytes(path.read_bytes() + b'["abc", {"repl')
    with Journal(tmp_path, "x") as journal:
        assert journal.found == 1
        assert [ask(journal, "new"), ask(journal, "two")] == ["one", "two"]
    assert list(tmp_path.iterdir()) == []
