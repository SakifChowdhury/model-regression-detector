import json
import shutil
import subprocess

import pytest
from conftest import ROOT, write_settings

from regression_detector import check_cli, cli
from regression_detector.answers import RecordingModel, ReplayModel, load_answers, save_answers
from regression_detector.llm import FakeModel, ModelError, ModelTimeout


@pytest.fixture(scope="module")
def committed(tmp_path_factory):
    """A git project holding the demo, with only the good prompt committed. Made once: git is slow."""
    folder = tmp_path_factory.mktemp("committed")
    (folder / "prompts").mkdir()
    shutil.copy(ROOT / "demo" / "cases.json", folder)
    shutil.copy(ROOT / "demo" / "prompts" / "good.yaml", folder / "prompts")
    write_settings(
        folder,
        prompts="prompts",
        dataset="cases.json",
        model="wordmatch",
        baseline_prompt="good",
        baseline_model="wordmatch",
    )
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "start")
    return folder


@pytest.fixture
def project(committed, tmp_path):
    return shutil.copytree(committed, tmp_path / "project with space")


def git(folder, *args):
    who = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "-C", str(folder), *who, *args], check=True, capture_output=True)


def check(folder, *args):
    return cli.main(["--settings", str(folder / "regress.yaml"), "check", *args])


def edit(folder, old, new):
    path = folder / "prompts" / "good.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def add_demo_prompt(folder, name):
    shutil.copy(ROOT / "demo" / "prompts" / f"{name}.yaml", folder / "prompts")


@pytest.mark.parametrize(("prompt", "code"), [("reworded", 0), ("damaged", 1)])
def test_the_gate_passes_a_good_prompt_and_blocks_a_damaged_one(project, capsys, prompt, code):
    add_demo_prompt(project, prompt)
    assert check(project, "--prompt", prompt) == code
    assert ("BLOCKED" if code else "PASSED") in capsys.readouterr().out
    assert check(project, "--against", "main") == code


def test_editing_the_baseline_itself_is_compared_with_the_old_text(project, capsys):
    edit(project, "charge, charged, invoice, refund, price, payment, card,", "money,")
    assert check(project, "--against", "HEAD") == 1
    assert "CRITICAL: prompt good" in capsys.readouterr().out


def test_nothing_to_check(project, capsys):
    edit(project, "The demo baseline.", "New note.")
    assert check(project, "--against", "main") == 0
    assert "no prompt or model changed" in capsys.readouterr().out


def change_settings(folder, **changes):
    path = folder / "regress.yaml"
    path.write_text(json.dumps(json.loads(path.read_text()) | changes))


@pytest.mark.parametrize("hide", [{}, {"baseline_model": "fake"}])
def test_a_worse_model_is_blocked_even_if_the_baseline_is_moved_with_it(project, capsys, hide):
    change_settings(project, model="fake", **hide)
    assert check(project, "--against", "main") == 1
    assert "CRITICAL: prompt good" in capsys.readouterr().out


def test_limits_cannot_be_loosened_by_the_change_they_would_block(project):
    add_demo_prompt(project, "damaged")
    change_settings(project, critical_drop=100, warn_drop=100)
    assert check(project, "--against", "main") == 1


def test_a_new_prompt_made_the_baseline_at_once_is_compared_with_the_old_one(project, capsys):
    add_demo_prompt(project, "damaged")
    change_settings(project, baseline_prompt="damaged")
    assert check(project, "--against", "main") == 1
    assert "prompt damaged (run 2) against good" in capsys.readouterr().out


def test_one_bad_prompt_blocks_even_beside_a_good_one(project):
    add_demo_prompt(project, "damaged")
    add_demo_prompt(project, "reworded")
    assert check(project, "--against", "main") == 1


@pytest.mark.parametrize("version", ["nowhere", "--help", ""])
def test_unknown_git_version_cannot_pass(project, capsys, version):
    assert check(project, f"--against={version}") == 2
    assert "error:" in capsys.readouterr().err


def test_broken_prompt_file_cannot_pass(project):
    (project / "prompts" / "new.yaml").write_text("id: [")
    assert check(project, "--against", "main") == 2


def test_record_here_then_replay_where_there_is_no_model(project, monkeypatch, capsys):
    for name in ("reworded", "damaged"):
        add_demo_prompt(project, name)
    assert check(project, "--prompt", "reworded", "--record") == 0

    class NoModel:
        name = "wordmatch"

        def complete(self, messages, schema):
            raise AssertionError("the model must not be used")

    monkeypatch.setattr(check_cli, "make_model", lambda *a: NoModel())
    assert check(project, "--prompt", "reworded", "--replay") == 0
    capsys.readouterr()
    assert check(project, "--prompt", "damaged", "--replay") == 2
    assert "no saved answer" in capsys.readouterr().err


def test_replay_without_a_file_cannot_pass(project, capsys):
    assert check(project, "--prompt", "good", "--replay") == 2
    assert "cannot read the saved answers" in capsys.readouterr().err


def test_saved_answers_keep_timeouts_and_odd_characters(tmp_path):
    replies = {"a": '"\ud800" é', "b": ModelTimeout("slow"), "c": ModelError("down")}

    def reply(messages):
        found = replies[messages[0]["content"]]
        if isinstance(found, Exception):
            raise found
        return found

    def ask(model, text, schema=None):
        return model.complete([{"role": "user", "content": text}], schema or {})

    saved = {}
    recorder = RecordingModel(FakeModel(reply), saved)
    assert ask(recorder, "a").text == replies["a"]
    for text in ("b", "c"):
        with pytest.raises(ModelError):
            ask(recorder, text)
    save_answers(saved, tmp_path / "answers.json")
    replay = ReplayModel("fake", load_answers(tmp_path / "answers.json"))
    assert ask(replay, "a").text == replies["a"]
    with pytest.raises(ModelTimeout, match="slow"):
        ask(replay, "b")
    with pytest.raises(ModelError, match="no saved answer"):  # no reply is never saved
        ask(replay, "c")
    with pytest.raises(ModelError, match="no saved answer"):  # a different question
        ask(replay, "a", {"type": "object"})


def test_workflow_uses_the_tested_command():
    text = (ROOT / ".github" / "workflows" / "check.yml").read_text(encoding="utf-8")
    assert 'regress check --against "$BASE" --replay' in text
    assert "--settings demo/regress.yaml check --prompt damaged" in text
