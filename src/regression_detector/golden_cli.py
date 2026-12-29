"""The `regress golden` commands, where a person writes or confirms the right answers."""

import argparse
import sys
from collections import Counter
from enum import StrEnum
from pathlib import Path

from .golden import (
    MAX_CASES,
    MIN_CASES,
    Case,
    Dataset,
    Difficulty,
    EmptyEmail,
    Trait,
    gaps,
    load_dataset,
    missing_kinds,
    save_dataset,
    split_emails,
)
from .models import Category, Email
from .prompts import list_prompt_ids, load_prompt
from .settings import Settings

# The same definitions the prompts give the model, so both sides follow the same rules.
CATEGORY_GUIDE = """\
Which category?
  billing    charges, invoices, refunds, plan prices
  technical  something is broken, slow, or not working as expected
  account    login, password, profile, access, closing an account
  general    anything else, such as feedback or a question before buying
  If two fit, pick the one the customer needs solved first.
"""

ADD_GUIDE = """\
Use made-up or anonymous emails: later they are sent to an online model.
For each email: paste it, type END on its own line, then answer 5 short questions.
Each email is saved as soon as you finish it. Type q to stop, and continue any day."""


class Skip(Exception):
    """The person wants to leave this case for later."""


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


def _ask_text(label: str, current: str | None, suggestion: str | None = None) -> str:
    hint = f" [Enter keeps: {current}]" if current else ""
    if suggestion and not current:
        hint, current = f" [Enter for: {suggestion}]", suggestion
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


def _ask_choice[E: StrEnum](
    label: str, options: type[E], current: E | None, *, can_skip: bool = False
) -> E:
    hint = f" [Enter keeps: {current}]" if current else ""
    if can_skip:
        hint += ", s to skip this email"
    while True:
        reply = _ask(f"{label} ({_menu(options)}){hint}: ")
        if can_skip and reply == "s":
            raise Skip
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


def _ask_answer(case: Case, *, can_skip: bool = False) -> Case:
    """Ask for every answer field. The person's replies are what makes the case trusted."""
    category = _ask_choice("Category", Category, case.category, can_skip=can_skip)
    summary = _ask_text("One sentence saying what the customer wants", case.summary)
    difficulty = _ask_choice("Difficulty", Difficulty, case.difficulty)
    traits = _ask_traits(case.traits)
    kinds = ", ".join(traits).replace("_", " ")
    suggestion = f"{category} email with {kinds}" if kinds else f"ordinary {category} email"
    fields = {
        "category": category,
        "summary": summary,
        "difficulty": difficulty,
        "traits": traits,
        "why": _ask_text("Why it is worth testing", case.why, suggestion),
        "checked_by_person": True,
    }
    return Case.model_validate(case.model_dump() | fields)


def _show_case(case: Case, position: str) -> None:
    print(f"\n{'=' * 70}\n{case.id}  ({position})")
    print(f"Subject: {case.email.subject}\n\n{case.email.body}\n{'-' * 70}")


def review(args: argparse.Namespace, settings: Settings) -> int:
    dataset = load_dataset(settings.dataset)
    todo = [c for c in dataset.cases if not c.checked_by_person or args.all]
    if args.id:
        todo = [c for c in dataset.cases if c.id == args.id]
        if not todo:
            print(f"error: no case {args.id}", file=sys.stderr)
            return 2
    if not todo:
        print("Nothing to review. Add emails with: uv run regress golden add")
        return 0
    print(CATEGORY_GUIDE)
    print("Type q at any question to stop. Finished cases are already saved.")
    try:
        for number, case in enumerate(todo, 1):
            _show_case(case, f"{number} of {len(todo)}")
            try:
                answered = _ask_answer(case, can_skip=True)
            except Skip:
                continue
            dataset = dataset.with_case(answered)
            save_dataset(dataset, settings.dataset)
            print(f"Saved {case.id}.")
    except Stop:
        print("\nStopped.")
    return status(args, settings)


def _ask_email() -> Email:
    subject = _ask("Subject (Enter if none): ")
    if subject.lower().startswith("subject:"):  # pasted together with its label
        subject = subject[len("subject:") :].strip()
    print("Email text, then END on its own line:")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt) as exc:
            raise Stop from exc
        if line.strip() == "q" and not lines:
            raise Stop
        if line.strip().upper() == "END":
            if "\n".join(lines).strip():
                return Email(subject=subject, body="\n".join(lines))
            print("  The email is empty. Write something first.")
            continue
        lines.append(line)


