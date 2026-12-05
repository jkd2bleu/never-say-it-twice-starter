# First build: rule store, CLI, hooks, skill

**Their words:**
- "Yes, start building"

**What I did:**
- I wrote the plugin core in `solution/nsit/` (Python 3, standard library only):
  - a rule store in `.claude/never-say-it-twice/rules.json`, which merges duplicates and replaces a rule with the same topic in place;
  - secret masking for `.env` values, known key formats, `KEY=value` lines, URL credentials and random-looking strings;
  - output of project-wide rules to a marked section of `CLAUDE.md`, and folder rules to `.claude/rules/nsit-*.md` with `paths:`;
  - end conditions (date, merged branch, tag, release, a file appearing or disappearing);
  - a stale check that finds paths and package/make scripts that no longer exist, with a guess at the new name.
- I wrote the `nsit` command (`solution/bin/nsit`), three hooks (session start, prompt, a Bash pre-check that lets `nsit` run without asking), and a `remember` skill.
- I wrote 16 unit tests in `solution/tests/`. One failed because Python 3.9's `glob` returns missing folders for `dir/**`; I fixed it and all 16 pass.
- I ran two real Claude Code sessions with only the plugin loaded, on a throwaway project in my scratch folder:
  - Session 1 saved "use pnpm, not npm" with the reason and their quote.
  - Session 2 replaced it with the bun rule in place; the old rule is kept as retired.
- `claude plugin validate` passes. It warns that there is no author, and the plugin directory check (not needed for the hackathon) wants a LICENSE.
- I added `.gitignore`. They had set their own name as owner in `.claude-plugin/marketplace.json`; I committed that change as they made it.
- Not built yet: blocking broken rules, learning from failed commands, showing folder rules on Bash commands.

**Files changed:**
- `.gitignore`
- `solution/nsit/__init__.py`, `store.py`, `redact.py`, `render.py`, `conditions.py`, `stale.py`, `cli.py`, `hooks.py`
- `solution/bin/nsit`, `solution/hooks/run.py`, `solution/hooks/hooks.json`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_nsit.py`
- `.claude-plugin/marketplace.json` (their edit, committed)
- `.worklog/2026-12-05T082552Z-first-build-store-hooks.md`

**Where it stands:** Not finished. Day 1 is done and committed. Next: blocking rules that keep getting broken, learning from failures, and folder rules for Bash commands.
