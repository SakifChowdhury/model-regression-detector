"""The commands that run the golden cases and look at the results."""

import argparse
import sys

from .golden import load_dataset
from .journal import Journal
from .llm import Model, make_model
from .models import Status
from .prompts import load_prompt
from .runner import dataset_hash, run_all
from .scoring import ScoredCase, agreement, by_category, total
from .settings import Settings
from .store import Run, Store


def make_judge(spec: str, timeout_s: float) -> Model | None:
    return None if spec == "none" else make_model(spec, timeout_s)


def show_progress(text: str) -> None:
    if sys.stderr.isatty():
        print(f"\r{text}   ", end="", file=sys.stderr, flush=True)


def _print_run(run: Run, cases: list[ScoredCase]) -> None:
    totals = total(cases)
    print(f"\nrun {run.id}: prompt {run.prompt_id}, model {run.model}")
    print(f"  right category: {totals.correct}/{totals.cases} ({totals.accuracy:.1f}%)")
    for category, part in by_category(cases).items():
        print(f"    {category:<10} {part.correct}/{part.cases}")
    if totals.mean_score is None:
        print("  summary score:  not judged")
    else:
        print(f"  summary score:  {totals.mean_score:.2f} of 5 ({totals.judged} judged)")
    if judge_failures := sum(c.judge_error is not None for c in cases):
        print(f"  judge failures: {judge_failures}")
    for status, count in totals.statuses.items():
        if status is not Status.OK:
            print(f"  {status}: {count}")
    print(f"  middle time:    {totals.median_latency_ms:.0f} ms per email")
    print(f"  tokens:         {'not reported' if totals.tokens is None else totals.tokens}")
    print(f"  checked by a person: {run.checked_cases} of {totals.cases} cases")


def _run(args: argparse.Namespace, settings: Settings) -> int:
    prompt = load_prompt(args.prompt, settings.prompts)
    dataset = load_dataset(settings.dataset)
    model = make_model(args.model or settings.model, settings.timeout_s)
    judge = make_judge(args.judge or settings.judge, settings.timeout_s)
    if skipped := len(dataset.cases) - len(dataset.usable):
        print(f"Skipping {skipped} cases that have no right answer yet.")
    failed = False
    names = (model.name, judge.name if judge else None)
    work = ("run", prompt.content_hash, dataset_hash(dataset), *names, args.repeat)
    with Journal(settings.unfinished, *work) as journal, Store(settings.database) as store:
        if journal.found:
            print(f"Continuing: {journal.found} answers are already saved.")
        model = journal.wrap(model)
        judge = journal.wrap(judge) if judge else None
        for _ in range(args.repeat):
            run_id = run_all(
                prompt, dataset, settings.dataset.name, model, judge, store, show_progress
            )
            cases = store.cases(run_id)
            _print_run(store.run(run_id), cases)
            failed |= any(c.status is Status.MODEL_ERROR for c in cases)
    return 1 if failed else 0


def _runs(args: argparse.Namespace, settings: Settings) -> int:
    with Store(settings.database) as store:
        runs = store.runs()
        if not runs:
            print("No runs yet. Start one with: uv run regress run --prompt v1")
            return 0
        print(f"{'run':>4}  {'started (UTC)':<16}  {'prompt':<12}  {'right':>6}  summary  model")
        for run in runs:
            totals = total(store.cases(run.id))
            mean_score = "-" if totals.mean_score is None else f"{totals.mean_score:.2f}"
            print(
                f"{run.id:>4}  {run.started_at:%Y-%m-%d %H:%M}  {run.prompt_id:<12}  "
                f"{totals.accuracy:>5.1f}%  {mean_score:>7}  {run.model}"
                f"{'' if run.finished_at else '  (not finished)'}"
            )
    return 0


def _ask_score() -> str:
    while True:
        try:
            reply = input("Your score 1-5: ").strip()
        except EOFError:
            return "q"
        if reply in {"1", "2", "3", "4", "5", "s", "q"}:
            return reply


def _rate(args: argparse.Namespace, settings: Settings) -> int:
    with Store(settings.database) as store:
        store.run(args.run_id)
        judged = {
            c.case_id: (c, c.summary_score)
            for c in store.cases(args.run_id)
            if c.summary_score is not None
        }
        rated = store.ratings(args.run_id)
        todo = [case for case_id, (case, _) in judged.items() if case_id not in rated]
        print("Score each summary from 1 (wrong) to 5 (says it all). s skips, q stops.")
        for number, case in enumerate(todo, 1):
            print(f"\n{'=' * 70}\n{case.case_id}  ({number} of {len(todo)})")
            print(f"Subject: {case.subject}\n\n{case.body}\n{'-' * 70}")
            print(f"Ideal:   {case.expected_summary}\nSummary: {case.summary}")
            reply = _ask_score()
            if reply == "q":
                break
            if reply != "s":
                store.save_rating(args.run_id, case.case_id, int(reply))
        # Shown only at the end, so the other scores can't influence the person's.
        ratings = store.ratings(args.run_id)
    result = agreement([(person, judged[case_id][1]) for case_id, person in ratings.items()])
    if result is None:
        print("\nNo summaries have both a person's score and a model's score.")
        return 0
    print(f"\nJudge against person, {result.pairs} summaries:")
    print(f"  same score:    {result.exact}/{result.pairs}")
    print(f"  within 1:      {result.within_one}/{result.pairs}")
    print(f"  judge is on average {result.judge_minus_person:+.2f} compared with the person")
    return 0


def count(text: str) -> int:
    if not 1 <= int(text) <= 50:
        raise argparse.ArgumentTypeError("must be from 1 to 50")
    return int(text)


def add_commands(commands: argparse._SubParsersAction) -> None:
    cmd = commands.add_parser(
        "run",
        help="run and score every golden case",
        description="Exit code: 0 done, 1 some emails got no reply, 2 could not run.",
    )
    cmd.add_argument("--prompt", required=True, help="prompt version, such as v1")
    cmd.add_argument("--model", help="use this model instead of the one in the settings")
    cmd.add_argument("--judge", help="use this judge instead of the one in the settings, or none")
    cmd.add_argument("--repeat", type=count, default=1, help="run it this many times")
    cmd.set_defaults(run=_run)

    cmd = commands.add_parser("runs", help="list the saved runs")
    cmd.set_defaults(run=_runs)

    cmd = commands.add_parser("rate", help="score summaries yourself and compare with the judge")
    cmd.add_argument("run_id", type=int)
    cmd.set_defaults(run=_rate)
