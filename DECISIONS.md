# Decisions

Choices made and why, newest milestone last.

## Milestone 1

- **A failed answer is a result, not a crash.** Each attempt ends as `ok`, `bad_output`, `timeout`
  or `model_error`. One bad email must not end a run of 100, and the failure itself is worth counting.
  Bugs in our own code still crash, so they are not mistaken for a bad model.
- **Strict about the shape of answers.** `Billing` instead of `billing`, an extra field, or JSON
  wrapped in a code block all count as `bad_output`. Quietly repairing answers would hide a prompt
  getting worse.
- **Ollama is told the exact JSON shape to use.** This makes badly formed answers rarer, so
  a damaged prompt will mostly show up as wrong categories rather than broken JSON.
- **Fixed model settings** (temperature 0, fixed seed), so a changed answer most likely comes from
  the changed prompt or model. Some random variation may remain; milestone 4 measures it.
- **The first model is `llama3.2:3b`,** about 2 GB, as PLAN.md suggests a size of about 3B. It is a
  setting (`--model` or `REGRESS_MODEL`). It has not been tried yet because Ollama is not installed.
- **The fake model gives one fixed answer** and the command says so on screen, so nobody mistakes
  it for a real result.
- **Examples inside prompts must never be in the golden dataset.** The model would be tested on
  answers it had already seen.

## Milestone 2

- **The golden file starts empty.** PLAN.md says an AI should not make up the data everything is
  measured against, so the tool only collects and checks what a person writes.
- **"Ready" counts only cases a person checked:** at least 50 in all, 8 per category and 3 of each
  tricky kind. The 8 and the 3 are our own choice.

## Milestone 3

- **One settings file, `regress.yaml`.** This replaced `REGRESS_MODEL`. The demo has its own.
- **"Right" means the right category.** Summary scores are kept separate, because they come from a
  model that can be wrong. `regress rate` compares the judge with a person.
- **A run stops if the first 3 emails get no reply.** The model is not running, so the rest would
  only waste time.

## Milestone 4

- **Drops are percentage points:** 90% to 86% is a drop of 4. The limits must be passed, not just
  reached.
- **Only what is the same is compared.** A case whose email or right answer was edited is left out.
- **No reply is not a regression.** If the model did not answer, the comparison is refused. A
  timeout does count, because a feature that is too slow is broken for the customer.
- **A drop within the baseline's own variation is softened by one level,** so a critical one still
  gives a warning.
- **Damage to one category or to summaries can only warn.** Categories are small, and the judge
  is a model.
- **Drift ignores blocked runs,** because those changes never went live.
- **The demo is separate from the real data.** Its emails are made up, and its "model" only matches
  words. The report says so.

## Milestone 5

- **The report is one plain file** with no outside parts, so it can be emailed or kept.
- **No Slack.** It is optional, and no webhook was supplied. Alerts are printed and saved.

## Milestone 6

- **GitHub replays answers saved on the owner's PC.** Running the model on GitHub's machines would
  be slow, and a different machine could give different answers. The cost: the workflow trusts the
  saved file. A new prompt without saved answers can't pass, so forgetting is safe.
- **Changed prompts are compared with the old version from git,** so editing the baseline prompt
  itself is caught too. The old settings are read as well, so a change of model is checked, and
  moving the baseline in the same change does not hide it.
