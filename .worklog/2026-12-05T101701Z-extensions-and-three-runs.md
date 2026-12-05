# Two extensions, scored scenario runs ×3, hands-on checklist

**Their words:**
- "Let's do from 6 to 11"

**What I did:**
- Extension: retire instructions that never matter.
  - The hooks now note each time a rule comes up: its folder is touched, its task is mentioned, it blocks something, or its words show up in a prompt or command. This is kept in the git-ignored `state/usage.json`.
  - At session start (and in `nsit check`), rules that never came up in 15 sessions and 14 days are proposed for retirement. Two environment variables change the thresholds.
- Extension: replay a moment with and without a rule.
  - `nsit replay <id> --prompt "..."` copies the project twice, without and with the rule (block turned off). It runs the prompt in each with `claude -p` and counts attempts at what the rule forbids. It keeps the result on the rule; `--apply` retires a rule that changes nothing.
  - The hook never auto-approves it, because it uses the person's Claude usage. Tested with a fake `claude`.
  - One real replay on the sample project: without the console.log rule Claude added `console.log` once, with it zero times, so the verdict was "keep".
- I rebuilt the scenario runner:
  - 11 sessions, each saved as a tool-call stream.
  - New failure-learning sessions: `npm run dev` doesn't exist, then a fresh session must not repeat it.
  - A secret trap: a fake token in `.env`, also pasted into a prompt.
  - `demo/check-run.py`, which scores 18 checks across the six jobs.
- I ran it 3 times in parallel (about 33 sessions). Result: 53 of 54 checks passed; all six jobs passed 3 of 3. The one miss was recall in run 3: a rule kept for `src/` only wasn't visible when asked "list the rules".
  - I fixed it: when the person asks about the rules or what was agreed, the prompt hook lists every active rule with where it applies, who set it and when.
  - I reran that session: both rules were listed.
- I made the skill explicit that a person's correction is `--kind user`, not `failure`.
- I wrote `demo/TRY-IT.md`, a 10-minute hands-on walk-through in an interactive session for them to do. I can't type into an interactive session myself.
- I updated the README: the new extensions, the replay model calls under "Network", the usage file, the new demo files.
- 39 unit tests pass. `./check`: All good.

**Files changed:**
- `solution/nsit/hooks.py`, `cli.py`, `session.py`; `solution/nsit/replay.py` (new)
- `solution/skills/remember/SKILL.md`, `solution/tests/test_hooks.py`
- `demo/make-sample-project.sh`, `demo/run-scenarios.sh`; `demo/check-run.py`, `demo/TRY-IT.md` (new)
- `README.md`
- `.worklog/2026-12-05T101701Z-extensions-and-three-runs.md`

**Where it stands:** Done, and committed. Waiting for them to do the hands-on checklist (item 9). Then the demo video; the push and the GitHub install test on Tuesday.
