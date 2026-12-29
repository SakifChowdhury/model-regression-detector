"""Turns a comparison into one HTML file that needs nothing else to open."""

import html
from pathlib import Path

from .alerts import chance_note, drift_note, headline, summary_note
from .compare import Comparison, Level, Pair
from .scoring import ScoredCase, Totals
from .store import Run

CHART_RUNS = 30
_ICONS = {Level.OK: "✓", Level.WARNING: "!", Level.CRITICAL: "✕"}

_STYLE = """
:root { color-scheme: light; --page: #f6f6f5; --surface: #ffffff; --text: #191919;
  --muted: #666666; --line: #e4e4e2; --series: #257de0;
  --ok: #0aac23; --warning: #fbb315; --critical: #dc3c3d; }
@media (prefers-color-scheme: dark) { :root { color-scheme: dark; --page: #101010;
  --surface: #191919; --text: #efefef; --muted: #9c9c9c; --line: #333333; --series: #338ced; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--text);
  font: 16px/1.5 system-ui, "Segoe UI", sans-serif; }
main { max-width: 960px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 26px; line-height: 1.25; margin: 0 0 4px; }
h2 { font-size: 19px; margin: 40px 0 12px; }
p { margin: 0 0 8px; }
.muted { color: var(--muted); }
.verdict { display: flex; gap: 16px; align-items: flex-start; padding: 20px;
  background: var(--surface); border: 1px solid var(--line); border-radius: 8px; }
.icon { flex: none; width: 36px; height: 36px; border-radius: 50%; color: #fff;
  font-weight: 700; display: grid; place-items: center; }
.icon.ok { background: var(--ok); }
.icon.warning { background: var(--warning); color: #191919; }
.icon.critical { background: var(--critical); }
.verdict ul { margin: 8px 0 0; padding-left: 20px; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; background: var(--surface); }
th, td { text-align: left; vertical-align: top; padding: 8px 12px;
  border-bottom: 1px solid var(--line); overflow-wrap: break-word; }
th { font-weight: 600; color: var(--muted); font-size: 14px; }
td.number, th.number { text-align: right; font-variant-numeric: tabular-nums;
  overflow-wrap: normal; }
@media (max-width: 600px) { th, td { padding: 8px 6px; } }
article { background: var(--surface); border: 1px solid var(--line); border-radius: 8px;
  padding: 16px; margin: 0 0 16px; }
article h3 { margin: 0 0 8px; font-size: 15px; }
.email { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0 0 12px; }
.sides { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.sides > div { border-top: 1px solid var(--line); padding-top: 8px; overflow-wrap: anywhere; }
.sides strong { display: block; }
.chart { position: relative; background: var(--surface); border: 1px solid var(--line);
  border-radius: 8px; padding: 12px; }
.chart svg { display: block; width: 100%; height: auto; }
.chart text { fill: var(--muted); font-size: 12px; }
.chart text.value { fill: var(--text); font-weight: 600; }
.tip { position: absolute; pointer-events: none; background: var(--text); color: var(--surface);
  padding: 4px 8px; border-radius: 4px; font-size: 13px; white-space: nowrap;
  transform: translate(-50%, -140%); }
details { margin-top: 8px; }
"""

_SCRIPT = """
const chart = document.querySelector('.chart');
if (chart) {
  const svg = chart.querySelector('svg'), tip = chart.querySelector('.tip');
  const cross = svg.querySelector('.cross'), dots = [...svg.querySelectorAll('.dot')];
  svg.addEventListener('pointermove', (event) => {
    const box = svg.getBoundingClientRect(), scale = box.width / svg.viewBox.baseVal.width;
    const x = (event.clientX - box.left) / scale, far = (d) => Math.abs(d.cx.baseVal.value - x);
    const dot = dots.reduce((a, b) => (far(b) < far(a) ? b : a));
    const cx = dot.cx.baseVal.value;
    cross.setAttribute('x1', cx); cross.setAttribute('x2', cx); cross.style.display = '';
    tip.textContent = dot.dataset.label; tip.hidden = false;
    const frame = chart.getBoundingClientRect(), half = tip.offsetWidth / 2;
    const left = box.left - frame.left + cx * scale;
    tip.style.left = Math.min(Math.max(left, half), chart.clientWidth - half) + 'px';
    tip.style.top = box.top - frame.top + dot.cy.baseVal.value * scale + 'px';
  });
  svg.addEventListener('pointerleave', () => { tip.hidden = true; cross.style.display = 'none'; });
}
"""


