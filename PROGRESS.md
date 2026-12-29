# Model Regression Detection System: progress

**Status:** milestone 1 done with the fake model. No real model has been run yet.

**Next step:** milestone 2 in [PLAN.md](PLAN.md)

## Milestones

- [x] 1. The feature being tested
- [ ] 2. The golden dataset
- [ ] 3. Run and score
- [ ] 4. Compare runs
- [ ] 5. Report and alerts
- [ ] 6. Automatic checks and polish

Tick one only after its check in PLAN.md has passed.

## How to run it

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run regress classify samples/email.txt --prompt v1 --model fake
uv run pytest
```

Prompt versions: `v1` (plain) and `v2` (tie-break rule and three examples). Without
`--model fake` it uses Ollama, which must be installed and running.

## Waiting for the owner

- **OK to install Ollama** and download `llama3.2:3b` (about 2 GB). Neither is on this PC. Needed for any
  real result, starting with milestone 3.
- **Golden cases** (milestone 2): the owner writes or confirms them.

## Notes for the next session

- The Ollama code is tested only against made-up replies. When Ollama is installed, run the sample
  email with `v1` and `v2` first and check the answers and token counts.
- The model sees at most 4096 tokens. A very long email could be cut without warning.
