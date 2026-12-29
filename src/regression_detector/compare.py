"""Compares a new run with a baseline and decides how serious any damage is."""

from dataclasses import dataclass
from enum import StrEnum
from math import comb
from statistics import mean

from .models import Category, Status
from .scoring import ScoredCase, Totals, by_category, total
from .settings import Settings
from .store import Run, Store

# Older repeats are ignored. An online model can change without notice, and one odd old run would
# otherwise make every later drop look normal.
LATEST_REPEATS = 10


class CompareError(Exception):
    """These runs can't be compared fairly."""


class Level(StrEnum):
    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True)
class Pair:
    """The same case in both runs."""

    old: ScoredCase
    new: ScoredCase


@dataclass(frozen=True)
class Drift:
    """The average of the latest runs. Empty until there are enough of them."""

    runs: int
    needed: int
    limit: float
    average: float | None

    @property
    def too_low(self) -> bool:
        return self.average is not None and self.average < self.limit


@dataclass(frozen=True)
class Comparison:
    baseline: Run
    candidate: Run
    level: Level
    reasons: list[str]
    old: Totals
    new: Totals
    categories: dict[Category, tuple[Totals, Totals]]
    got_worse: list[Pair]
    got_better: list[Pair]
    worse_summaries: list[Pair]  # right category both times, but a much lower summary score
    not_compared: int  # cases that are in only one run, or whose right answer was edited
    repeats: int  # how many of the latest runs of exactly the baseline were looked at
    spread: float | None  # how far those repeats differ, in points; None with fewer than two
    drift: Drift

    @property
    def drop(self) -> float:
        """Points lost. Negative means the new run is better."""
        return _drop(self.old, self.new)

    @property
    def luck(self) -> float:
        """The chance of flips at least this lopsided if both versions were equally good."""
        return sign_test(len(self.got_worse), len(self.got_better))


def _drop(old: Totals, new: Totals) -> float:
    # Rounded so that a drop of exactly 3 can't become 3.0000000001 and raise a false alarm.
    return round(old.accuracy - new.accuracy, 6)


def sign_test(worse: int, better: int) -> float:
    """Like asking: how often would this many coin tosses land this unevenly, either way?"""
    n = worse + better
    tail = sum(comb(n, k) for k in range(min(worse, better) + 1)) / 2**n
    return min(1.0, 2 * tail)


def _spread(values: list[float]) -> float | None:
    return round(max(values) - min(values), 6) if len(values) > 1 else None


def _score_drop_percent(pairs: list[Pair]) -> float | None:
    """How far summary scores fell, as a percent of the 1-5 scale."""
    both = [
        (p.old.summary_score, p.new.summary_score)
        for p in pairs
        if p.old.summary_score is not None and p.new.summary_score is not None
    ]
    if not both:
        return None
    return round(100 * mean(old - new for old, new in both) / 4, 6)


