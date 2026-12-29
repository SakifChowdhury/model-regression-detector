"""The `regress golden` commands, where a person writes or confirms the right answers."""

import argparse
import sys
from collections import Counter
from enum import StrEnum
from pathlib import Path

from pydantic import ValidationError

from .golden import (
    Case,
    Difficulty,
    Trait,
    gaps,
    load_dataset,
    save_dataset,
    split_emails,
)
from .models import Category, Email
from .prompts import list_prompt_ids, load_prompt

DEFAULT_PATH = Path("data/golden.json")


class Stop(Exception):
    """The person asked to stop."""


def _ask(question: str) -> str:
    try:
        reply = input(question).strip()
    except (EOFError, KeyboardInterrupt) as exc:
        raise Stop from exc
    if reply == "q":
        raise Stop
    return reply


def _ask_text(label: str, current: str | None) -> str:
    hint = f" [Enter keeps: {current}]" if current else ""
    while True:
        if reply := _ask(f"{label}{hint}: ") or current:
            return reply
        print("  Please write something, or q to stop.")


def _match[E: StrEnum](options: type[E], reply: str) -> E | None:
    """Accept a number or an unmistakable start of a name."""
    members = list(options)
    if reply.isdecimal() and 1 <= int(reply) <= len(members):
        return members[int(reply) - 1]
    found = [m for m in members if reply and m.value.startswith(reply.lower())]
    return found[0] if len(found) == 1 else None


def _menu(options: type[StrEnum]) -> str:
    return "  ".join(f"{i}={m.value.replace('_', ' ')}" for i, m in enumerate(options, 1))


def _ask_choice[E: StrEnum](label: str, options: type[E], current: E | None) -> E:
    hint = f" [Enter keeps: {current}]" if current else ""
    while True:
        reply = _ask(f"{label} ({_menu(options)}){hint}: ")
        if choice := (current if not reply else _match(options, reply)):
            return choice
        print("  Please pick one from the list, or q to stop.")


def _ask_traits(current: list[Trait]) -> list[Trait]:
    now = f"Enter keeps: {', '.join(current)}; 0=none" if current else "Enter for none"
    while True:
        reply = _ask(f"Tricky because ({_menu(Trait)}), several allowed, {now}: ")
        if not reply:
            return current
        if reply == "0":
            return []
        chosen = [_match(Trait, part) for part in reply.replace(",", " ").split()]
        if all(chosen):
            return list(dict.fromkeys(t for t in chosen if t))
        print("  Use the numbers from the list, such as: 1 3")


def _ask_answer(case: Case) -> Case:
    """Ask for every answer field. The person's replies are what makes the case trusted."""
    fields = {
        "category": _ask_choice("Category", Category, case.category),
        "summary": _ask_text("Ideal one-sentence summary", case.summary),
        "difficulty": _ask_choice("Difficulty", Difficulty, case.difficulty),
        "traits": _ask_traits(case.traits),
        "why": _ask_text("Why this case matters", case.why),
        "checked_by_person": True,
    }
    return Case.model_validate(case.model_dump() | fields)


def _show_case(case: Case, position: str) -> None:
    print(f"\n{'=' * 70}\n{case.id}  ({position})")
    print(f"Subject: {case.email.subject}\n\n{case.email.body}\n{'-' * 70}")


def review(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.file)
    todo = [c for c in dataset.cases if not c.checked_by_person or args.all]
    if args.id:
        todo = [c for c in dataset.cases if c.id == args.id]
        if not todo:
            print(f"error: no case {args.id}", file=sys.stderr)
            return 2
    if not todo:
        print("Nothing to review. Add emails with: regress golden add")
        return 0
    print("Type q at any question to stop. Finished cases are already saved.")
    try:
        for number, case in enumerate(todo, 1):
            _show_case(case, f"{number} of {len(todo)}")
            if _ask("Enter to answer, s to skip: ") == "s":
                continue
            dataset = dataset.with_case(_ask_answer(case))
            save_dataset(dataset, args.file)
            print(f"Saved {case.id}.")
    except Stop:
        print("\nStopped.")
    return status(args)


def _ask_email() -> Email:
    print("\nNew email. Type or paste it, then a line with only END. Type q to stop.")
    subject = _ask("Subject (may be empty): ")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt) as exc:
            raise Stop from exc
        if line.strip() == "q" and not lines:
            raise Stop
        if line.strip() == "END":
            if "\n".join(lines).strip():
                return Email(subject=subject, body="\n".join(lines))
            print("  The email is empty. Write something first.")
            continue
        lines.append(line)


def add(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.file)
    try:
        while True:
            email = _ask_email()
            if dataset.contains(email):
                print("This email is already in the dataset.")
                continue
            case = _ask_answer(Case(id=dataset.next_id(), email=email))
            dataset = dataset.with_case(case)
            save_dataset(dataset, args.file)
            print(f"Saved {case.id}. Now {len(dataset.cases)} cases.")
    except Stop:
        print("\nStopped.")
    return status(args)


def import_emails(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.file)
    try:
        emails = split_emails(args.emails.read_text(encoding="utf-8-sig"))
    except ValidationError:
        print("error: one of the emails has a subject but no body", file=sys.stderr)
        return 2
    added = 0
    for email in emails:
        if not dataset.contains(email):
            dataset = dataset.with_case(Case(id=dataset.next_id(), email=email))
            added += 1
    save_dataset(dataset, args.file)
    print(f"Added {added} emails, skipped {len(emails) - added} already there.")
    print("They need answers from a person: regress golden review")
    return 0


def status(args: argparse.Namespace) -> int:
    dataset = load_dataset(args.file)
    checked = sum(c.checked_by_person for c in dataset.cases)
    print(f"\n{args.file}: {len(dataset.cases)} cases, {checked} checked by a person")
    for label, values in (
        ("category", [c.category for c in dataset.cases]),
        ("difficulty", [c.difficulty for c in dataset.cases]),
        ("tricky", [t for c in dataset.cases for t in c.traits]),
    ):
        counts = Counter(value or "no answer yet" for value in values)
        print(f"  {label}: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "none"))
    for prompt_id in list_prompt_ids(args.prompts_dir):
        for example in load_prompt(prompt_id, args.prompts_dir).examples:
            if dataset.contains(example.email):
                print(f"  WARNING: an example in prompt {prompt_id} is also a test case")
    if missing := gaps(dataset):
        print("Still missing:")
        for item in missing:
            print(f"  - {item}")
    else:
        print("Ready: nothing is missing.")
    return 0


def add_commands(commands: argparse._SubParsersAction) -> None:
    golden = commands.add_parser("golden", help="write and check the trusted test cases")
    actions = golden.add_subparsers(required=True, metavar="action")

    def action(name: str, run, text: str) -> argparse.ArgumentParser:
        sub = actions.add_parser(name, help=text, description=text)
        sub.add_argument("--file", type=Path, default=DEFAULT_PATH)
        sub.add_argument("--prompts-dir", type=Path, default=Path("prompts"))
        sub.set_defaults(run=run)
        return sub

    action("status", status, "count the cases and list what is missing")
    action("add", add, "write new cases, one at a time")
    sub = action("import", import_emails, "add emails from a text file, to be answered later")
    sub.add_argument("emails", type=Path, help="emails separated by lines holding only ---")
    sub = action("review", review, "show one case at a time to write or confirm the answer")
    sub.add_argument("--all", action="store_true", help="include cases already checked")
    sub.add_argument("--id", help="review only this case")
