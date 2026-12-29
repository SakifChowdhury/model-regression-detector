import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import ROOT, write_settings

from regression_detector import cli
from regression_detector.alerts import alert_text
from regression_detector.compare import (
    CompareError,
    Drift,
    Level,
    compare,
    measure_drift,
    sign_test,
)
from regression_detector.llm import make_model
from regression_detector.scoring import ScoredCase
from regression_detector.settings import load_settings
from regression_detector.store import Run, Store

NO_DRIFT = Drift(runs=1, needed=7, limit=80, average=None)
CATEGORIES = ["billing", "technical", "account", "general"]


def run(run_id, **changes):
    fields = {
        "id": run_id,
        "started_at": datetime.now(UTC),
        "finished_at": datetime.now(UTC),
        "verdict": None,
        "prompt_id": "p",
        "prompt_hash": "h",
        "model": "fake",
        "judge": "j",
        "dataset": "d",
        "dataset_hash": "x",
        "checked_cases": 0,
    }
    return Run.model_validate(fields | changes)


def cases(wrong=(), count=100, scores=None, **changes):
    """Cases numbered from 0, spread evenly over the categories. `wrong` lists the failures."""
    made = []
    for i in range(count):
        expected = CATEGORIES[i % 4]
        fields = {
            "case_id": f"c{i:03}",
            "case_hash": "same",
            "subject": "",
            "body": "b",
            "expected_category": expected,
            "expected_summary": "s",
            "status": "ok",
            "category": CATEGORIES[(i + 1) % 4] if i in wrong else expected,
            "summary": "s",
            "error": None,
            "raw_output": "",
            "latency_ms": 1,
            "input_tokens": None,
            "output_tokens": None,
            "correct": i not in wrong,
            "summary_score": scores,
        }
        made.append(ScoredCase.model_validate(fields | changes))
    return made


@pytest.fixture
def check(tmp_path):
    settings = load_settings(write_settings(tmp_path))

    def run_check(old, new, repeats=None, drift=NO_DRIFT, old_run=None, new_run=None):
        return compare(
            old_run or run(1), old, new_run or run(2), new, repeats or [old], drift, settings
        )

    return run_check


@pytest.mark.parametrize(
    ("lost", "level"),
    [(0, "ok"), (3, "ok"), (4, "warning"), (8, "warning"), (9, "critical"), (100, "critical")],
)
def test_limits_are_exact(check, lost, level):
    result = check(cases(), cases(wrong=range(lost)))
    assert (result.level, result.drop) == (level, lost)


def test_improvement_is_ok(check):
    result = check(cases(wrong=range(20)), cases())
    assert (result.level, result.drop, len(result.got_better)) == (Level.OK, -20, 20)


def test_flips_are_listed_even_when_the_total_is_unchanged(check):
    result = check(cases(wrong=[1, 2]), cases(wrong=[2, 3]))
    assert result.drop == 0
    assert [p.new.case_id for p in result.got_worse] == ["c003"]
    assert [p.new.case_id for p in result.got_better] == ["c001"]


def test_normal_variation_softens_the_verdict(check):
    old = cases()
    noisy = [old, cases(wrong=range(5))]
    assert check(old, cases(wrong=range(4)), noisy).level is Level.OK
    very_noisy = [old, cases(wrong=range(20))]
    result = check(old, cases(wrong=range(10)), very_noisy)
    assert result.level is Level.WARNING
    assert "repeats of the baseline alone differ by 20.0 points" in alert_text(result)


def test_damage_in_one_category_is_not_hidden_by_the_total(check):
    hidden = [0, 4, 8]  # three billing cases: 3 points overall, 12 points of billing
    result = check(cases(), cases(wrong=hidden))
    assert result.level is Level.WARNING
    assert "billing fell 12.0 points (25 to 22)" in result.reasons


def test_one_lost_case_in_a_small_category_is_not_an_alarm(check):
    result = check(cases(count=36), cases(count=36, wrong=[0]))
    assert result.drop < 3
    assert result.level is Level.OK


def test_worse_summaries_warn_but_never_block(check):
    result = check(cases(scores=5), cases(scores=1))
    assert result.level is Level.WARNING
    assert len(result.worse_summaries) == 100


def test_scores_from_different_judges_are_not_compared(check):
    result = check(cases(scores=5), cases(scores=1), new_run=run(2, judge="other"))
    assert (result.level, result.worse_summaries) == (Level.OK, [])
    assert "different judges" in alert_text(result)


def test_only_identical_cases_are_compared(check):
    old = cases(count=10)
    edited = cases(count=1, wrong=[0], case_hash="edited")
    result = check(old, edited + cases(count=12)[1:])
    assert (result.old.cases, result.not_compared, result.level) == (9, 3, Level.OK)
    with pytest.raises(CompareError, match="in common"):
        check(old, cases(case_hash="edited"))