def compare(
    baseline: Run,
    old_cases: list[ScoredCase],
    candidate: Run,
    new_cases: list[ScoredCase],
    repeats: list[list[ScoredCase]],
    drift: Drift,
    settings: Settings,
) -> Comparison:
    """`repeats` holds the results of the latest runs that are exactly the baseline."""
    for run, cases in ((baseline, old_cases), (candidate, new_cases)):
        if run.finished_at is None:
            raise CompareError(f"run {run.id} was not finished")
        # No reply says something about this PC, not about the prompt.
        if silent := sum(c.status is Status.MODEL_ERROR for c in cases):
            raise CompareError(f"run {run.id} got no reply for {silent} emails; run it again")

    old_by_id = {c.case_id: c for c in old_cases}
    pairs = [
        Pair(old, new)
        for new in new_cases
        if (old := old_by_id.get(new.case_id)) and old.case_hash == new.case_hash
    ]
    if not pairs:
        raise CompareError(f"runs {baseline.id} and {candidate.id} have no test cases in common")
    old, new = total([p.old for p in pairs]), total([p.new for p in pairs])
    shared = {p.new.case_id for p in pairs}
    repeated = [[c for c in cases if c.case_id in shared] for cases in repeats]
    spread = _spread([total(cases).accuracy for cases in repeated])

    level, reasons = Level.OK, []
    drop = _drop(old, new)
    if drop > settings.critical_drop:
        level = Level.CRITICAL
        reasons.append(f"accuracy fell {drop:.1f} points (limit {settings.critical_drop:g})")
    elif drop > settings.warn_drop:
        level = Level.WARNING
        reasons.append(f"accuracy fell {drop:.1f} points (warning above {settings.warn_drop:g})")
    if level is not Level.OK and spread is not None and drop <= spread:
        # Never silence a critical drop completely: it may still be real.
        level = Level.WARNING if level is Level.CRITICAL else Level.OK
        reasons.append(f"but repeats of the baseline alone differ by {spread:.1f} points")

    warnings = []
    old_groups, new_groups = (
        by_category([p.old for p in pairs]),
        by_category([p.new for p in pairs]),
    )
    categories = {name: (old_groups[name], new_groups[name]) for name in old_groups}
    for name, (before, after) in categories.items():
        # Damage to one category can be hidden in the overall number. One lost case is not enough,
        # because in a small category a single case is already a big percentage.
        lost = before.correct - after.correct
        usual = _spread([by_category(cases)[name].accuracy for cases in repeated]) or 0
        fell = _drop(before, after)
        if lost >= 2 and fell > max(settings.critical_drop, usual):
            warnings.append(f"{name} fell {fell:.1f} points ({before.correct} to {after.correct})")

    same_judge = baseline.judge == candidate.judge
    score_drop = _score_drop_percent(pairs) if same_judge else None
    if score_drop is not None and score_drop > settings.warn_drop:
        # Only ever a warning: the judge is a model too, and can be wrong.
        warnings.append(f"summary scores fell by {score_drop:.1f}% of the scale")
    if drift.too_low:
        warnings.append(
            f"slow drift: the last {drift.runs} runs average {drift.average:.1f}%, "
            f"below {drift.limit:g}%"
        )
    if warnings and level is Level.OK:
        level = Level.WARNING

    return Comparison(
        baseline=baseline,
        candidate=candidate,
        level=level,
        reasons=reasons + warnings,
        old=old,
        new=new,
        categories=categories,
        got_worse=[p for p in pairs if p.old.correct and not p.new.correct],
        got_better=[p for p in pairs if p.new.correct and not p.old.correct],
        worse_summaries=[p for p in pairs if same_judge and _much_worse_summary(p)],
        not_compared=len(old_by_id.keys() | {c.case_id for c in new_cases}) - len(pairs),
        repeats=len(repeats),
        spread=spread,
        drift=drift,
    )


def _much_worse_summary(pair: Pair) -> bool:
    before, after = pair.old.summary_score, pair.new.summary_score
    if before is None or after is None or not (pair.old.correct and pair.new.correct):
        return False
    return before - after >= 2


def _all_replied(cases: list[ScoredCase]) -> bool:
    return not any(c.status is Status.MODEL_ERROR for c in cases)


def history(store: Store, run: Run) -> list[tuple[Run, float]]:
    """Accuracy of this run and those before it on the same test cases, oldest first.

    Runs already judged critical are left out: that change was blocked, so it never went live.
    """
    found = []
    for past in store.runs():
        if past.id > run.id or past.finished_at is None or past.dataset_hash != run.dataset_hash:
            continue
        if past.verdict == Level.CRITICAL and past.id != run.id:
            continue
        cases = store.cases(past.id)
        if _all_replied(cases):
            found.append((past, total(cases).accuracy))
    return found


def measure_drift(accuracies: list[float], settings: Settings) -> Drift:
    latest = accuracies[-settings.drift_runs :]
    enough = len(latest) == settings.drift_runs
    return Drift(
        runs=len(latest),
        needed=settings.drift_runs,
        limit=settings.drift_limit,
        average=mean(latest) if enough else None,
    )


def compare_runs(
    store: Store, baseline_id: int, candidate_id: int, settings: Settings
) -> Comparison:
    """Compare two saved runs and record the verdict."""
    if baseline_id == candidate_id:
        raise CompareError("a run can't be compared with itself")
    baseline, candidate = store.run(baseline_id), store.run(candidate_id)
    # The candidate is what is being judged, so it can't also say what is normal.
    same = [r for r in store.runs() if r.finished_at and r.repeats(baseline) and r != candidate]
    repeats = [cases for run in same if _all_replied(cases := store.cases(run.id))]
    repeats = repeats[-LATEST_REPEATS:]
    result = compare(
        baseline,
        store.cases(baseline.id),
        candidate,
        store.cases(candidate.id),
        repeats,
        measure_drift([accuracy for _, accuracy in history(store, candidate)], settings),
        settings,
    )
    store.save_verdict(candidate.id, result.level)
    return result


def find_baseline(store: Store, candidate: Run, prompt_hash: str, model_name: str) -> Run:
    """The latest finished run of the baseline prompt and model on the same test cases."""
    for run in reversed(store.runs()):
        if (
            run.id != candidate.id
            and run.finished_at
            and (run.prompt_hash, run.model) == (prompt_hash, model_name)
            and run.dataset_hash == candidate.dataset_hash
            and _all_replied(store.cases(run.id))
        ):
            return run
    raise CompareError(
        "there is no complete baseline run on the same test cases; run the baseline prompt first"
    )
