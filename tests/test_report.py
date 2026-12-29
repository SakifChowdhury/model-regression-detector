import re
import sqlite3

import pytest
from conftest import ROOT, write_settings
from test_compare import cases, demo, run

from regression_detector.compare import Drift, compare
from regression_detector.report import render, save_report
from regression_detector.settings import load_settings


def make(tmp_path, old, new, trend=None, **new_run):
    settings = load_settings(write_settings(tmp_path))
    drift = Drift(runs=1, needed=7, limit=80, average=None)
    result = compare(run(1), old, run(2, **new_run), new, [old], drift, settings)
    return result, trend or [(run(1), 100.0), (run(2), 90.0)]


def test_report_numbers_match_the_database(tmp_path, capsys):
    for prompt in ("good", "damaged"):
        demo(tmp_path, "run", "--prompt", prompt)
    assert demo(tmp_path, "compare", "2") == 1
    page = (tmp_path / "runs" / "reports" / "run-2-against-1.html").read_text(encoding="utf-8")

    # Plain SQL, so a mistake in our own adding up can't hide in both places.
    with sqlite3.connect(tmp_path / "runs" / "results.db") as db:
        for run_id in (1, 2):
            count = "SELECT sum(correct), count(*) FROM results WHERE run_id = ?"
            right, everything = db.execute(count, (run_id,)).fetchone()
            assert f"{right}/{everything} ({100 * right / everything:.1f}%)" in page
            assert f": {100 * right / everything:.1f}%'" in page  # the dot in the chart
            groups = db.execute(
                "SELECT expected_category, sum(correct), count(*) FROM results "
                "WHERE run_id = ? GROUP BY 1",
                (run_id,),
            )
            for name, right, everything in groups:
                row = re.search(f"<td>{name.capitalize()}</td>.*?</tr>", page)
                assert f"{right}/{everything} (" in row[0]
        worse = db.execute(
            "SELECT b.case_id FROM results a JOIN results b USING (case_id) "
            "WHERE a.run_id = 1 AND b.run_id = 2 AND a.correct AND NOT b.correct ORDER BY 1"
        ).fetchall()
    section = page.split("Answers that got worse")[1].split("<h2>")[0]
    assert section.startswith(f" ({len(worse)})")
    assert re.findall("<h3>(.*?)</h3>", section) == [case_id for (case_id,) in worse]

    log = (tmp_path / "runs" / "alerts.log").read_text(encoding="utf-8")
    assert "CRITICAL: prompt damaged (run 2)" in log
    assert "CRITICAL: prompt damaged (run 2)" in capsys.readouterr().out


def test_emails_and_answers_cannot_inject_html(tmp_path):
    bad = "<script>alert(1)</script>'\""
    old = cases(count=4, subject=bad, body=bad, expected_summary=bad)
    new = cases(count=4, wrong=[0], subject=bad, body=bad, expected_summary=bad, summary=bad)
    broken = {"status": "bad_output", "category": None, "summary": None, "correct": False}
    new[1] = new[1].model_copy(update=broken | {"error": bad, "raw_output": bad})
    evil = run(2, prompt_id=bad, model=bad)
    result, trend = make(tmp_path, old, new, [(run(1), 100.0), (evil, 50.0)], prompt_id=bad)
    page = render(result, trend)
    assert "<script>alert" not in page
    assert page.count("<script>") == 1
    assert "&lt;script&gt;alert(1)" in page


@pytest.mark.parametrize("accuracy", [0.0, 100.0])
@pytest.mark.parametrize("runs", [1, 2, 45])
def test_chart_stays_inside_its_box(tmp_path, accuracy, runs):
    result, _ = make(tmp_path, cases(), cases())
    page = render(result, [(run(i + 1), accuracy) for i in range(runs)])
    dots = re.findall(r"class='dot' cx='([\d.]+)' cy='([\d.-]+)'", page)
    assert len(dots) == min(runs, 30)
    assert all(44 <= float(x) <= 836 and 24 <= float(y) <= 244 for x, y in dots)


def test_no_change_and_different_scores(tmp_path):
    result, trend = make(tmp_path, cases(scores=5), cases(scores=2))
    page = render(result, trend)
    assert "Answers that got worse (0)" in page
    assert "a much worse summary (100)" in page
    assert "5.00 -&gt; 2.00" in page


def test_a_stand_in_is_never_shown_as_a_real_model(tmp_path):
    result, trend = make(tmp_path, cases(), cases(), model="wordmatch")
    assert "not an AI model" in render(result, trend)
    result, trend = make(tmp_path, cases(), cases(), model="openrouter:x:free")
    assert "not an AI model" not in render(result, trend)


def test_saved_name_says_which_runs(tmp_path):
    result, trend = make(tmp_path, cases(), cases())
    assert save_report(result, trend, tmp_path / "new" / "r").name == "run-2-against-1.html"


def test_demo_data_never_claims_to_be_checked():
    assert '"checked_by_person": true' not in (ROOT / "demo" / "cases.json").read_text()
