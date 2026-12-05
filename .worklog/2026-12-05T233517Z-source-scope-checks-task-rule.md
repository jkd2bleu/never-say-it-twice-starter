# Improvements from the full test: sources, who said it, scope, task rules

**Their words:**
- "Yes, go ahead"

**What I did:**
- Lesson sources: a `--kind failure` rule whose quote is an error message keeps the failure as its source ("learned from the error …") instead of being relabelled "said by" the person. A lesson with a matched failure no longer carries the request as a quote.
- Who said it: `nsit` prints a "Source check" when the message says someone else decided; `--by` then renders "said by X (reported by Y)".
- Scope: a "Scope check" questions a folder scope the person never mentioned; a new `--everywhere` option clears it.
- Text: a "Text check" questions rules that mention credentials the person didn't ask to record. The skill now says one instruction per rule.
- Scorers now read `.claude/rules/` too. I added a task-rule scenario (two sessions: a migration rule, then a migration) and three checks for it.
- Full run 1 was spoiled: four of five parallel runs stopped at the same moment. The sessions' own `kill`/`pkill` commands and shared temp files collided between runs on the same project. That is my harness, not the plugin. The finished sessions still showed four real problems:
  - Claude passed `--by` with names the message never gave ("Klaus", "today's review"). `nsit` now ignores a `--by` name that is not in the message.
  - The migration rule was kept for the whole project. A "Scope check" now asks for `--when` if the message ties the rule to a task.
  - A server start/stop command was attached as a lesson's failure. Commands with kill/pkill are no longer recorded, and the best-matching failure is chosen.
  - The request was quoted as a lesson's source (fixed as above).
- Full run 2 (bookshelf runs one after another, express alongside):
  - bookshelf 66/66 across three tries, including the task rule 3/3;
  - dry run 20/20;
  - judge 10, 9, 9 (bookshelf), 9 (express), 9 (dry run).
  - Express 20/21: my scope check had questioned a scope inherited from the replaced rule, and the original reason was lost over two changes.
- I fixed both: an inherited scope is not questioned, and the original reason survives a second change and an in-place reason fix. Express rerun: 20/21, the same check, by a third path (an in-place reason fix dropped the note). Fixed with a unit test; not re-run in real sessions.
- Still open: in one try the money rule stayed scoped to `src/**` although the scope check fired.
- Unit tests pass on macOS and in two Linux containers; `./check` is clean. I updated the README.

**Files changed:**
- `solution/nsit/cli.py`, `store.py`, `render.py`, `hooks.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_hooks.py`, `test_nsit.py`
- `demo/run-scenarios.sh`, `check-run.py`, `dry-run.sh`, `check-dry-run.py`, `check-express.py`
- `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Not re-run in real sessions: the last in-place reason fix. Left: the video, then on Tuesday the push (and Windows CI), the install test from GitHub, and the submission.
