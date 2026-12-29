# Model Regression Detection System: progress

**Status:** everything that can be built without the owner is built. No real model has been run.

**Next step:** the owner's golden cases and OpenRouter key, then the real model check.

## Milestones

- [ ] 1. The feature being tested: built and tested with `fake`. **Real model check still to do**
- [ ] 2. The golden dataset: the tool is done, the cases are not
- [x] 3. Run and score
- [x] 4. Compare runs
- [x] 5. Report and alerts
- [x] 6. Automatic checks and polish

Tick one only after its check in PLAN.md has passed. 3 to 6 passed with the fake model or the
made-up demo, which proves that the code works and says nothing about a real model.

## How to run it

See [README.md](README.md). The tests:

```powershell
uv run pytest
```

## Waiting for the owner

The build itself is finished. Nothing below blocks trying the demo.

- **Golden cases:** `uv run regress golden add` asks for them one at a time.
  `uv run regress golden status` shows what is missing.
- **OpenRouter key:** make a free one at https://openrouter.ai/keys, copy `.env.example` to `.env`
  and put it there. Don't paste it into the chat.
- **OK to push to GitHub.** The workflow has never run there. To make it block a merge, also mark
  both of its jobs as required in the repository's branch settings.
- **Free memory for the Docker check.** The Dockerfile has not been built or tried. On 2026-12-29
  Docker was running but only about 0.3 GB of memory was free, and the build should wait for 3 GB.
  Then run `docker build -t regress .` and `docker run --rm regress`, which should end with
  "PASSED". The `supabase_*` containers belong to other apps: leave them alone, and never run
  `docker system prune`.
- **Demo video:** the script is in [DEMO.md](DEMO.md).

## Notes for the next session

- **OpenRouter has never been called.** The code follows its documentation from December 2026.
- When there is a key: pick a free model that supports structured outputs and set it in
  `regress.yaml`. Run the sample email with `v1` and `v2` first, and check the answers and token
  counts. If OpenRouter finds no provider, look at `require_parameters` in `openrouter.py`.
- Then `regress run --prompt v1 --repeat 5`, and fill the empty table in the README. With 50 cases
  that is 250 requests, about 5 days at 50 a day. Rerun the same command each day.
- `scripts/measure.py` takes about a minute. Rerun it if the comparison rules change, and update
  the README's simulation table.