def _progress(dataset: Dataset) -> str:
    """One or two lines saying how far along the person is and what to write next."""
    checked = sum(c.checked_by_person for c in dataset.cases)
    text = f"{checked} of {MIN_CASES} emails done."
    if waiting := len(dataset.cases) - checked:
        text += f" {waiting} without answers yet: uv run regress golden review"
    categories, kinds = missing_kinds(dataset)
    for label, counts in (("Categories", categories), ("Tricky kinds", kinds)):
        if counts:
            needed = ", ".join(f"{n} {name.replace('_', ' ')}" for name, n in counts.items())
            text += f"\n{label} still needed: {needed}"
    return text


def add(args: argparse.Namespace, settings: Settings) -> int:
    dataset = load_dataset(settings.dataset)
    print(CATEGORY_GUIDE)
    print(ADD_GUIDE)
    try:
        while True:
            print(f"\n{'-' * 70}\n{_progress(dataset)}\n")
            email = _ask_email()
            if dataset.contains(email):
                print("This email is already in the dataset.")
                continue
            # Saved before the questions, so stopping half way doesn't lose the typed email.
            case = Case(id=dataset.next_id(), email=email)
            dataset = dataset.with_case(case)
            save_dataset(dataset, settings.dataset)
            dataset = dataset.with_case(_ask_answer(case))
            save_dataset(dataset, settings.dataset)
            print(
                f"Saved {case.id}. To change it later: uv run regress golden review --id {case.id}"
            )
    except Stop:
        print("\nStopped.")
    return status(args, settings)


def import_emails(args: argparse.Namespace, settings: Settings) -> int:
    dataset = load_dataset(settings.dataset)
    try:
        emails = split_emails(args.emails.read_text(encoding="utf-8-sig"))
    except EmptyEmail as exc:
        print(f"error: {exc}. Nothing was added", file=sys.stderr)
        return 2
    added = 0
    for email in emails:
        if not dataset.contains(email):
            dataset = dataset.with_case(Case(id=dataset.next_id(), email=email))
            added += 1
    save_dataset(dataset, settings.dataset)
    print(f"Added {added} emails, skipped {len(emails) - added} already there.")
    print("They need answers from a person: uv run regress golden review")
    return 0


def status(args: argparse.Namespace, settings: Settings) -> int:
    dataset = load_dataset(settings.dataset)
    checked = sum(c.checked_by_person for c in dataset.cases)
    print(f"\n{settings.dataset}: {len(dataset.cases)} cases, {checked} checked by a person")
    for label, values in (
        ("category", [c.category for c in dataset.cases]),
        ("difficulty", [c.difficulty for c in dataset.cases]),
        ("tricky", [t for c in dataset.cases for t in c.traits]),
    ):
        counts = Counter(value or "no answer yet" for value in values)
        print(f"  {label}: " + (", ".join(f"{k} {v}" for k, v in counts.items()) or "none"))
    for prompt_id in list_prompt_ids(settings.prompts):
        for example in load_prompt(prompt_id, settings.prompts).examples:
            if dataset.contains(example.email):
                print(f"  WARNING: an example in prompt {prompt_id} is also a test case")
    if missing := gaps(dataset):
        print("Still missing:")
        for item in missing:
            print(f"  - {item}")
    else:
        print("Ready: nothing is missing.")
    if len(dataset.cases) > MAX_CASES:
        print(f"Note: more than {MAX_CASES} cases makes each run slow.")
    return 0


def add_commands(commands: argparse._SubParsersAction) -> None:
    golden = commands.add_parser("golden", help="write and check the trusted test cases")
    actions = golden.add_subparsers(required=True, metavar="action")

    def action(name: str, run, text: str) -> argparse.ArgumentParser:
        sub = actions.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        return sub

    action("status", status, "count the cases and list what is missing")
    action("add", add, "write new cases, one at a time")
    sub = action("import", import_emails, "add emails from a text file, to be answered later")
    sub.add_argument("emails", type=Path, help="emails separated by lines holding only ---")
    sub = action("review", review, "show one case at a time to write or confirm the answer")
    sub.add_argument("--all", action="store_true", help="include cases already checked")
    sub.add_argument("--id", help="review only this case")
