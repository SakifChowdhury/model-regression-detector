# Model Regression Detection System: progress

**Status:** everything that can be built without the owner is built. No real model has been run.

**Next step:** the owner's two jobs below, then milestone 2's check and the first real run.

## Milestones

- [x] 1. The feature being tested (with the fake model)
- [ ] 2. The golden dataset: the tool is done, the cases are not
- [x] 3. Run and score (with the fake model)
- [x] 4. Compare runs (with the demo data)
- [x] 5. Report and alerts (with the demo data)
- [x] 6. Automatic checks and polish (with the demo data)

Tick one only after its check in PLAN.md has passed.

## How to run it

See [README.md](README.md). The tests:

```powershell
uv run pytest
```

## Waiting for the owner

- **Golden cases:** `uv run regress golden add` asks for them one at a time.
  `uv run regress golden status` shows what is missing.
- **OK to install Ollama** and download `llama3.2:3b` (about 2 GB). Neither is on this PC.
- **OK to push to GitHub.** The workflow has never run there. To make it block a merge, also mark
  both of its jobs as required in the repository's branch settings.
- **Docker Desktop is not running,** so the Dockerfile has not been built or tried.
- **Demo video:** the script is in [DEMO.md](DEMO.md).

## Notes for the next session

- When Ollama is installed, run the sample email with `v1` and `v2` first and check the answers and
  token counts. The Ollama code is tested only against made-up replies.
- Then `regress run --prompt v1 --repeat 5`, and put the real numbers in the README.
- The model sees at most 4096 tokens. A very long email could be cut without warning.
- `scripts/measure.py` takes about a minute. Rerun it if the comparison rules change, and update
  the README's table.
