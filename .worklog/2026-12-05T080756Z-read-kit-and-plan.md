# Read the starter kit and adapted the plan

**Their words:**
- "Kick-off announced, building has started. I have just copied the starter kit into our folder." [pasted: screenshot of the challenge page: starter kit, six core capabilities, scoring, submission, about 30 lines]

**What I did:**
- I read every file in the starter kit: README (spec), CLAUDE.md, `try-plugin`, `check`, and `solution/.claude-plugin/plugin.json`.
- I saw that the copy had skipped the hidden files (`.claude-plugin/marketplace.json`, `.claude/settings.json`, `.worklog/README.md`). Git listed them as deleted, so I restored them from the last commit with `git restore`.
- I checked the tools on this machine: Python 3.9, Node 26, and jq are installed.
- I rewrote the build plan around the six scored jobs: Python stdlib scripts, rules stored in CLAUDE.md and `.claude/rules/*.md` (scoped with `paths:`) with why/who/when/where/until on each line, hooks for timing, and a block on rules that keep getting broken. Nothing written in `solution/` yet.

**Files changed:**
- `.claude-plugin/marketplace.json`, `.claude/settings.json`, `.worklog/README.md` (restored from git, unchanged)
- `.worklog/2026-12-05T080756Z-read-kit-and-plan.md` (this entry)

**Where it stands:** Waiting for them: the design is ready, and building starts when they agree.
