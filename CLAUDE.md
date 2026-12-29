# Model Regression Detection System: start here

An automatic test system for AI features. When a prompt or model changes, it reruns a trusted set of
examples, shows exactly which answers got worse, and blocks the change if the damage is serious.

## Where things live

| File | What it holds |
|---|---|
| [PLAN.md](PLAN.md) | What to build, the tools, the milestones and the check for each one |
| [PROGRESS.md](PROGRESS.md) | What is done, what is next, how to run it |
| `DECISIONS.md` | Choices made and why, in plain words. Create it with the first real choice |
| `README.md` | For recruiters. Write it at the last milestone, measured results first |

## Every session

1. Read `PROGRESS.md`, then only the current milestone in `PLAN.md`.
2. If there is no git repository here yet, run `git init` and add a `.gitignore`.
3. Work on that one milestone until its check passes.
4. Commit, update `PROGRESS.md`, then go on to the next milestone.
5. **Keep going without being asked.** Don't stop after a milestone to report or to ask "continue?".
   Stop only when every milestone is done, or nothing is left to do without the owner.
6. If something needs the owner, write it under "Waiting for the owner" in `PROGRESS.md`, and carry
   on with everything that doesn't depend on it.
7. Commit small working steps and keep `PROGRESS.md` current, because the usage limit can end a
   session at any moment.

## How to do each milestone

Do all the work yourself in this session. Take these steps in order:

1. **Plan:** turn the milestone into a few small tasks, each with a clear "done".
2. **Design:** settle the data and the interfaces before writing code.
3. **Build:** the smallest version that works from start to finish, then improve it.
4. **Test:** assume the code is broken and try to prove it. Run the tests and read the output.
5. **Review:** reread all the changes with fresh eyes, fix what you find, then test again.

## Rules

- **Free only.** No paid services. Build with the `fake` model now. A free OpenRouter model comes at the
  end, as PLAN.md explains. Don't install Ollama.
- **Stay in this folder.** Reading the guide in the parent folder is fine; change nothing outside.
- **Ask the owner first** before installing anything system-wide, downloading over 1 GB, or pushing to GitHub.
- **This PC is small:** 16 GB RAM, a 6-core CPU, no usable AI graphics card, about 25 GB free disk.
  Other projects may be running too. Stop and tell the owner if free
  disk drops below 8 GB.
- **Ports for this project:** 8001 (report page). Do not use others.
- **Honest results.** Only report numbers a script here really produced. Never invent, round up or
  hide a bad one. Say which test data a person checked and which they did not.
- **Tests must not need a model.** Use a fake one that returns fixed answers, so tests are fast.
- Make ordinary decisions yourself. Explain things to the owner in simple words.
