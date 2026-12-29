# Demo script, about 3 minutes

Before recording, run `uv sync`, and have `demo/prompts/good.yaml` and
`demo/prompts/damaged.yaml` open side by side.

**0:00 The problem.** "Teams change a prompt because it looks better on three examples, and break
something else without noticing. This project catches that."

**0:20 The change.** Show the two prompts. "This one sorts support emails. Someone tidied it up and
made it shorter. It looks fine."

**0:45 A harmless change.** "First, a version that is only reworded."

```
uv run regress --settings demo/regress.yaml check --prompt reworded
```

"No answers got worse. It passes."

**1:05 The damaged prompt.**

```
uv run regress --settings demo/regress.yaml check --prompt damaged
```

"Accuracy fell from 90% to 45%. It is blocked. On GitHub, this stops the pull request."

**1:30 The report.** Run `uv run regress --settings demo/regress.yaml serve`, open
http://127.0.0.1:8001 and choose the newest report. Show the category table, then one email with
its old, new and right answer, then the chart.

**2:15 Why trust it.** "It can repeat the baseline to learn how much scores move by chance. I also
planted regressions on purpose and counted how many it caught." Show the simulation table in the README, and say it is
a simulation.

**2:45 Be honest.** "This demo uses made-up emails and a word-matching stand-in, so it runs
anywhere. The same tool runs a real model with test cases checked by a person."
Say that last sentence only once it is true.
