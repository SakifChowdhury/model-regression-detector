"""The commands that compare runs."""

import argparse

from .alerts import alert_text
from .compare import Comparison, Level, Pair, compare_runs, find_baseline
from .llm import make_model
from .prompts import load_prompt
from .settings import Settings
from .store import Store


def _print_pairs(title: str, pairs: list[Pair]) -> None:
    if pairs:
        print(f"\n{title}")
    for pair in pairs:
        text = " ".join(f"{pair.new.subject} {pair.new.body}".split())
        old, new = (c.category or c.status for c in (pair.old, pair.new))
        print(f"  {pair.new.case_id}  {old} -> {new} (right: {pair.new.expected_category})")
        print(f"      {text[:90]}")


def print_comparison(result: Comparison) -> None:
    print(alert_text(result))
    print("\nPer category:")
    for name, (old, new) in result.categories.items():
        print(f"  {name:<10} {old.correct}/{old.cases} -> {new.correct}/{new.cases}")
    _print_pairs("From right to wrong:", result.got_worse)
    _print_pairs("From wrong to right:", result.got_better)


def _compare(args: argparse.Namespace, settings: Settings) -> int:
    with Store(settings.database) as store:
        baseline_id = args.baseline
        if baseline_id is None:
            prompt = load_prompt(settings.baseline_prompt, settings.prompts)
            model = make_model(settings.baseline_model, settings.timeout_s)
            candidate = store.run(args.run_id)
            baseline_id = find_baseline(store, candidate, prompt.content_hash, model.name).id
        result = compare_runs(store, baseline_id, args.run_id, settings)
    print_comparison(result)
    return 1 if result.level is Level.CRITICAL else 0


def add_commands(commands: argparse._SubParsersAction) -> None:
    cmd = commands.add_parser(
        "compare",
        help="compare a run with the baseline",
        description="Exit code: 0 ok or warning, 1 critical, 2 could not compare.",
    )
    cmd.add_argument("run_id", type=int, help="the new run")
    cmd.add_argument(
        "--baseline", type=int, help="compare with this run instead of the latest baseline run"
    )
    cmd.set_defaults(run=_compare)
