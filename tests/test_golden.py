import json
from pathlib import Path

import pytest
from conftest import write_settings

from regression_detector import cli
from regression_detector.golden import (
    Case,
    Dataset,
    GoldenError,
    gaps,
    load_dataset,
    save_dataset,
    split_emails,
)
from regression_detector.models import Category

ROOT = Path(__file__).parent.parent
ANSWER = {"category": "billing", "summary": "s", "difficulty": "easy", "why": "w"}


def case(number=1, **fields):
    data = {"id": f"case{number:03}", "email": {"body": f"email {number}"}}
    return Case.model_validate(data | fields)


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "golden.json"
    save_dataset(Dataset(cases=[]), path)
    return path


@pytest.fixture
def answer(monkeypatch):
    """Play a person typing these lines; running out of lines is like closing the window."""

    def play(*lines):
        waiting = iter(lines)

        def fake_input(prompt=""):
            try:
                return next(waiting)
            except StopIteration:
                raise EOFError from None

        monkeypatch.setattr("builtins.input", fake_input)

    return play


def golden(action, file, *extra):
    settings = str(write_settings(file.parent))
    return cli.main(["--settings", settings, "golden", action, *extra])


def test_the_real_dataset_loads():
    load_dataset(ROOT / "data" / "golden.json")


@pytest.mark.parametrize("missing", list(ANSWER))
def test_an_incomplete_case_cannot_be_marked_checked(missing):
    fields = {k: v for k, v in ANSWER.items() if k != missing}
    with pytest.raises(ValueError, match="checked case needs"):
        case(checked_by_person=True, **fields)


def test_repeated_ids_and_emails_are_refused():
    with pytest.raises(ValueError, match="same ID"):
        Dataset(cases=[case(1), case(1, email={"body": "other"})])
    with pytest.raises(ValueError, match="same email"):
        Dataset(cases=[case(1), case(2, email={"body": "Email   1\n"})])


def test_answer_hash_follows_the_answer_but_not_the_notes():
    base = case(**ANSWER)
    assert case(**ANSWER | {"why": "new", "difficulty": "hard"}).answer_hash == base.answer_hash
    assert case(**ANSWER | {"category": "account"}).answer_hash != base.answer_hash


@pytest.mark.parametrize("content", ["", "[]", "{", '{"cases": [{"id": "case001"}]}'])
def test_broken_file(file, content):
    file.write_text(content)
    with pytest.raises(GoldenError):
        load_dataset(file)
    assert golden("status", file) == 2


def test_add_saves_a_checked_case(file, answer):
    answer("Bonjour", "Ça va?", "", "Merci", "END", "1", "Wants é.", "hard", "4, 2", "Why.", "q")
    assert golden("add", file) == 0
    saved = load_dataset(file).cases[0]
    assert saved.id == "case001"
    assert saved.email.body == "Ça va?\n\nMerci"
    assert (saved.category, saved.checked_by_person) == (Category.BILLING, True)
    assert saved.traits == ["mixed_languages", "very_short"]


def test_stopping_half_way_never_saves_a_half_answer(file, answer):
    answer("", "Hello", "END", "1", "summary")
    assert golden("add", file) == 0
    assert load_dataset(file).cases == []


def test_wrong_choices_are_asked_again(file, answer, capsys):
    answer("", "Hello", "END", "9", "", "a", "s", "e", "7", "", "", "w")
    golden("add", file)
    assert load_dataset(file).cases[0].category == "account"
    assert "Please pick one" in capsys.readouterr().out


def test_import_then_review(file, tmp_path, answer):
    source = tmp_path / "emails.txt"
    source.write_text("Subject: A\nfirst\n---\nsecond\n---\n\nsecond\n", encoding="utf-8")
    assert golden("import", file, str(source)) == 0
    assert golden("import", file, str(source)) == 0
    cases = load_dataset(file).cases
    assert [c.email.body for c in cases] == ["first", "second"]
    assert not any(c.checked_by_person or c.has_answer for c in cases)

    answer("s", "c", "tech", "Broken.", "2", "", "Common.")
    assert golden("review", file) == 0
    first, second = load_dataset(file).cases
    assert not first.checked_by_person
    assert (second.category, second.summary) == ("technical", "Broken.")


def test_review_keeps_a_current_answer_on_enter(file, answer):
    before = case(**ANSWER, traits=["typos"])
    save_dataset(Dataset(cases=[before]), file)
    answer("c", "", "", "", "", "")
    golden("review", file)
    after = load_dataset(file).cases[0]
    assert after == before.model_copy(update={"checked_by_person": True})


def test_status_counts_only_people_and_spots_leaked_examples(file, capsys):
    leaked = {"body": "Do you offer a discount for charities?"}
    cases = [case(1, **ANSWER), case(2, **ANSWER, checked_by_person=True), case(3, email=leaked)]
    save_dataset(Dataset(cases=cases), file)
    assert golden("status", file) == 0
    out = capsys.readouterr().out
    assert "3 cases, 1 checked by a person" in out
    assert "49 more checked cases" in out
    assert "example in prompt v2 is also a test case" in out


def test_no_gaps_when_complete():
    traits = ["two_categories", "very_short", "typos", "mixed_languages", "sarcasm"]
    cases = [
        case(
            i,
            **ANSWER | {"category": list(Category)[i % 4], "difficulty": "hard", "traits": traits},
            checked_by_person=True,
        )
        for i in range(52)
    ]
    assert gaps(Dataset(cases=cases)) == []


def test_split_keeps_dashes_inside_an_email():
    emails = split_emails("a --- b\n--- not a break\n---\nc")
    assert [e.body for e in emails] == ["a --- b\n--- not a break", "c"]


def test_saved_file_is_readable_text(file):
    save_dataset(Dataset(cases=[case(email={"body": "Grüße 🙂"})]), file)
    assert "Grüße 🙂" in file.read_text(encoding="utf-8")
    assert json.loads(file.read_text(encoding="utf-8"))["cases"][0]["id"] == "case001"
    assert list(file.parent.iterdir()) == [file]


def test_a_draft_is_accepted_only_by_typing_yes(file, answer, capsys):
    drafts = [case(i, **ANSWER, drafted_by="claude") for i in range(1, 5)]
    save_dataset(Dataset(cases=drafts), file)
    answer("", "yes", "y", "s", "r", "q")  # Enter and "yes" are not answers, so case 1 asks again
    golden("review", file)
    kept = load_dataset(file).cases
    assert [(c.id, c.checked_by_person) for c in kept] == [
        ("case001", True),
        ("case002", False),
        ("case004", False),
    ]
    assert kept[0] == drafts[0].model_copy(update={"checked_by_person": True})
    out = capsys.readouterr().out
    assert "drafted by claude" in out
    assert "3 of them were drafted by Claude, an AI" in out
    assert "2 still need a person" in out


def test_an_unfinished_case_cannot_be_accepted(file, answer):
    save_dataset(Dataset(cases=[case()]), file)
    answer("y", "q")
    golden("review", file)
    assert not load_dataset(file).cases[0].checked_by_person
