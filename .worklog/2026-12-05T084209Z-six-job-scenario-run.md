# Six-job scenario run on a sample project, and the fixes it led to

**Their words:**
- "Yes, run it"

**What I did:**
- Before the run I added two things:
  - Content rules (`--block-content`): code matching a regex may not be added to a rule's files, e.g. `console.log` in `src/`.
  - A check for hand-written instruction lines that repeat each other. `nsit add` also now says when a hand-written line already says the same thing as a new rule.
- I wrote `demo/make-sample-project.sh`. It builds "bookshelf", a small Node project of my own with traps: a stale script name, a moved path, a duplicated line in CLAUDE.md, `console.log` calls, and an unmerged `redesign` branch that touches checkout.
- I ran ten sessions in a row on it, each a fresh Claude Code session with only the plugin loaded. Results:
  - Worked: remember with why and quote, then recall in a later session; stale and duplicate lines fixed; the rule ending once the branch was merged; "again" turning into a content block; the next session using `debug()`; the money rule replaced in place; recall of all rules at the end.
  - Failed: in S4, Claude edited the checkout folder it had been told to leave alone. The rule was in "watch" mode, which let the first break through.
- The fixes I made:
  - Every block pattern now denies from the start (`--watch-*` are kept only as older names).
  - When an action is blocked, Claude is now told to finish the rest of the task and say what it skipped.
  - At session start, stale or duplicated lines are now fixed in place right away instead of offered.
- I reran the failing parts on fresh copies:
  - Checkout stayed untouched while the rest of the rename was done.
  - After the merge, the rule ended by itself and the edit went through.
  - The three stale CLAUDE.md lines were fixed unasked.
- I added `demo/run-scenarios.sh` (no personal paths) so the run can be repeated. 31 unit tests pass. `./check`: the only FAIL is the README.

**Files changed:**
- `solution/nsit/hooks.py`, `cli.py`, `render.py`, `stale.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_nsit.py`, `solution/tests/test_hooks.py`
- `demo/make-sample-project.sh`, `demo/run-scenarios.sh` (new)
- `.worklog/2026-12-05T084209Z-six-job-scenario-run.md`

**Where it stands:** Done for this step, and committed. Left: README, demo video, and pushing to a public GitHub repo. Failure learning was not exercised in this run (it passed in the earlier separate run).
