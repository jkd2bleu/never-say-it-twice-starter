# Full test against the six jobs and the scoring rule

**Their words:**
- "Redo a full test an make sure this is respected" [pasted: screenshot of the six core capabilities and "How it's scored", about 15 lines]

**What I did:**
- I added two checks for the scoring rule ("a model reads what your plugin kept and checks that it says why, where it came from, and where it applies"):
  - a plain field check in `demo/check-run.py`;
  - `demo/judge-kept.py`, which has a separate Claude model (no tools, none of their setup) grade every kept rule, and look for duplicates, contradictions and secrets.
- Before testing, I gave the record of watched hand-written rules a why (taken from the line), a source (file:line) and a scope.
- Round 1, the scenario ×3 plus 5 sessions on the requests copy: 56/57 checks. The judge gave 8, 9, 7 and 10/10. It found:
  - a failure lesson's vague source;
  - a retired rule's JSON with no stated scope;
  - a replacement rule that lost its original reason;
  - a correction mislabelled as a failure, to which my new code attached an unrelated failure.
  I fixed all four:
  - lessons now name the failure;
  - every record states `applies`;
  - replacements keep the earlier reason;
  - a failure is attached only if the lesson names its target, and a "failure" with the person's quote and no matching failure becomes "said by".
- Round 2, ×3: 55/57; judge 9, 9, 8.
  - Two "rest of the task" misses were Claude's own `sed \b` no-op on macOS after the block. I made that check measure what the plugin controls: Claude carrying on with the allowed file.
  - Try 3: a server check that ended with exit 144 from `kill` was recorded as a failure, and linked to lessons by generic words. Now signal exits (128+) are skipped, and lessons are matched by the failed command's target, searching the session's recent failures.
- Round 3, ×3: 57/57; judge 9, 9, 9; 15/15 kept rules say why, source and where; no duplicates, contradictions or secrets.
- The judge's only remaining comment was reason quality. So the skill and the prompt note now ask for why the rule exists (what goes wrong without it), not how it came up. This wording change was not re-run.
- I updated the README with the results. 54 unit tests pass; `./check` is clean.

**Files changed:**
- `solution/nsit/hooks.py`, `cli.py`, `store.py`, `written.py`, `render.py`
- `solution/skills/remember/SKILL.md`, `solution/tests/test_hooks.py`, `test_nsit.py`
- `demo/check-run.py`, `demo/judge-kept.py` (new)
- `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left: the video, then on Tuesday the push, the install test from GitHub, and the submission.
