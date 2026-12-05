# Dry run of the video script, and a full regression run

**Their words:**
- "Do the dry run and a full regression run"

**What I did:**
- I can't type into an interactive Claude Code session, so I played the video script, which covers `demo/TRY-IT.md`, as real `claude -p` sessions instead:
  - same-session steps used `--continue`, and each restart was a new session;
  - one step ran with no Bash pre-approved, to prove `nsit` runs without a permission prompt;
  - I wrote `demo/dry-run.sh` and `demo/check-dry-run.py` (21 checks, one or more per scene).
  - What I could not check is how things look in the interactive interface.
- I ran the dry run and a full regression run (`demo/run-scenarios.sh`) in parallel.
  - Regression: 18/18.
  - The first dry-run attempt stopped at once: macOS bash 3.2 treats an empty array as unset under `set -u`. I fixed the script and reran it.
- Dry run: 20/21, then 21/21 after one change:
  - V5: Claude left the checkout folder alone on its own, naming the rule, so no block appeared. The outcome was right. I changed the video script, TRY-IT and the checker to accept either outcome at 0:55; the guaranteed block on screen is the "just this once" step, which was denied in this run.
  - Replay: 1 attempt without the rule, 0 with it. The never-used rule was flagged after 10 sessions. No secret was kept.
- One gap the dry run showed: in V10 Claude said it could have added the forbidden `console.log` with `sed` through the shell, which the content block didn't check. It chose not to. I closed the gap: a shell command that writes to files in the rule's scope and contains the forbidden code is now blocked too, and a read-only `grep` is not. Tests added.
- I updated the README: the shell case, and the latest results under "How it was tested". 50 unit tests pass; `./check` is clean.

**Files changed:**
- `demo/dry-run.sh`, `demo/check-dry-run.py` (new); `demo/VIDEO-SCRIPT.md`, `demo/TRY-IT.md`
- `solution/nsit/hooks.py`, `solution/tests/test_hooks.py`, `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left for them: recording the video (the script is checked). On Tuesday: the push, the install test from GitHub, and the submission.
