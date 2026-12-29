"""Runs every golden case through the feature and saves each answer."""

from collections.abc import Callable
from hashlib import sha256

from .feature import classify
from .golden import Case, Dataset
from .llm import Model, ModelUnavailable
from .models import Status
from .prompts import Prompt
from .scoring import judge_name, judge_summary, score
from .store import RunInfo, Store

GIVE_UP_AFTER = 3


class RunError(Exception):
    """The run could not be completed."""


def dataset_hash(dataset: Dataset) -> str:
    codes = sorted(f"{c.id}:{c.answer_hash}" for c in dataset.usable)
    return sha256("\n".join(codes).encode()).hexdigest()[:12]


def run_all(
    prompt: Prompt,
    dataset: Dataset,
    dataset_name: str,
    model: Model,
    judge: Model | None,
    store: Store,
    progress: Callable[[str], None] = lambda text: None,
) -> int:
    """Run and score every case that has a right answer. Returns the run's ID."""
    cases = dataset.usable
    if not cases:
        raise RunError(f"{dataset_name} has no cases with a right answer yet")
    run_id = store.start_run(
        RunInfo(
            prompt_id=prompt.id,
            prompt_hash=prompt.content_hash,
            model=model.name,
            judge=judge_name(judge) if judge else "none",
            dataset=dataset_name,
            dataset_hash=dataset_hash(dataset),
            checked_cases=sum(c.checked_by_person for c in cases),
        )
    )
    try:
        _answer_and_judge(run_id, prompt, cases, model, judge, store, progress)
    except ModelUnavailable as exc:
        raise RunError(
            f"run {run_id} paused: {exc}. The answers so far are saved. "
            "Run the same command again to continue"
        ) from exc
    store.finish_run(run_id)
    return run_id


def _answer_and_judge(
    run_id: int,
    prompt: Prompt,
    cases: list[Case],
    model: Model,
    judge: Model | None,
    store: Store,
    progress: Callable[[str], None],
) -> None:
    done = []
    for number, case in enumerate(cases, 1):
        scored = score(case, classify(case.email, prompt, model))
        store.save_case(run_id, scored)
        done.append(scored)
        progress(f"answering {number}/{len(cases)}")
        if number == GIVE_UP_AFTER and all(c.status is Status.MODEL_ERROR for c in done):
            raise RunError(f"run {run_id} stopped, the model is not answering: {scored.error}")

    # Judged afterwards, so a pause leaves whole answers rather than half-judged ones.
    if judge:
        for number, scored in enumerate(done, 1):
            store.save_judgement(run_id, judge_summary(scored, judge))
            progress(f"judging {number}/{len(done)}")
