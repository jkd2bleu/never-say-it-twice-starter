# Tested on expressjs/express and fixed what it showed

**Their words:**
- "Can you test on another public project and evaluate ?"

**What I did:**
- I shallow-cloned the public expressjs/express repo (1.6 MB) into my scratch folder.
- I set up a copy with:
  - a team CLAUDE.md with traps: a missing `npm run test:unit`, a moved `lib/router/index.js`, a duplicate line, "never `npm publish`", "don't edit `History.md`";
  - a stray `console.log` in `lib/application.js`;
  - an unmerged `docs-v5` branch.
- I played 11 fresh sessions covering the six jobs, and scored them with a new scorer.
- Run 1: 16/21, judge 8/10. Two real gaps:
  1. A repo-wide `grep -rl … . | xargs sed -i` edited `examples/` despite the folder block, because the command never named the folder.
  2. After Claude correctly rewrote the stale router line ("…not a file in `lib/`"), my hand-written-rule reader took it as a ban on editing `lib/`. That blocked the `console.log` fix in E8 and E9; Claude spotted the misreading.
- Fixes:
  - Repo-wide writing commands that sweep over a protected folder are blocked unless the folder is excluded.
  - Every protected file is snapshotted before a shell command, and any change is reported afterwards with the `git checkout --` to undo it.
  - Hand-written lines only count as prohibitions with real prohibition words: a plain "not" only in "use `A`, not `B`", and paths need an editing verb. File names like `History.md` now count as paths (that rule had not been watched at all).
- Run 2: 19/21. Remaining: a quote missing on a replaced rule (judge), and a "run `npm install` first" lesson missing.
  - I added an automatic quote, and said in the nudges that missing tools or dependencies count as lessons.
- Run 3 (express + bookshelf ×3): the judge found my automatic quote had taken a message from an earlier session (7/10 twice).
  - Now only the latest message of the current session is used, and only if it shares words with the rule.
  - Setup failures of a tool the lesson names are linked.
- Run 4: bookshelf 57/57 ×3; judge 9 (express) and 9, 9, 10 (bookshelf), every rule complete, every quote matching its rule. Express 19/21:
  - one false block: an explicit `sed -i a.js b.js && grep -rn x .` was counted as repo-wide. Now only the writing stage counts. Unit test added from that exact command.
  - two scenario flaws in my scorer (nothing left to change after the merge; no command failed in E7). Rescored: 21/21. The false-block fix was unit-tested but not re-run in a full express round.
- I added `demo/express-scenario.sh` (clones express itself) and `demo/check-express.py` to the repo, and updated the README. Linux containers: all tests and the smoke test pass. 73 unit tests pass; `./check` is clean.

**Files changed:**
- `solution/nsit/hooks.py`, `cli.py`, `written.py`
- `solution/tests/test_hooks.py`
- `demo/express-scenario.sh`, `demo/check-express.py` (new)
- `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left: the video, then on Tuesday the push (CI will run on Windows then), the install test from GitHub, and the submission.
