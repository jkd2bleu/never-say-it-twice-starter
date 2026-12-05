# Removed the "retire unused rules" extension

**Their words:**
- "I don't think anymore that removing unused rules is a good idea"

**What I did:**
- I removed the feature completely, since the usage tracking existed only for it:
  - from the hooks: the rule-usage tracking, and the session-start note proposing to retire rules that never came up;
  - the `Usage` class and its thresholds in `session.py`, and the "Never came up" lines in `nsit check`;
  - its unit test;
  - from the README: the extension bullet, the `usage.json` mention, the `nsit check` description and the test counts;
  - from the video script: the "British spelling" setup rule and the "never came up" part of the extensions scene;
  - from the dry run: its setup rule and its check.
- My first cut also removed the fake `claude` used by the replay tests, and three tests errored. I restored that block from git; all 49 tests pass.
- I ran the hooks on a fresh sample project with errors shown: session start, prompt and block all work, and no `state/` folder is created any more.
- The previous dry run, rescored with the updated checker: 20/20. `./check` is clean.
- I saved their decision in my memory for this project so I don't propose the feature again.

**Files changed:**
- `solution/nsit/hooks.py`, `session.py`, `cli.py`, `solution/tests/test_hooks.py`
- `README.md`, `demo/VIDEO-SCRIPT.md`, `demo/dry-run.sh`, `demo/check-dry-run.py`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed.
