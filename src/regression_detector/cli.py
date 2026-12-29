"""The `regress` command."""

import argparse
import sqlite3
import sys
from pathlib import Path

from pydantic import ValidationError

from . import check_cli, compare_cli, golden_cli, run_cli
from .check_cli import GitError
from .compare import CompareError
from .feature import classify
from .golden import GoldenError, parse_email
from .llm import ModelError, ModelSettingError, make_model
from .models import Result, Status
from .prompts import PromptError, load_prompt
from .runner import RunError
from .settings import DEFAULT_FILE, Settings, SettingsError, load_settings
from .store import StoreError

EXPECTED_ERRORS = (
    CompareError,
    GitError,
    GoldenError,
    ModelError,
    PromptError,
    RunError,
    SettingsError,
    StoreError,
    OSError,
    UnicodeDecodeError,
    sqlite3.Error,  # such as a full disk, or a file another program keeps locked
    ModelSettingError,
)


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


def _classify(args: argparse.Namespace, settings: Settings) -> int:
    prompt = load_prompt(args.prompt, settings.prompts)
    model = make_model(args.model or settings.model, settings.timeout_s)
    try:
        email = parse_email(args.email.read_text(encoding="utf-8-sig"))
    except ValidationError:
        print(f"error: {args.email} has no message body", file=sys.stderr)
        return 2
    result = classify(email, prompt, model)
    print(result.model_dump_json(indent=2)) if args.json else _show(result)
    return 0 if result.status is Status.OK else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="regress", description=__doc__)
    parser.add_argument(
        "--settings", type=Path, default=DEFAULT_FILE, help="settings file (default: %(default)s)"
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    cmd = commands.add_parser(
        "classify",
        help="classify one email",
        description="Exit code: 0 classified, 1 the model failed, 2 wrong input.",
    )
    cmd.add_argument("email", type=Path, help="text file; first line may be 'Subject: ...'")
    cmd.add_argument("--prompt", required=True, help="prompt version, such as v1")
    cmd.add_argument("--model", help="use this model instead of the one in the settings")
    cmd.add_argument("--json", action="store_true", help="print the full result as JSON")
    cmd.set_defaults(run=_classify)

    golden_cli.add_commands(commands)
    run_cli.add_commands(commands)
    compare_cli.add_commands(commands)
    check_cli.add_commands(commands, run_cli.count)
    return parser


def main(argv: list[str] | None = None) -> int:
    # Windows consoles may not default to UTF-8, and emails can be in any language.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.run(args, load_settings(args.settings))
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except EXPECTED_ERRORS as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
