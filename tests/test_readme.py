"""The README may only show numbers that a script here really produced."""

import re

from conftest import ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")
CELL = re.compile(r"(\d+) / (\d+) of (\d+)")


def saved_rows():
    """Each change's real drop, and per noise level: (blocked, alarms, trials)."""
    text = (ROOT / "scripts" / "measure_result.txt").read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        if cells := CELL.findall(line):
            name, drop = re.match(r"(.{30})\s*([\d.]+)", line).groups()
            rows[name.strip()] = float(drop), [tuple(map(int, cell)) for cell in cells]
    return rows


def test_simulation_numbers_match_the_saved_result():
    rows = saved_rows()
    unchanged = [rows.pop("nothing changed"), rows.pop("harmless rewording")]
    neutral = [name for name, (drop, _) in rows.items() if drop == 0]
    assert neutral == ["billing cut to 6 words"]
    _, neutral_cells = rows.pop(neutral[0])
    harmful = list(rows.values())

    def table_row(label, group):
        sums = [
            f"{sum(cells[i][1] for _, cells in group)} of {sum(cells[i][2] for _, cells in group)}"
            for i in range(3)
        ]
        return f"| {label} | {' | '.join(sums)} |"

    assert table_row("Harmful prompt changes that raised an alarm", harmful) in README
    assert table_row("Harmless or no change that raised an alarm", unchanged) in README

    drops = [drop for drop, _ in harmful]
    assert (
        f"The {len(harmful)} harmful changes cost between {min(drops):g} and {max(drops):g}"
        in README
    )
    missed = [drop for drop, cells in harmful if any(alarms < n for _, alarms, n in cells)]
    assert f"changes costing {max(missed):g} points or less" in README
    noisy = [cell for _, cells in unchanged for cell in cells[1:]]
    blocked, trials = sum(c[0] for c in noisy), sum(c[2] for c in noisy)
    assert f"{blocked} of {trials} was wrongly blocked" in README
    alarms, trials = (sum(c[i] for c in neutral_cells[1:]) for i in (1, 2))
    assert f"raised an alarm {alarms} times in {trials}" in " ".join(README.split())


def test_real_results_stay_empty_until_measured():
    table = README.split("## Measured results")[1].split("## Try it")[0]
    rows = [line for line in table.splitlines() if line.startswith("| ")][1:]
    assert rows
    assert all(row.endswith("| not measured yet |") for row in rows)
