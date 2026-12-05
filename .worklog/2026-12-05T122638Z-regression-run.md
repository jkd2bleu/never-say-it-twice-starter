# Regression run

**Their words:**
- "do the regression run now"

**What I did:**
- I ran the scenario three times on fresh projects, then scored the runs and had the separate judge model grade what was kept, as in the previous final round. This round covers the new wording for reasons.
- Results:
  - 57/57 checks; every job passed 3/3.
  - Judge: 9, 9 and 10/10; 15/15 kept rules say why, where from and where they apply.
  - No duplicates, contradictions or secrets.
- The judge's one remark (try 2): the logging rule cited "an unrelated sed error" as its failure. It was Claude's own `sed -i` syntax error while fixing the file. My matcher took the command's target to be the file `src/api/books.js`, which the rule's reason mentions.
  - I fixed it: a failure is attached to a lesson only when its target is a script, subcommand or module, not a file path. A "failure" lesson with the person's quote and no real failure stays "said by".
  - I added a test built from that exact command; 55 unit tests pass.
  - This fix was not re-run in a full round.
- I updated the README's test results. `./check` is clean.

**Files changed:**
- `solution/nsit/cli.py`, `solution/tests/test_hooks.py`, `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left: the video, then on Tuesday the push, the install test from GitHub, and the submission.