def test_runs_that_say_nothing_about_the_prompt_are_refused(check):
    silent = cases(status="model_error", correct=False, category=None, summary=None)
    with pytest.raises(CompareError, match="run 2 got no reply for 100"):
        check(cases(), silent)
    with pytest.raises(CompareError, match="run 1 was not finished"):
        check(cases(), cases(), old_run=run(1, finished_at=None))


def test_timeouts_count_against_the_prompt(check):
    slow = cases(status="timeout", correct=False, category=None, summary=None)
    assert check(cases(), slow).level is Level.CRITICAL


def test_drift(check, tmp_path):
    settings = load_settings(write_settings(tmp_path))
    assert measure_drift([70.0] * 6, settings).average is None
    assert not measure_drift([80.0] * 7, settings).too_low
    slow = measure_drift([100.0, 82, 81, 80, 79, 79, 79, 78], settings)
    assert (slow.runs, slow.too_low) == (7, True)
    result = check(cases(), cases(), drift=slow)
    assert result.level is Level.WARNING
    assert "slow drift" in result.reasons[0]


@pytest.mark.parametrize(
    ("worse", "better", "expected"), [(0, 0, 1), (1, 1, 1), (5, 0, 0.0625), (0, 5, 0.0625)]
)
def test_sign_test(worse, better, expected):
    assert sign_test(worse, better) == expected


def demo(tmp_path, *args, model="wordmatch"):
    settings = write_settings(
        tmp_path,
        prompts=str(ROOT / "demo" / "prompts"),
        dataset=str(ROOT / "demo" / "cases.json"),
        model=model,
        baseline_prompt="good",
        baseline_model=model,
    )
    return cli.main(["--settings", str(settings), *args])


def test_damaged_prompt_is_critical_and_unchanged_or_reworded_is_not(tmp_path, capsys):
    for prompt in ("good", "good", "reworded", "damaged"):
        assert demo(tmp_path, "run", "--prompt", prompt) == 0
    capsys.readouterr()
    assert demo(tmp_path, "compare", "2") == 0
    assert capsys.readouterr().out.startswith("OK: prompt good (run 2) against good (run 1)")
    assert demo(tmp_path, "compare", "3") == 0
    assert capsys.readouterr().out.startswith("OK: prompt reworded")
    assert demo(tmp_path, "compare", "4") == 1
    out = capsys.readouterr().out
    assert out.startswith("CRITICAL: prompt damaged")
    assert "a person checked only 0 of these test cases" in out


def test_compare_mistakes_are_explained(tmp_path, capsys):
    demo(tmp_path, "run", "--prompt", "damaged")
    assert demo(tmp_path, "compare", "1") == 2
    assert "run the baseline prompt first" in capsys.readouterr().err
    assert demo(tmp_path, "compare", "1", "--baseline", "1") == 2
    assert demo(tmp_path, "compare", "9", "--baseline", "1") == 2


def test_old_repeats_stop_hiding_real_damage(tmp_path, capsys):
    demo(tmp_path, "run", "--prompt", "good", "--repeat", "11")
    with sqlite3.connect(tmp_path / "runs" / "results.db") as db:
        db.execute("UPDATE results SET correct = 0 WHERE run_id = 1")  # one terrible old run
    db.close()
    demo(tmp_path, "run", "--prompt", "damaged")
    assert demo(tmp_path, "compare", "12") == 1
    assert "10 runs of the baseline differ by up to 0.0 points" in capsys.readouterr().out


def test_a_baseline_run_without_replies_is_passed_over(tmp_path, capsys):
    demo(tmp_path, "run", "--prompt", "good", "--repeat", "2")
    with sqlite3.connect(tmp_path / "runs" / "results.db") as db:
        db.execute("UPDATE results SET status = 'model_error' WHERE run_id = 2")
    db.close()
    demo(tmp_path, "run", "--prompt", "reworded")
    assert demo(tmp_path, "compare", "3") == 0
    assert "against good (run 1)" in capsys.readouterr().out


def test_a_locked_database_is_explained(tmp_path, capsys, monkeypatch):
    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Store, "runs", locked)
    assert demo(tmp_path, "runs") == 2
    assert "database is locked" in capsys.readouterr().err


def test_blocked_runs_do_not_count_towards_drift(tmp_path, capsys):
    demo(tmp_path, "run", "--prompt", "good")
    demo(tmp_path, "run", "--prompt", "damaged", "--repeat", "2")
    demo(tmp_path, "compare", "2")
    demo(tmp_path, "compare", "3")
    demo(tmp_path, "run", "--prompt", "good")
    capsys.readouterr()
    demo(tmp_path, "compare", "4")
    assert "drift: not enough runs yet (2 of 7)" in capsys.readouterr().out


def test_wordmatch_settings():
    assert make_model("wordmatch").name == "wordmatch"
    assert make_model("wordmatch:5").name == "wordmatch:5"
    for bad in ("wordmatch:x", "wordmatch:100"):
        with pytest.raises(ValueError, match="unknown model"):
            make_model(bad)


def test_demo_prompts_exist():
    assert {p.stem for p in Path(ROOT / "demo" / "prompts").iterdir()} >= {"good", "damaged"}