def _safe(value: object) -> str:
    return html.escape(str(value))


def _change(old: Totals, new: Totals) -> str:
    return f"{new.accuracy - old.accuracy:+.1f}"


def _count(totals: Totals) -> str:
    return f"{totals.correct}/{totals.cases} ({totals.accuracy:.1f}%)"


def _numbers(result: Comparison) -> str:
    rows = [("All", result.old, result.new)]
    rows += [(name.capitalize(), old, new) for name, (old, new) in result.categories.items()]
    body = "".join(
        f"<tr><td>{name}</td><td class='number'>{_count(old)}</td>"
        f"<td class='number'>{_count(new)}</td><td class='number'>{_change(old, new)}</td></tr>"
        for name, old, new in rows
    )
    return (
        "<div class='scroll'><table><thead><tr><th>Right category</th>"
        f"<th class='number'>Old: {_safe(result.baseline.prompt_id)}</th>"
        f"<th class='number'>New: {_safe(result.candidate.prompt_id)}</th>"
        f"<th class='number'>Points</th></tr></thead><tbody>{body}</tbody></table></div>"
    )


def _facts(result: Comparison) -> str:
    def speed(totals: Totals) -> str:
        tokens = "tokens not reported" if totals.tokens is None else f"{totals.tokens} tokens"
        return f"{totals.median_latency_ms:.0f} ms per email, {tokens}"

    def failures(totals: Totals) -> str:
        found = [f"{n} {status}" for status, n in totals.statuses.items() if status != "ok"]
        return ", ".join(found).replace("_", " ") or "none"

    old, new = result.old, result.new
    facts = {
        "Test cases checked by a person": f"{result.candidate.checked_cases} of {new.cases}",
        "Model": f"{result.baseline.model} -> {result.candidate.model}",
        "Summary score (1 to 5)": summary_note(result),
        "Failed answers": f"{failures(old)} -> {failures(new)}",
        "Middle time and total tokens": f"{speed(old)} -> {speed(new)}",
        "Could it be chance?": chance_note(result),
        "Slow drift": drift_note(result),
        "Cases left out": f"{result.not_compared} (not the same in both runs)",
    }
    rows = "".join(f"<tr><th>{_safe(k)}</th><td>{_safe(v)}</td></tr>" for k, v in facts.items())
    return f"<div class='scroll'><table><tbody>{rows}</tbody></table></div>"


def _answer(title: str, case: ScoredCase) -> str:
    if case.category is None:
        detail = f"{case.error} Reply: {case.raw_output}" if case.raw_output else case.error
        label = case.status.replace("_", " ")
    else:
        label, detail = case.category, case.summary
    score = "" if case.summary_score is None else f" (summary {case.summary_score}/5)"
    return (
        f"<div><span class='muted'>{title}</span>"
        f"<strong>{_safe(label)}{score}</strong>{_safe(detail)}</div>"
    )


def _case(pair: Pair) -> str:
    case = pair.new
    subject = f"Subject: {case.subject}\n\n" if case.subject else ""
    return (
        f"<article><h3>{_safe(case.case_id)}</h3>"
        f"<p class='email'>{_safe(subject + case.body)}</p><div class='sides'>"
        f"{_answer('Old answer', pair.old)}{_answer('New answer', case)}"
        f"<div><span class='muted'>Right answer</span>"
        f"<strong>{case.expected_category}</strong>{_safe(case.expected_summary)}</div>"
        "</div></article>"
    )


def _cases(title: str, pairs: list[Pair], if_none: str = "") -> str:
    if not pairs and not if_none:
        return ""
    body = "".join(map(_case, pairs)) or f"<p>{if_none}</p>"
    return f"<h2>{title} ({len(pairs)})</h2>{body}"


