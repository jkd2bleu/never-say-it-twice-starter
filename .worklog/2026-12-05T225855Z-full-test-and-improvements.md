# Full test and what could be improved

**Their words:**
- "Do a full test, and tell me what can we improve. Keep respecting the core capabilities and how it's scored" [pasted: screenshot of the six core capabilities and "How it's scored", about 15 lines]

**What I did:**
- I ran the unit tests and the smoke test on macOS and in three Linux containers (Python 3.8, 3.13, 3.12 Alpine): 76 tests pass everywhere; `./check` is clean.
- I ran about 55 real sessions on the current code, each with only the plugin loaded:
  - the bookshelf scenario three times: 57/57 checks;
  - the express scenario: 20/21;
  - the video dry run: 18/20.
- I had the judge model grade what was kept: 8, 8, 10 (bookshelf), 9 (express), 10 (dry run). No duplicates, contradictions or secrets.
- I read the transcripts behind every miss:
  - Express miss, a real bug: Claude kept the "run npm install first" lesson as `--kind failure` with the error message as its quote. My rule "a failure with a quote and no matching failure was said by the person" relabelled it "said by" the person, with the error text as their words.
  - Both dry-run misses are my scorer: Claude scoped the money rule to `src/**`, so it is in `.claude/rules/`, and the checker only looks in CLAUDE.md. But the narrowing itself is a weak spot: the person said "all prices".
  - Judge 8 (try 2): Claude added an unrelated claim to a lesson ("GET /books needs no API token").
  - Judge 8 (try 1): a thin reason on the logging rule that my reason check let through.
- I also listed what the test does not cover: who said it when the person reports someone else's decision (no `--by` guidance), task rules (`--when`, used once in 55 sessions), a longer project with many rules, and Windows.
- I changed no plugin code.

**Files changed:**
- `.worklog/` (this entry)

**Where it stands:** Waiting for them to choose which improvements to make.
