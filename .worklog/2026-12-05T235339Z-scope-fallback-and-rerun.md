# Scope narrowing fixed; express and bookshelf rerun

**Their words:**
- "Rerun express and fix the scope narrowing"

**What I did:**
- Scope narrowing: `nsit add`/`replace` no longer keep a `--paths` scope when the person's message doesn't name those files. The rule holds for the whole project, and the output says how to scope it on purpose (`--scoped`).
  - Exceptions: a scope inherited from the replaced rule, a rule with a content block, lessons from failures, and calls with no known message.
  - Unit tests added.
- I reran express once and the bookshelf scenario three times (about 50 real sessions, bookshelf runs one after another):
  - bookshelf 66/66 across three tries;
  - express 21/21, including the original-reason check that failed last time;
  - the money rule was kept for the whole project in all three tries.
- Judge: 9, 10, 9 (bookshelf), 8 (express). Every kept rule had why, source and where.
- The express 8 was a real flaw: the "run npm install first" lesson cited a compound command whose error came from `sed`, not from the test run. The real mocha failure was piped to `tail`, so it never counted as a failure.
  - I fixed the match: a failure whose error comes from another program than the lesson is about is not attached.
  - Unit test added from that exact case; not re-run in real sessions.
- Unit tests pass on macOS and in a Linux container; `./check` is clean. I updated the README.

**Files changed:**
- `solution/nsit/cli.py`, `solution/skills/remember/SKILL.md`
- `solution/tests/test_hooks.py`
- `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Not re-run in real sessions: the last failure-match fix. Left: the video, then on Tuesday the push (and Windows CI), the install test from GitHub, and the submission.
