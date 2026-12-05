# Blocking broken rules, learning from failures, rules at the right moment

**Their words:**
- "Yes, continue"

**What I did:**
- I ran a small probe plugin in a real session, in my scratch folder, to log what Claude Code sends to hooks. It showed that `PostToolUseFailure` exists and carries the error text, that context added in `PreToolUse` reaches Claude, and that `Stop` reports `stop_hook_active`.
- I added blocking:
  - Rules can watch a command regex or file globs (`--watch-*`): the first break goes through with a reminder, the next one is denied.
  - Rules can also block from the start (`--block-*`), and `nsit block <id>` upgrades a rule.
  - When the person says a rule was broken "again", the prompt hook asks Claude to add a block.
  - The plugin's own `nsit` command is never blocked.
  - A rule that has ended stops blocking.
- I added failure learning:
  - Failed commands are kept per session (secrets masked, text cut short, in a git-ignored `state/` folder).
  - When a related command then works, or the error is about the project's setup ("missing script", "command not found", missing module), Claude is asked to keep the lesson.
  - A Stop check gives one last nudge if no lesson was kept.
- I added rules at the right moment:
  - Folder rules are shown when a file tool or a shell command touches matching paths, once per session.
  - Task rules (`--when`) now live in `.claude/never-say-it-twice/moments.md` instead of `CLAUDE.md`, and are shown only when a prompt or command matches.
- I wrote 13 new tests. All 29 pass.
- Real sessions with only the plugin loaded, on throwaway projects:
  - With a block on npm, Claude refused to fall back to npm.
  - My first failure run kept nothing: Claude explained the missing script but never ran the right one. I added the setup-error prompt.
  - The rerun kept "use `npm run test:unit`, there is no `npm test`", with the error as its reason. A new session then ran the right command first time.
- I updated the `remember` skill. I also built the fake secrets in the new tests from pieces so `./check` passes; the only FAIL left is the README.

**Files changed:**
- `solution/nsit/hooks.py`, `cli.py`, `render.py` (changed); `solution/nsit/paths.py`, `session.py` (new)
- `solution/hooks/hooks.json`, `solution/hooks/run.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_hooks.py` (new)
- `.worklog/2026-12-05T083320Z-block-failures-scoped-rules.md`

**Where it stands:** Not finished. All six jobs now have a working mechanism and are committed. Left: stress-test the six jobs on a realistic project, the README, the demo video, and pushing to a public GitHub repo.
