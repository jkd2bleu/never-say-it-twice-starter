# Reason-quality check

**Their words:**
- "add the reason-quality check"

**What I did:**
- I added a reason check to `nsit add` / `nsit replace` (`reason_problems` in `solution/nsit/cli.py`). The rule is always kept. A weak reason gets a "Reason check" line with the exact `nsit replace … --why` to fix it. Weak means:
  - missing, or a habit instead of a reason ("project convention", "consistency", "best practice");
  - a story ("it was left in twice", "the user asked for it");
  - a repeat of the rule;
  - the old reason left on a changed rule.
  It works clause by clause.
- My first version missed "Project logging convention" (alone and with the "left in twice" story). I reworked it; it now classifies all 15 real examples from the test runs correctly, good and weak.
- I told Claude about it in the session-start note and the `remember` skill, and added unit tests.
- Real run 1 (express + bookshelf ×3):
  - reasons got concrete (e.g. "console.log in library code writes to every consuming app's stdout");
  - judge 9, 9, 10, 9 (before: 9, 9, 9, 10);
  - express 21/21.
  - One issue: fixing only a reason created a new rule id and appended an "(earlier reason …)" echo.
- I fixed that: a replace with the same text updates the rule in place (same id, history noted), and an earlier reason is carried over once, only if the new one doesn't already cover it.
- Real run 2: express 21/21; judge 9, 9, 9, 10; the reason check fired 6 times, every time a changed rule kept the old reason, and Claude fixed each one in place; no "earlier reason" echoes left.
- Two bookshelf misses were my scorer:
  - it counted the phrase "integer cents" (rule + reason + quote) instead of rule lines;
  - it only looked in CLAUDE.md, while Claude had scoped the money rule to `src/**`.
  Fixed; both runs now score 57/57.
- In one try Claude also kept a lesson on its own after the macOS `sed \b` problem ("for word-boundary renames use `perl -pi`").
- Honest outcome: reasons are better, but the judge's average didn't move (it hovers at 9 with an occasional 10). Its remaining remarks are about inferred reasons and extra claims Claude bundles into a rule.
- 76 unit tests pass; the Linux container and smoke test pass; `./check` is clean. I updated the README.

**Files changed:**
- `solution/nsit/cli.py`, `store.py`, `hooks.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_nsit.py`, `demo/check-run.py`, `README.md`
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Left: the video, then on Tuesday the push, the install test from GitHub (and Windows CI), and the submission.
