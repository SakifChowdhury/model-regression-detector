import json

import httpx
import pytest

from regression_detector.llm import FakeModel, ModelError, ModelTimeout, OllamaModel, make_model

MESSAGES = [{"role": "user", "content": "hi"}]


def ollama(handler):
    """The real client, with the network swapped for a function."""
    return OllamaModel("m:3b", timeout_s=5, transport=httpx.MockTransport(handler))


def test_request_and_reply():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path)
        body = {"message": {"content": "yo"}, "prompt_eval_count": 7, "eval_count": 2}
        return httpx.Response(200, json=body)

    reply = ollama(handler).complete(MESSAGES, {"type": "object"})
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("yo", 7, 2)
    assert (seen["path"], seen["model"], seen["stream"]) == ("/api/chat", "m:3b", False)
    assert (seen["messages"], seen["format"]) == (MESSAGES, {"type": "object"})
    assert seen["options"]["temperature"] == 0


def test_missing_token_counts_are_unknown_not_zero():
    reply = ollama(lambda r: httpx.Response(200, json={"message": {"content": "yo"}})).complete(
        MESSAGES, {}
    )
    assert (reply.input_tokens, reply.output_tokens) == (None, None)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"error": "model not found"}),
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"message": None}),
        httpx.Response(200, json={"message": {"content": None}}),
    ],
)
def test_bad_replies_become_model_errors(response):
    with pytest.raises(ModelError):
        ollama(lambda r: response).complete(MESSAGES, {})


def test_timeout_and_connection_failure_are_told_apart():
    def slow(request):
        raise httpx.ReadTimeout("slow")

    def down(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(ModelTimeout, match="5 seconds"):
        ollama(slow).complete(MESSAGES, {})
    with pytest.raises(ModelError, match="could not reach") as caught:
        ollama(down).complete(MESSAGES, {})
    assert not isinstance(caught.value, ModelTimeout)


def test_model_is_a_setting():
    assert isinstance(make_model("fake"), FakeModel)
    assert make_model("ollama:llama3.2:3b").name == "ollama:llama3.2:3b"


@pytest.mark.parametrize("spec", ["", "ollama", "ollama:", "gpt", "fake:x"])
def test_unknown_model_setting(spec):
    with pytest.raises(ValueError, match="unknown model"):
        make_model(spec)


@pytest.mark.parametrize("url", ["localhost:11434", "0.0.0.0", "http://[::1", "http://x:notaport"])
def test_bad_ollama_url_is_a_clear_error(monkeypatch, url):
    monkeypatch.setenv("REGRESS_OLLAMA_URL", url)
    with pytest.raises(ValueError, match="REGRESS_OLLAMA_URL"):
        make_model("ollama:m")
