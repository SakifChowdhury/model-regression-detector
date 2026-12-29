"""Says in a few lines what a comparison found."""

from datetime import UTC, datetime
from pathlib import Path

from .compare import Comparison


def headline(result: Comparison) -> str:
    return (
        f"{result.level.upper()}: prompt {result.candidate.prompt_id} (run {result.candidate.id}) "
        f"against {result.baseline.prompt_id} (run {result.baseline.id})"
    )


def chance_note(result: Comparison) -> str:
    """Says how much of the change could be random variation."""
    flips = len(result.got_worse) + len(result.got_better)
    if result.spread is None:
        note = "Normal variation is not measured yet: repeat the baseline with run --repeat 5."
    else:
        note = f"{result.repeats} runs of the baseline differ by up to {result.spread:.1f} points."
    if flips:
        odds = "less than 1%" if result.luck < 0.01 else f"about {100 * result.luck:.0f}%"
        note += (
            f" If both versions were equally good, flips this uneven would still happen "
            f"{odds} of the time."
        )
    return note


def drift_note(result: Comparison) -> str:
    drift = result.drift
    if drift.average is None:
        return f"not enough runs yet ({drift.runs} of {drift.needed})"
    return f"last {drift.runs} runs average {drift.average:.1f}% (limit {drift.limit:g}%)"


def summary_note(result: Comparison) -> str:
    def show(score: float | None) -> str:
        return "not judged" if score is None else f"{score:.2f}"

    note = f"{show(result.old.mean_score)} -> {show(result.new.mean_score)}"
    if result.baseline.judge != result.candidate.judge:
        note += " (different judges, so not compared)"
    return note


def alert_text(result: Comparison) -> str:
    old, new = result.old, result.new
    lines = [headline(result)]
    lines += [f"  - {reason}" for reason in result.reasons]
    before = f"{old.correct}/{old.cases} ({old.accuracy:.1f}%)"
    after = f"{new.correct}/{new.cases} ({new.accuracy:.1f}%)"
    lines += [
        f"  right category: {before} -> {after}",
        f"  got worse: {len(result.got_worse)}, got better: {len(result.got_better)}",
        f"  summary score: {summary_note(result)}",
        f"  chance: {chance_note(result)}",
        f"  drift: {drift_note(result)}",
    ]
    if result.not_compared:
        lines.append(f"  not compared: {result.not_compared} cases that are not the same in both")
    if result.candidate.checked_cases < new.cases:
        checked = result.candidate.checked_cases
        lines.append(f"  careful: a person checked only {checked} of these test cases")
    return "\n".join(lines)


def log_alert(text: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC\n{text}\n\n")
