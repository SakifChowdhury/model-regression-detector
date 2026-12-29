"""The `regress check` command: the gate that lets a prompt change through or blocks it."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .answers import RecordingModel, ReplayModel, SavedAnswer, load_answers, save_answers
from .compare import Level
from .compare_cli import judge_change
from .golden import load_dataset
from .journal import Journal
from .llm import Model, make_model
from .prompts import Prompt, PromptError, list_prompt_ids, load_prompt
from .run_cli import make_judge, show_progress
from .runner import dataset_hash, run_all
from .settings import Settings, load_settings
from .store import Store


class GitError(Exception):
    """The older prompts could not be read from git."""


def _git(folder: Path, *args: str) -> bytes:
    try:
        return subprocess.run(
            ["git", "-C", str(folder), *args], capture_output=True, check=True
        ).stdout
    except FileNotFoundError as exc:
        raise GitError("git is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise GitError(exc.stderr.decode(errors="replace").strip()) from exc


def prompts_at(version: str, folder: Path) -> dict[str, Prompt]:
    """The prompts as they were in another git version, such as main."""
    commit = _git(folder, "rev-parse", "--verify", "--end-of-options", f"{version}^{{commit}}")
    names = _git(folder, "ls-tree", "--name-only", commit.decode().strip(), "./").decode()
    with TemporaryDirectory() as temporary:
        for name in names.splitlines():
            if name.endswith(".yaml"):
                content = _git(folder, "show", f"{commit.decode().strip()}:./{name}")
                (Path(temporary) / name).write_bytes(content)
        old = Path(temporary)
        return {prompt_id: load_prompt(prompt_id, old) for prompt_id in list_prompt_ids(old)}


def settings_at(version: str, path: Path) -> Settings:
    """The settings as they were in another git version."""
    content = _git(path.parent, "show", "--end-of-options", f"{version}:./{path.name}")
    with TemporaryDirectory() as temporary:
        old = Path(temporary) / path.name
        old.write_bytes(content)
        return load_settings(old)


def changed(now: dict[str, Prompt], before: dict[str, Prompt]) -> list[Prompt]:
    """Prompts that are new, or whose text differs. Notes such as the date don't count."""
    return [
        prompt
        for prompt_id, prompt in now.items()
        if prompt_id not in before or before[prompt_id].content_hash != prompt.content_hash
    ]


def _check(args: argparse.Namespace, settings: Settings) -> int:
    now = {name: load_prompt(name, settings.prompts) for name in list_prompt_ids(settings.prompts)}
    if args.prompt:
        before, old = now, settings
        to_check = [load_prompt(name, settings.prompts) for name in args.prompt]
    else:
        # The baseline settings come from the old version too. Otherwise a change could move the
        # baseline along with the model, and would only be compared with itself.
        before = prompts_at(args.against, settings.prompts)
        old = settings_at(args.against, args.settings)
        # So do the limits: loosening them can't help the change that loosens them.
        limits = ("warn_drop", "critical_drop", "drift_runs", "drift_limit")
        settings = settings.model_copy(update={name: getattr(old, name) for name in limits})
        to_check = changed(now, before)
        current = load_prompt(settings.baseline_prompt, settings.prompts)
        if settings.model != old.baseline_model and current not in to_check:
            to_check.append(current)
    if old.baseline_prompt not in before:
        raise PromptError(f"the baseline prompt '{old.baseline_prompt}' was not found")
    baseline_prompt = before[old.baseline_prompt]
    if not to_check:
        print("OK: no prompt or model changed.")
        return 0

    saved: dict[str, SavedAnswer] = load_answers(settings.answers) if args.replay else {}
    dataset = load_dataset(settings.dataset)
    models = (
        make_model(old.baseline_model, settings.timeout_s),
        make_model(settings.model, settings.timeout_s),
        make_judge(settings.judge, settings.timeout_s),
    )
    names = [model.name if model else None for model in models]
    prompts = [prompt.content_hash for prompt in (baseline_prompt, *to_check)]
    work = ("check", *prompts, dataset_hash(dataset), *names, args.repeat, args.replay)

    levels = []
    with Journal(settings.unfinished, *work) as journal, Store(settings.database) as store:
        if journal.found:
            print(f"Continuing: {journal.found} answers are already saved.")

        def prepare(model: Model | None) -> Model | None:
            if model is None:
                return None
            if args.replay:
                return ReplayModel(model.name, saved)
            return RecordingModel(journal.wrap(model), saved)

        old_model, new_model, judge = map(prepare, models)
        assert old_model and new_model
        name = settings.dataset.name
        for _ in range(args.repeat):
            baseline_id = run_all(
                baseline_prompt, dataset, name, old_model, judge, store, show_progress
            )
        for prompt in to_check:
            run_id = run_all(prompt, dataset, name, new_model, judge, store, show_progress)
            print()
            levels.append(judge_change(store, baseline_id, run_id, settings).level)
        # Inside the journal: if this fails, the answers must still be there to continue with.
        if args.record:
            save_answers(saved, settings.answers)
            print(f"\nSaved {len(saved)} answers to {settings.answers}. Commit this file too.")
    blocked = levels.count(Level.CRITICAL)
    print(f"\n{'BLOCKED' if blocked else 'PASSED'}: {len(levels)} checked, {blocked} critical")
    return 1 if blocked else 0


def add_commands(commands: argparse._SubParsersAction, count) -> None:
    cmd = commands.add_parser(
        "check",
        help="test a changed prompt or model against the baseline and block serious damage",
        description="Exit code: 0 passed, 1 blocked, 2 could not check.",
    )
    which = cmd.add_mutually_exclusive_group(required=True)
    which.add_argument("--prompt", action="append", help="check this prompt; can be repeated")
    which.add_argument(
        "--against",
        metavar="VERSION",
        help="check every prompt that differs from this git version, such as main, "
        "and the model if that changed; the baseline is read from there too",
    )
    cmd.add_argument(
        "--repeat", type=count, default=1, help="run the baseline this often to measure chance"
    )
    source = cmd.add_mutually_exclusive_group()
    source.add_argument("--record", action="store_true", help="save the model's answers to a file")
    source.add_argument("--replay", action="store_true", help="use saved answers, not a model")
    cmd.set_defaults(run=_check)
