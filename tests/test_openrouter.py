"""OpenRouter is never contacted: the network is swapped for a function."""

import json
import time

import httpx
import pytest

from regression_detector.llm import (
    ModelError,
    ModelSettingError,
    ModelTimeout,
    ModelUnavailable,
    make_model,
)
from regression_detector.openrouter import KEY_NAME, OpenRouterModel, read_key

KEY = "sk-secret-test-value"
MESSAGES = [{"role": "user", "content": "hi"}]
GOOD = {
    "choices": [{"message": {"content": "yo"}}],
    "usage": {"prompt_tokens": 7, "completion_tokens": 2},
}


@pytest.fixture
def ask(monkeypatch):
    """Send these replies in order. Returns the result, the requests and the waits."""
    monkeypatch.setattr(OpenRouterModel, "_next_request", 0.0)

    def run(*replies):
        waiting, requests, waits = list(replies), [], []

        def handler(request):
            requests.append(request)
            reply = waiting.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        model = OpenRouterModel(
            "maker/m:free",
            timeout_s=5,
            transport=httpx.MockTransport(handler),
            sleep=waits.append,
            get_key=lambda: KEY,
        )
        try:
            result = model.complete(MESSAGES, {"type": "object"})
        except ModelError as exc:
            result = exc
        return result, requests, waits

    return run


def ok(body=None):
    return httpx.Response(200, json=GOOD if body is None else body)


def refused(code, message="no", status=None, **headers):
    names = {name.replace("_", "-"): value for name, value in headers.items()}
    body = {"error": {"code": code, "message": message}}
    return httpx.Response(status or code, json=body, headers=names)


def test_request_and_reply(ask):
    reply, (request,), waits = ask(ok())
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("yo", 7, 2)
    assert reply.latency_ms >= 0
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert (body["model"], body["messages"], body["temperature"]) == ("maker/m:free", MESSAGES, 0)
    assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert waits == []


@pytest.mark.parametrize("name", ["maker/m", "maker/m:nitro", ":free", "", "maker/m:free:x"])
def test_models_that_may_cost_money_are_refused(name):
    with pytest.raises(ModelSettingError):
        make_model(f"openrouter:{name}")


def test_model_is_a_setting():
    assert make_model("openrouter:maker/m:free").name == "openrouter:maker/m:free"


def test_requests_are_spaced_out(ask):
    ask(ok())
    _, _, waits = ask(ok())
    assert 2 < waits[0] < 3.2


def test_a_short_limit_is_waited_out(ask):
    reply, requests, waits = ask(refused(429, Retry_After="30"), ok())
    assert (reply.text, len(requests)) == ("yo", 2)
    assert 30 in waits


def test_the_daily_limit_stops_at_once_and_says_when_to_return(ask):
    tomorrow = str(int((time.time() + 6 * 3600) * 1000))
    result, requests, _ = ask(refused(429, "Rate limit exceeded", X_RateLimit_Reset=tomorrow))
    assert isinstance(result, ModelUnavailable)
    assert "limit resets 20" in str(result)
    assert len(requests) == 1


def test_an_endless_limit_stops_without_blaming_the_prompt(ask):
    result, requests, _ = ask(*[refused(429)] * 4)
    assert isinstance(result, ModelUnavailable)
    assert len(requests) == 4


@pytest.mark.parametrize("code", [401, 402])
def test_a_bad_key_or_no_credit_is_not_retried(ask, code):
    result, requests, _ = ask(refused(code))
    assert isinstance(result, ModelUnavailable)
    assert len(requests) == 1


def test_server_trouble_is_retried_then_reported(ask):
    assert ask(refused(502), refused(503), ok())[0].text == "yo"
    result, requests, _ = ask(*[refused(503)] * 4)
    assert type(result) is ModelError
    assert len(requests) == 4


@pytest.mark.parametrize(
    "body",
    [
        {"error": {"code": 502, "message": "upstream"}},
        {"choices": [{"error": {"code": 502, "message": "upstream"}, "message": {"content": ""}}]},
        {"error": "text only"},
    ],
)
def test_errors_hidden_in_a_200_reply_are_seen(ask, body):
    assert ask(ok(body), ok())[0].text == "yo"


@pytest.mark.parametrize(
    "body", [[], {}, {"choices": []}, {"choices": [None]}, {"choices": [{"message": None}]}]
)
def test_unreadable_replies_become_model_errors(ask, body):
    assert type(ask(ok(body))[0]) is ModelError


def test_an_empty_reply_is_the_models_own_bad_answer(ask):
    body = {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}
    assert ask(ok(body))[0].text == ""


def test_not_json_becomes_a_model_error(ask):
    assert type(ask(httpx.Response(200, text="<html>"))[0]) is ModelError


def test_timeout_and_no_internet_are_told_apart(ask):
    assert isinstance(ask(*[httpx.ReadTimeout("slow")] * 4)[0], ModelTimeout)
    assert isinstance(ask(*[httpx.ConnectError("down")] * 4)[0], ModelUnavailable)
    assert ask(httpx.ReadTimeout("slow"), ok())[0].text == "yo"


def test_the_key_never_appears_in_an_error(ask):
    result, _, _ = ask(refused(401, f"bad key {KEY}"))
    assert KEY not in str(result)
    assert "***" in str(result)


@pytest.mark.parametrize(
    "text",
    [f"{KEY_NAME}={KEY}", f"# note\nA=b\n{KEY_NAME} = '{KEY}'\n", f'\ufeff{KEY_NAME}="{KEY}"'],
)
def test_key_from_file(tmp_path, monkeypatch, text):
    monkeypatch.delenv(KEY_NAME, raising=False)
    path = tmp_path / ".env"
    path.write_text(text, encoding="utf-8")
    assert read_key(path) == KEY
    monkeypatch.setenv(KEY_NAME, "from-environment")
    assert read_key(path) == "from-environment"


@pytest.mark.parametrize("text", [None, "", f"{KEY_NAME}=", f"#{KEY_NAME}=x"])
def test_missing_key_is_explained(tmp_path, monkeypatch, text):
    monkeypatch.delenv(KEY_NAME, raising=False)
    path = tmp_path / ".env"
    if text is not None:
        path.write_text(text)
    with pytest.raises(ModelUnavailable, match=r"\.env"):
        read_key(path)
