# Model Regression Detection System

Change a prompt or a model, and this reruns a trusted set of examples, shows exactly which answers
got worse, and blocks the change if the damage is serious.

The AI feature it protects sorts customer support emails into billing, technical, account or
general, and writes a one-sentence summary.

## Measured results

**No real AI model has been tested yet,** so these are empty on purpose.

| With a real model and cases checked by a person | Result |
|---|---|
| Model and date | not measured yet |
| Right category, overall | not measured yet |
| Right category: billing, technical, account, general | not measured yet |
| Average summary score, and how often the judge agrees with a person | not measured yet |
| Regressions caught, out of those planted on purpose | not measured yet |
| False alarms when nothing changed | not measured yet |
| Time for a full run | not measured yet |

The alarm logic has been tested in a [simulation](#simulation-of-the-alarm), without AI.

## Try it

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). The demo needs no AI model.

```
uv sync
uv run regress --settings demo/regress.yaml check --prompt reworded
uv run regress --settings demo/regress.yaml check --prompt damaged
```

The first passes. The second is blocked, with exit code 1, and prints where its HTML report is.
`uv run regress --settings demo/regress.yaml serve` shows the reports at http://127.0.0.1:8001.

## How it works

```mermaid
flowchart LR
    P[Prompt version<br>YAML] --> R[Run every case]
    G[Golden cases<br>checked by a person] --> R
    M[Model<br>free, through OpenRouter] --> R
    R --> D[(Every answer<br>SQLite)]
    D --> C{Compare with<br>the baseline}
    C --> H[HTML report<br>and alert]
    C --> X[Pass or block]
```

- **Blocks** when accuracy falls by more than 8 points, and **warns** above 3. Both are settings.
- **Measures chance.** Add `--repeat 5` to repeat the baseline. A drop no bigger than its own
  variation is softened by one level.
- **Looks inside the total.** Damage to a single category gives a warning even when the overall
  number looks fine.
- **Watches for slow drift:** it warns when the last 7 runs average below 80%.
- **Does not trust the judge blindly.** A model scores the summaries from 1 to 5, but that can
  only warn, never block. `regress rate` compares its scores with a person's.
- **Refuses unfair comparisons:** unfinished runs, a model that did not answer, or test cases
  whose right answer was edited.

## Simulation of the alarm

**These are not results of an AI model.** `scripts/measure.py` uses 40 made-up emails that no person
checked, and a simple word matcher that follows the prompt's text. It answers at random for some of
the emails, to imitate a model that varies by chance. The full table is in
[measure_result.txt](scripts/measure_result.txt).

| | No random answers | 5% random | 10% random |
|---|---|---|---|
| Harmful prompt changes that raised an alarm | 10 of 10 | 380 of 400 | 364 of 400 |
| Harmless or no change that raised an alarm | 0 of 2 | 4 of 80 | 9 of 80 |

- The 10 harmful changes cost between 5 and 45 points of accuracy. All the misses with random
  answers were among the changes costing 15 points or less.
- An alarm is a warning or a block. Of the harmless changes, 1 of 160 was wrongly blocked.
- An eleventh change, "billing cut to 6 words", is in neither row: it moved mistakes from one
  category to another without changing the total. It raised an alarm 23 times in 80.

## Use it for real

1. Write golden cases, at least 50. Emails are sent to an online service, so use made-up or
   anonymous ones, never a real customer's.
2. Make a free [OpenRouter](https://openrouter.ai) key. Copy `.env.example` to `.env` and put the
   key there. Git ignores that file.
3. In `regress.yaml`, set `model` and `baseline_model` to a free model, such as
   `openrouter:<name>:free`. Names that don't end in `:free` are refused, because they can cost money.

```
uv run regress golden add                       # write test cases, one at a time
uv run regress golden import emails.txt         # or add many, separated by lines with only ---
uv run regress golden review                    # and answer them afterwards
uv run regress golden status                    # see what is still missing
uv run regress run --prompt v1 --repeat 5       # measure the baseline
uv run regress check --against main --record    # test a prompt or model change, save the answers
```

Free models allow only so many requests a day (50 when this was written). At the limit, the command
stops and says when to come back. Run the same command again and it continues, without asking
anything twice. With 50 cases, one check needs 100 requests, or 200 with a judge.

GitHub gets no key, so the last command saves the model's answers to `data/answers.json`. Commit
that file, and the workflow replays it on the pull request. A prompt, email or model with no saved
answer can't pass.

## Limits

- The golden dataset is still empty. It has to be written or confirmed by a person.
- The OpenRouter connection has been tested only against made-up replies, never the real service.
- A free online model can be changed or withdrawn by its provider without notice.
- The workflow trusts the committed answers. It can't tell if someone edited them by hand.
- With around 50 cases, one email is 2 points, so small changes can't be told from luck.

The reasons behind these choices are in [DECISIONS.md](DECISIONS.md).
