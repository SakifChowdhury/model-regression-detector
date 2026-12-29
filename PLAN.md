# Model Regression Detection System: build plan

## What it is

An automatic test system for AI features. When a prompt or model changes, it reruns a trusted set of
examples, shows exactly which answers got worse, and blocks the change if the damage is serious.

## Why it is worth building

Teams often change a prompt because it looks better on three examples, and break something else
without noticing. This shows you think about what happens after an AI feature is released.

## Tools, all free

| Part | Use |
|---|---|
| Language | Python 3.12, Pydantic |
| Model | `fake` now, a free OpenRouter model at the end |
| Storage | SQLite for runs, JSON for test cases, YAML for prompts |
| Report | One HTML file |
| Alerts | Printed and saved to a file. Slack is optional, only if the owner supplies a webhook |
| Automation | GitHub Actions |
| Packaging | Docker, last milestone only |

All model calls go through one small interface with two versions: `fake` (fixed answers) and
`openrouter` (a free online model, added at the end). Changing the model must be a setting.

- **Now:** build and finish everything with `fake`. Do not install or wait for Ollama.
- **Later:** the owner makes a free OpenRouter key and puts it in `.env`, which git ignores. Use only
  models marked free. Never print the key, save it in logs or commit it.
- Free models limit requests per day. Save every answer, so a long run can stop and continue later.
- If a check needs a real model, build and test everything else, write "real model check still to do"
  beside it in `PROGRESS.md`, leave it unticked, and go on to the next milestone.
- Numbers from `fake` only prove that the code runs. Never present them as real results.

## Folder layout

Create each folder when it is first needed, not before.

```text
prompts/      one YAML file per prompt version
data/         golden.json, the trusted test cases
src/          feature, runner, scoring, comparison, report, alerts
runs/         results database and reports (not in git)
tests/
```

## Milestones

Finish them in order. A milestone is done only when its check passes.

### 1. The feature being tested

- A customer support email classifier: email in, category (billing, technical, account, general) and a one-sentence summary out.
- Prompts are versioned YAML files with an ID, date, system prompt and examples.
- Input and output are typed. A badly formed model answer is recorded as a failure, not a crash.

**Check:** One command classifies a sample email with a chosen prompt version.

### 2. The golden dataset

- 50-100 emails, each with a stable ID, correct category, ideal summary, difficulty and a note on why it matters.
- Include hard ones: could be two categories, very short, typos, mixed languages, sarcasm.
- A small script that shows one case at a time so the owner can write or confirm the answer, and records `checked_by_person`.

**Check:** The file loads without errors, every category has cases, and a count shows how many a person checked.

### 3. Run and score

- Run every case and save each answer.
- Score category match (yes/no), summary quality (1-5, judged by a model), time taken and tokens used.

**Check:** Two runs of the same prompt are saved and can be listed. Tests cover a wrong answer, a timeout and broken output.

### 4. Compare runs

- Compare with a chosen baseline: overall change, change per category, cases that went from pass to fail, and from fail to pass.
- Warn above a 3% drop, critical above 8%. Both are settings.
- Run the same prompt several times to measure how much scores move by chance, and say so beside the result.
- Slow drift: warn when the 7-run average falls below a limit even if no single run failed.

**Check:** A deliberately damaged prompt is flagged critical, and an unchanged prompt is not.

### 5. Report and alerts

- HTML report: summary, old and new answers side by side for each case that got worse, and a trend chart.
- A short alert with the status and main numbers.

**Check:** The report opens in a browser and its numbers match the database.

### 6. Automatic checks and polish

- GitHub Actions workflow that runs when `prompts/` changes and fails on a critical drop. GitHub's machines have no local model, so decide how it gets answers and write that in DECISIONS.md.
- Dockerfile, README and a 3-minute demo script.

**Check:** The same command the workflow uses passes for a good prompt and fails for the damaged one.

## Numbers to measure

- Regressions caught, out of the number planted on purpose
- False alarms when nothing changed
- Accuracy per category, and time for a full run

## Needs the owner

- Review the golden cases. The owner asked Claude to draft them (2026-12-29), although the guide says an
  AI should not make up this data, because it is the truth everything is measured against. So each
  case says who drafted it, and counts as checked only after the owner has confirmed it.
- Record the demo video at the end, using the script.

Keep building whatever doesn't depend on these while waiting.

## Easy mistakes

- Calling random variation a regression.
- Trusting the model that judges summaries without comparing it to some human scores.

## Where this came from

Based on PROJECT 1 (pages 2-5) in `../BASWE_15_AI_Engineering_Projects_Guide.pdf`, rewritten to be free and to fit this PC. Open it
only if something here is unclear. Where they differ, follow this file.
