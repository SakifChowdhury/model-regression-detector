import json
from pathlib import Path

import pytest

from regression_detector import cli
from regression_detector.llm import FakeModel

ROOT = Path(__file__).parent.parent
SAMPLE = str(ROOT / "samples" / "email.txt")


def run(*args, prompt="v1"):
    extra = ["--prompt", prompt, "--model", "fake"]
    settings = str(ROOT / "regress.yaml")
    return cli.main(["--settings", settings, "classify", *map(str, args), *extra])


@pytest.mark.parametrize("prompt", ["v1", "v2"])
def test_sample_email_with_a_chosen_prompt(capsys, prompt):
    assert run(SAMPLE, "--json", prompt=prompt) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["prompt_id"], result["status"]) == (prompt, "ok")


def test_fake_output_is_labelled(capsys):
    assert run(SAMPLE) == 0
    assert "not really read" in capsys.readouterr().out


def test_model_failure_exits_1(capsys, monkeypatch):
    monkeypatch.setattr(cli, "make_model", lambda *a: FakeModel("oops"))
    assert run(SAMPLE) == 1
    assert "bad_output" in capsys.readouterr().out


@pytest.mark.parametrize("content", [None, b"", b"Subject: only a subject", b"\xff\xfe\xfa"])
def test_bad_email_file_exits_2_without_a_traceback(tmp_path, capsys, content):
    path = tmp_path / "e.txt"
    if content is not None:
        path.write_bytes(content)
    assert run(path) == 2
    assert capsys.readouterr().err.startswith("error:")


def test_unknown_prompt_exits_2(capsys):
    assert run(SAMPLE, prompt="v999") == 2
    assert "available: v1, v2" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("text", "subject", "body"),
    [
        ("Subject: Hi\n\nBody", "Hi", "Body"),
        ("SUBJECT:\nBody", "", "Body"),
        ("\n\nsubject: Hi\nBody", "Hi", "Body"),
        ("No header\nSubject: not one", "", "No header\nSubject: not one"),
    ],
)
def test_parse_email(text, subject, body):
    email = cli.parse_email(text)
    assert (email.subject, email.body) == (subject, body)


def test_missing_settings_file_exits_2(capsys):
    assert cli.main(["--settings", "nowhere.yaml", "runs"]) == 2
    assert "nowhere.yaml" in capsys.readouterr().err
