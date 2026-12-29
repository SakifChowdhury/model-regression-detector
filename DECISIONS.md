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
