"""The AI feature being tested: sorts a support email and sums it up."""

import time

from pydantic import ValidationError

from .llm import Message, Model, ModelError, ModelTimeout, ModelUnavailable
from .models import Answer, Email, Result, Status
from .prompts import Prompt


def _email_text(email: Email) -> str:
    return f"Subject: {email.subject}\n\n{email.body}"


def build_messages(prompt: Prompt, email: Email) -> list[Message]:
    messages: list[Message] = [{"role": "system", "content": prompt.system}]
    for example in prompt.examples:
        messages.append({"role": "user", "content": _email_text(example.email)})
        messages.append({"role": "assistant", "content": example.answer.model_dump_json()})
    messages.append({"role": "user", "content": _email_text(email)})
    return messages


def _explain(exc: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in exc.errors())


def classify(email: Email, prompt: Prompt, model: Model) -> Result:
    """Classify one email. A failure becomes a Result, so one bad case can't end a run.

    The exception is ModelUnavailable, when no further email could be answered either.
    """
    messages = build_messages(prompt, email)
    schema = Answer.model_json_schema()
    reply = raw_output = answer = error = None
    start = time.perf_counter()
    try:
        reply = model.complete(messages, schema)
    except ModelUnavailable:
        raise  # says nothing about this email or prompt
    except ModelTimeout as exc:
        status, error = Status.TIMEOUT, str(exc)
    except ModelError as exc:
        status, error = Status.MODEL_ERROR, str(exc)
    latency_ms = (time.perf_counter() - start) * 1000
    if reply and reply.latency_ms is not None:
        latency_ms = reply.latency_ms

    if reply is not None:
        # A reply can hold half a character, which can't be printed or saved. Show it as \ud800.
        raw_output = reply.text.encode("utf-8", "backslashreplace").decode("utf-8")
        try:
            answer = Answer.model_validate_json(raw_output)
            status = Status.OK
        except ValidationError as exc:
            status, error = Status.BAD_OUTPUT, _explain(exc)

    return Result(
        prompt_id=prompt.id,
        model=model.name,
        status=status,
        answer=answer,
        error=error,
        raw_output=raw_output,
        latency_ms=latency_ms,
        input_tokens=reply.input_tokens if reply else None,
        output_tokens=reply.output_tokens if reply else None,
    )