def _chart(trend: list[tuple[Run, float]], limit: float) -> str:
    trend = trend[-CHART_RUNS:]
    width, height, left, right, top, bottom = 900, 280, 44, 64, 24, 36
    values = [accuracy for _, accuracy in trend]
    # The scale starts at a round number just below the lowest point, and says so on the axis.
    low = max(0, int(min([*values, limit]) // 10) * 10 - 10)

    def y(value: float) -> float:
        return top + (100 - value) * (height - top - bottom) / (100 - low)

    def x(index: int) -> float:
        return left + (index + 0.5) * (width - left - right) / len(trend)

    step = 10 if 100 - low <= 60 else 20
    grid = "".join(
        f"<line x1='{left}' x2='{width - right}' y1='{y(v):.1f}' y2='{y(v):.1f}' "
        f"stroke='var(--line)'/><text x='{left - 8}' y='{y(v) + 4:.1f}' text-anchor='end'>{v}%</text>"
        for v in range(100, low - 1, -step)
    )
    # Keep the last value clear of the line that leads to it.
    fell = len(values) > 1 and values[-1] < values[-2]
    value_y = y(values[-1]) + (20 if fell else -12)
    every = len(trend) // 10 + 1
    points = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))
    dots = "".join(
        f"<circle class='dot' cx='{x(i):.1f}' cy='{y(v):.1f}' r='4.5' fill='var(--series)' "
        f"stroke='var(--surface)' stroke-width='2' "
        f"data-label='{_safe(f'Run {run.id}, {run.prompt_id}: {v:.1f}%')}'/>"
        for i, (run, v) in enumerate(trend)
    )
    labels = "".join(
        f"<text x='{x(i):.1f}' y='{height - 12}' text-anchor='middle'>run {run.id}</text>"
        for i, (run, _) in enumerate(trend)
        if (len(trend) - 1 - i) % every == 0
    )
    rows = "".join(
        f"<tr><td>{run.id}</td><td>{run.started_at:%Y-%m-%d %H:%M}</td>"
        f"<td>{_safe(run.prompt_id)}</td><td>{_safe(run.model)}</td>"
        f"<td class='number'>{accuracy:.1f}%</td></tr>"
        for run, accuracy in trend
    )
    return f"""<div class="chart"><svg viewBox="0 0 {width} {height}" role="img"
aria-label="Emails put in the right category, percent, per run">{grid}
<line x1="{left}" x2="{width - right}" y1="{y(limit):.1f}" y2="{y(limit):.1f}"
stroke="var(--muted)" stroke-width="1.5" stroke-dasharray="6 4"/>
<text x="{width - right + 6}" y="{y(limit) + 4:.1f}">limit {limit:g}%</text>
<line class="cross" y1="{top}" y2="{height - bottom}" stroke="var(--muted)" style="display:none"/>
<polyline points="{points}" fill="none" stroke="var(--series)" stroke-width="2"
stroke-linejoin="round" stroke-linecap="round"/>{dots}
<text class="value" x="{x(len(trend) - 1):.1f}" y="{value_y:.1f}"
text-anchor="middle">{values[-1]:.1f}%</text>{labels}</svg><div class="tip" hidden></div></div>
<details><summary>The same numbers as a table</summary><div class="scroll"><table><thead><tr>
<th>Run</th><th>Started (UTC)</th><th>Prompt</th><th>Model</th><th class="number">Right</th>
</tr></thead><tbody>{rows}</tbody></table></div></details>"""


def render(result: Comparison, trend: list[tuple[Run, float]]) -> str:
    reasons = "".join(f"<li>{_safe(reason)}</li>" for reason in result.reasons)
    made = result.candidate.started_at
    standin = ""
    if not result.candidate.model.startswith("openrouter:"):
        standin = "<p><strong>This run used a stand-in, not an AI model.</strong></p>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_safe(headline(result))}</title><style>{_STYLE}</style></head><body><main>
<section class="verdict"><div class="icon {result.level}" aria-hidden="true">{_ICONS[result.level]}
</div><div><h1>{_safe(headline(result))}</h1>
<p class="muted">Test cases: {_safe(result.candidate.dataset)}. Run on {made:%Y-%m-%d %H:%M} UTC.</p>
{standin}<ul>{reasons or "<li>No drop above the limits.</li>"}</ul></div></section>
<h2>Summary</h2>{_numbers(result)}<br>{_facts(result)}
{_cases("Answers that got worse", result.got_worse, "None.")}
{_cases("Right category, but a much worse summary", result.worse_summaries)}
{_cases("Answers that got better", result.got_better)}
<h2>Right category over time</h2>
<p class="muted">Runs on the same test cases. Runs that were blocked as critical are left out,
except this one.</p>
{_chart(trend, result.drift.limit)}
</main><script>{_SCRIPT}</script></body></html>
"""


def save_report(result: Comparison, trend: list[tuple[Run, float]], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"run-{result.candidate.id}-against-{result.baseline.id}.html"
    path.write_text(render(result, trend), encoding="utf-8", newline="\n")
    return path
