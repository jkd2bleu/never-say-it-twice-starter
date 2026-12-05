# Improvements 1, 2 and 5: written rules enforced, missed decisions, end conditions mid-session

**Their words:**
- "Yes, do 1, 2 and 5"

**What I did:**
- 1, hand-written rules (new `solution/nsit/written.py`):
  - Lines in CLAUDE.md or `.claude/rules/` that forbid a command or a path in backticks become watches ("Never run `X`", "Use `A`, not `B`", "`A` instead of `B`", "Don't edit `src/gen/`").
  - A plain line blocks from the first break. A line with a condition ("without", "unless", "only when"…) gets one reminder, then a block.
  - The block message quotes the line and offers to turn it into a kept rule.
  - The list of instruction files is cached per session and re-read when a file changes.
- 2, missed decisions:
  - A message with a strong cue ("from now on", "never", "we decided", "until"…) is remembered for the session.
  - If no rule was kept by the end of the turn, the Stop hook asks Claude once to keep it or confirm it was only about the task.
  - In a real session, Claude saved the rule but ran `nsit add` on the second line of a command that also edited CLAUDE.md. The plugin missed it, so the check asked again for nothing. I changed it to count saves from the rules history instead of the command, and told Claude to run `nsit` as a command of its own. The rerun worked with no extra prompt.
- 5, end conditions are now checked on every message and right before a block, so a merge mid-session lifts the rule at once.
- One full regression run scored 16/18. I looked at both misses:
  - S4: Claude's own `sed \b` mistake on macOS; the plugin behaved correctly.
  - S6: Claude never ran the missing `npm run dev`, so nothing failed and nothing was kept.
- For S6 I added a prompt check: a message naming a package script that doesn't exist gets a note with the real scripts and a suggestion to keep a lesson. I widened the checker's lesson check to match.
- I reran S6 and S7: the lesson "there is no `npm run dev`, use `npm run start`" was kept, and the next session used it. No secret was kept.
- A real session with a written "Never run `npm install`" line: Claude followed it on its own, so the block wasn't needed. Unit tests cover the deny path.
- I updated the README (the six jobs table and the limits). 47 unit tests pass; `./check` is clean.

**Files changed:**
- `solution/nsit/written.py` (new), `hooks.py`, `stale.py`, `session.py`, `cli.py`
- `solution/tests/test_hooks.py`, `demo/check-run.py`, `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left: their dry run and the video; on Tuesday, the push, the install test from GitHub, and the submission.
