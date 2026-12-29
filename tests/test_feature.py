import pytest

from regression_detector.feature import build_messages, classify
from regression_detector.llm import FakeModel, ModelError, ModelTimeout
from regression_detector.models import Answer, Category, Email, Status
from regression_detector.prompts import Example, Prompt

EMAIL = Email(subject="Help", body="I was charged twice.")
GOOD = '{"category": "billing", "summary": "Charged twice."}'


def make_prompt(**changes):
    fields = {"id": "p", "date": "2026-01-01", "system": "Sort emails.", "examples": []}
    return Prompt.model_validate(fields | changes)


def raising(exc):
    def reply(messages):
        raise exc

    return FakeModel(reply)


def test_good_reply_is_typed():
    result = classify(EMAIL, make_prompt(), FakeModel(GOOD))
    assert result.status is Status.OK
    assert result.answer == Answer(category=Category.BILLING, summary="Charged twice.")
    assert (result.prompt_id, result.model, result.error) == ("p", "fake", None)
    assert result.latency_ms >= 0


@pytest.mark.parametrize(
    "text",
    [
        "",
        "billing",
        "null",
        "[]",
        GOOD[:-5],
        f"```json\n{GOOD}\n```",
        '{"category": "refunds", "summary": "x"}',
        '{"category": "Billing", "summary": "x"}',
        '{"category": null, "summary": "x"}',
        '{"category": "billing"}',
        '{"category": "billing", "summary": "   "}',
        '{"category": "billing", "summary": "x", "extra": 1}',
    ],
)
def test_badly_formed_reply_is_recorded_not_raised(text):
    result = classify(EMAIL, make_prompt(), FakeModel(text))
    assert result.status is Status.BAD_OUTPUT
    assert result.answer is None
    assert result.error
    assert result.raw_output == text


def test_half_a_character_in_a_reply_can_still_be_saved():
    result = classify(EMAIL, make_prompt(), FakeModel(GOOD.replace("Charged", "\ud800")))
    assert result.status is Status.BAD_OUTPUT
    assert "ud800" in result.model_dump_json()


@pytest.mark.parametrize(
    ("exc", "status"),
    [(ModelTimeout("slow"), Status.TIMEOUT), (ModelError("down"), Status.MODEL_ERROR)],
)
def test_model_failure_is_recorded(exc, status):
    result = classify(EMAIL, make_prompt(), raising(exc))
    assert (result.status, result.error, result.raw_output) == (status, str(exc), None)


def test_a_bug_in_our_code_is_not_hidden_as_a_model_failure():
    with pytest.raises(ZeroDivisionError):
        classify(EMAIL, make_prompt(), raising(ZeroDivisionError()))


def test_messages_hold_the_prompt_then_examples_then_the_email():
    example = Example(email=Email(body="old"), answer=Answer(category="general", summary="s"))
    messages = build_messages(make_prompt(examples=[example]), EMAIL)
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[0]["content"] == "Sort emails."
    assert Answer.model_validate_json(messages[2]["content"]) == example.answer
    assert "I was charged twice." in messages[3]["content"]
