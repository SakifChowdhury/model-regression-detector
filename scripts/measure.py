"""Measures the alarm itself: how many planted regressions it catches, and how often it cries wolf.

Uses the made-up demo emails and the word-matching stand-in, not an AI model. The stand-in answers
at random for a share of the emails, to imitate a model that varies by chance.

    uv run python scripts/measure.py

The table is also saved in scripts/measure_result.txt. The README's numbers come from there.
"""

import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from regression_detector.compare import Level, compare_runs
from regression_detector.golden import load_dataset
from regression_detector.prompts import Prompt, load_prompt
from regression_detector.runner import run_all
from regression_detector.scoring import total
from regression_detector.settings import load_settings
from regression_detector.store import Store
from regression_detector.wordmatch import WordMatch

ROOT = Path(__file__).parent.parent
SETTINGS = load_settings(ROOT / "demo" / "regress.yaml")
DATASET = load_dataset(SETTINGS.dataset)
GOOD = load_prompt("good", SETTINGS.prompts)
NOISE_PERCENT = (0, 5, 10)
RESULT = ROOT / "scripts" / "measure_result.txt"
TRIALS = 40  # per kind of change and noise level
BASELINE_RUNS = 5
IN_MEMORY = Path(":memory:")  # SQLite's name for a database that is never written to disk


def planted() -> dict[str, Prompt]:
    """The good prompt, damaged in different ways."""
    lines = {name: f"- {name}: " for name in ("billing", "technical", "account")}

    def change(edit) -> Prompt:
        system = edit(GOOD.system)
        assert system != GOOD.system
        return GOOD.model_copy(update={"system": system})

    def drop_line(start: str):
        return lambda text: "\n".join(x for x in text.splitlines() if not x.startswith(start))

    def keep_words(start: str, number: int):
        def edit(text: str) -> str:
            pattern = re.escape(start) + r"(.+)"
            return re.sub(pattern, lambda m: start + ", ".join(m[1].split(", ")[:number]), text)

        return edit

    damaged = {f"{name} line deleted": change(drop_line(s)) for name, s in lines.items()}
    damaged |= {f"{name} cut to 3 words": change(keep_words(s, 3)) for name, s in lines.items()}
    damaged |= {f"{name} cut to 6 words": change(keep_words(s, 6)) for name, s in lines.items()}
    damaged["billing and account swapped"] = change(
        lambda t: (
            t.replace("- billing:", "- x:")
            .replace("- account:", "- billing:")
            .replace("- x:", "- account:")
        )
    )
    damaged["demo prompt 'damaged'"] = load_prompt("damaged", SETTINGS.prompts)
    return damaged


def levels(candidate: Prompt, noise: float, seed: int) -> list[Level]:
    """Verdicts on this prompt, each against its own freshly measured baseline."""
    found = []
    for trial in range(TRIALS if noise else 1):  # without noise every trial is the same
        model = WordMatch(noise, seed=seed * 1000 + trial)
        with Store(IN_MEMORY) as store:
            for _ in range(BASELINE_RUNS):
                baseline_id = run_all(GOOD, DATASET, "demo", model, None, store)
            run_id = run_all(candidate, DATASET, "demo", model, None, store)
            found.append(compare_runs(store, baseline_id, run_id, SETTINGS).level)
    return found


def true_accuracy(prompt: Prompt) -> float:
    with Store(IN_MEMORY) as store:
        run_id = run_all(prompt, DATASET, "demo", WordMatch(), None, store)
        return total(store.cases(run_id)).accuracy


def measure(seed: int, name: str, prompt: Prompt) -> str:
    """One row of the table. The seed makes it come out the same every time."""
    row = f"{name:<30}{true_accuracy(GOOD) - true_accuracy(prompt):>10.1f}"
    for noise in NOISE_PERCENT:
        found = levels(prompt, noise, seed)
        critical = found.count(Level.CRITICAL)
        alarms = len(found) - found.count(Level.OK)
        row += f"{f'{critical} / {alarms} of {len(found)}':>16}"
    return row


def main() -> None:
    reworded = load_prompt("reworded", SETTINGS.prompts)
    changes = {"nothing changed": GOOD, "harmless rewording": reworded} | planted()
    noises = "".join(f"{f'{n}% noise':>16}" for n in NOISE_PERCENT)
    lines = [
        f"{len(DATASET.usable)} made-up emails, word-matching stand-in, not an AI model.",
        f"{TRIALS} trials with noise, 1 without. {BASELINE_RUNS} baseline runs in each.",
        "Each cell: critical / any alarm",
        "",
        f"{'change':<30}{'true drop':>10}{noises}",
    ]
    print("\n".join(lines))
    with ProcessPoolExecutor(max_workers=3) as pool:
        for row in pool.map(measure, range(len(changes)), changes, changes.values()):
            print(row, flush=True)
            lines.append(row)
    RESULT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
