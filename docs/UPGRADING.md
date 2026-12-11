# Upgrade to ModelForest 0.3

This update is based on repository commit `16c359c59909355b884b27d14932b424fe526923` in `https://github.com/tachyon77/modelforest`.

The changes were prepared on a local branch, `feat/issue-thread-debate`. They have **not been pushed to GitHub** because the editing environment has no GitHub credentials. A `git pull` by itself will not fetch these changes yet.

## Apply the supplied patch to a Git checkout

Download `ModelForest_v0.3.patch`. Open a terminal at the root of your local Git checkout. Use the actual path where you downloaded the patch in place of `PATH_TO_PATCH` below. Quotes allow spaces in the path.

First inspect your local state:

```bash
git status --short
git rev-parse HEAD
```

If tracked source files have local edits, commit or back them up first. Do not commit API keys, `.env`, personal `modelforest.json`, or run outputs. The patch changes source, tests, documentation, package metadata and the example config; it does not touch your personal config or keys.

```bash
git switch -c feat/issue-thread-debate
git apply --check "PATH_TO_PATCH"
```

Continue only if the check succeeds:

```bash
git apply "PATH_TO_PATCH"
python -m pip install -e .
python -m unittest discover -s tests -v
python -m modelforest run --demo --question "Design a task app"
```

The editable install makes the `modelforest` CLI use this checkout, avoiding an older installed copy. Run it in the virtual environment you intend to use. If you only use `python -m modelforest` from the source directory, installation is optional.

If the check reports a conflict, stop. Keep your working files and send the error and current commit ID for a patch adapted to your version. Do not force the patch over local edits. `git apply --check` is read-only.

After inspecting the changes, stage and commit them, then push the branch from your authenticated local computer. Select the changed project files explicitly; keep personal files excluded. You can open a pull request from that branch. Future updates can then use normal Git branches and pull requests instead of replacing extracted folders.

## If your current folder came only from a ZIP

A ZIP extraction may not be a Git checkout. Clone your repository into a new directory:

```bash
git clone https://github.com/tachyon77/modelforest.git modelforest-git
cd modelforest-git
```

Then follow the patch steps above. Copy your existing private `modelforest.json` into the new checkout separately, and continue using the same API-key environment variables. Keep the old directory until you have verified the new version. Do not regenerate configuration unless you want a fresh template.

## Configuration and result compatibility

- Existing config files work. `max_rounds` retains its meaning as an optional ceiling on draft-review rounds. It does not limit the number of turns within an issue discussion.
- New optional limit: `stall_patience`, a positive integer, defaults to 2 consecutive discussion cycles without accepted progress.
- Existing call, deadline, context, and estimated spending limits still apply to every participant and facilitator call. The default call cap remains 24. Sustained discussion may require a higher cap; no cost increase is applied automatically.
- The same original proposing models continue debating so their positions retain ownership. `propose` scores select those participants; `assess` scores select the facilitator. The old `respond` score is no longer used, but its presence does not invalidate configuration.
- Output schema version is now 2. The complete discussion is in `issue_threads`, with turns, positions, assessments, episodes, and resolutions. `rounds[].exchange` has been replaced by thread references. `original_proposals` preserves the individual opening answers.
- New result statuses include `needs_input`, `debate_incomplete`, `debate_failed`, and `assessment_failed`. `questions` contains missing-user-information questions. These states return exit code 2 and preserve partial work.
- No migration of old run outputs is required. Automatic resume of an old or interrupted run is not implemented.

## What changed

Version 0.2 performed one response and counter-response per review round. Version 0.3 keeps an ongoing discussion for each material issue. Each speaker sees its prior position and all arguments in that thread. Reviewers and the revising model also see the discussion. A recurring issue ID is no longer a stop condition.

After every full cycle, a facilitator assesses whether useful new arguments are developing, a concrete resolution is ready for revision, or input is missing. Repetition checks and configurable patience constrain wasted turns. The facilitator's judgments are heuristic and have not been validated against live-model outcomes; its proposed resolution must still pass fresh review.
