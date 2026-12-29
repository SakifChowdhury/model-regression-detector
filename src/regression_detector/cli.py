"""The `regress` command."""

import argparse
import os
import sys
from pathlib import Path

from pydantic import ValidationError

from .feature import classify
from .llm import DEFAULT_MODEL, DEFAULT_TIMEOUT_S, make_model
from .models import Email, Result, Status
from .prompts import PromptError, load_prompt


def parse_email(text: str) -> Email:
    """Read an email whose first line may be 'Subject: ...'."""
    first, _, rest = text.lstrip().partition("\n")
    if first.lower().startswith("subject:"):
        return Email(subject=first[len("subject:") :].strip(), body=rest)
    return Email(body=text)


def _positive(text: str) -> float:
    value = float(text)
    if not 0 < value < float("inf"):
        raise argparse.ArgumentTypeError("must be a number above 0")
    return value


def _show(result: Result) -> None:
    print(f"prompt:   {result.prompt_id}")
    print(f"model:    {result.model}")
    if result.model == "fake":
        print("          (fixed answer: the email was not really read)")
    print(f"status:   {result.status}")
    if result.answer:
        print(f"category: {result.answer.category}")
        print(f"summary:  {result.answer.summary}")
    else:
        print(f"error:    {result.error}")
        if result.raw_output is not None:
            print(f"reply:    {result.raw_output!r}")
    print(f"time:     {result.latency_ms:.0f} ms")
    if result.input_tokens is not None or result.output_tokens is not None:
        print(f"tokens:   {result.input_tokens} in, {result.output_tokens} out")


def _classify(args: argparse.Namespace) -> int:
    try:
        prompt = load_prompt(args.prompt, args.prompts_dir)
        model = make_model(args.model, args.timeout)
        email = parse_email(args.email.read_text(encoding="utf-8-sig"))
    except ValidationError:
        print(f"error: {args.email} has no message body", file=sys.stderr)
        return 2
    except (PromptError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result = classify(email, prompt, model)
    print(result.model_dump_json(indent=2)) if args.json else _show(result)
    return 0 if result.status is Status.OK else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="regress", description=__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    cmd = commands.add_parser(
        "classify",
        help="classify one email",
        description="Exit code: 0 classified, 1 the model failed, 2 wrong input.",
    )
    cmd.add_argument("email", type=Path, help="text file; first line may be 'Subject: ...'")
    cmd.add_argument("--prompt", required=True, help="prompt version, such as v1")
    cmd.add_argument(
        "--model",
        default=os.environ.get("REGRESS_MODEL", DEFAULT_MODEL),
        help="'fake' or 'ollama:<name>' (default: REGRESS_MODEL, else %(default)s)",
    )
    cmd.add_argument("--timeout", type=_positive, default=DEFAULT_TIMEOUT_S, help="seconds")
    cmd.add_argument("--prompts-dir", type=Path, default=Path("prompts"))
    cmd.add_argument("--json", action="store_true", help="print the full result as JSON")
    cmd.set_defaults(run=_classify)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Windows consoles may not default to UTF-8, and emails can be in any language.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
