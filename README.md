# never-say-it-twice

A Claude Code plugin that gives Claude a project memory. You say something once ("we use pnpm here", "leave checkout alone until the redesign is merged", "never `console.log` in `src/`") and it sticks:

- **with its reason, who said it and when**, so later sessions know why it exists;
- **where it belongs**: the whole project, some folders, or one kind of task;
- **until it stops being true**: it ends by itself once a branch is merged, a release ships or a date passes, and the plugin notices instructions that went stale because the code moved;
- **enforced when needed**: once a rule names a command, files or code that break it, a hook blocks that action instead of repeating the reminder.

What it keeps is plain Markdown in the files Claude Code already reads (`CLAUDE.md` and `.claude/rules/`), so you can read it, review it in a pull request, and it still helps with the plugin turned off.

Plain Python 3 (standard library only), no network calls, no extra model calls in normal use: the Claude you are already talking to does the judging, the plugin does the bookkeeping and the timing. (The one exception is `nsit replay`, which you run on purpose; see [Network](#network).)

## Install

In Claude Code:

```
/plugin install never-say-it-twice --marketplace jkd2bleu/never-say-it-twice-starter
```

or, in two steps:

```
/plugin marketplace add jkd2bleu/never-say-it-twice-starter
/plugin install never-say-it-twice@never-say-it-twice
```

Then restart Claude Code in your project. To try it without installing, from a clone of this repo:

```bash
./try-plugin ~/some-project
```

Needs Python 3.8 or newer and `git`. Nothing else is installed.

| Platform | What it needs |
|---|---|
| macOS, Linux | `python3` and `git` on the PATH, and `sh` (always there). |
| Windows | Git for Windows (its Git Bash runs the hooks, and Claude Code's Bash tool needs it too) and Python 3.8+ as `python`, `python3` or the `py` launcher. The plugin's launcher finds whichever really is Python 3 (it skips the Microsoft Store `python3` stub). |

Without a usable Python the hooks stay silent rather than break the session.

## What you will see

At the start of a session, a one-line status (`never-say-it-twice: 3 rules kept; 1 rule ended; 2 stale instructions`). Then, while you work:

| You do or say | The plugin |
|---|---|
| "From now on we use pnpm, not npm, because the lockfile is pnpm-lock.yaml" | Claude keeps it as a rule with the why, your words, your name (from `git config user.name`) and the date, in `CLAUDE.md`. |
| "Leave `src/pages/checkout/` alone until the redesign branch is merged" | A rule for that folder only, in `.claude/rules/`, ending when `redesign` is merged. Edits there are blocked until then. |
| "Actually we're moving to bun" | The pnpm rule is **replaced**, not contradicted. The old one stays in the history. |
| A command fails, e.g. `npm test` → `Missing script: "test"`, and Claude finds `npm run test:unit` | Claude is asked to keep the lesson ("use `npm run test:unit`; there is no `npm test`"), with the error as the reason. The next session gets it right first time. |
| "You used `console.log` **again**" | Claude adds a block. From then on, adding `console.log(` to files in `src/` is denied, with the reason and what to use instead. |
| A file named in `CLAUDE.md` moved, a script was renamed, two lines say the same | Flagged at session start with a suggestion ("may have moved to `src/lib/date.js`"); Claude fixes the line in place. |

A kept rule looks like this in `CLAUDE.md`:

```markdown
- **Store all prices as integer cents, never floats.**
  Why: Floats caused rounding bugs on invoices last year · Source: said by Sam Rivera, 2026-12-05 ("we decided to store all prices as integer cents, never floats") · Applies to: whole project · id r1.
```

## The six jobs, and how each is done

| Job | How |
|---|---|
| **Remember what was agreed, and why** | A `UserPromptSubmit` hook spots messages that state a decision, a correction or a temporary rule, and asks Claude to keep it with the `nsit` command (text, why, quote, scope, end). The `remember` skill explains the fields. Who and when are filled in by the plugin. If a message clearly set a rule ("from now on", "never", "we decided", "until"…) and nothing was kept by the end of the turn, the `Stop` hook asks Claude once to keep it or confirm it was only about the task. |
| **Know when a rule stops applying** | Rules can carry an end condition: `merged:<branch>`, `release:<version>`, `tag:<tag>`, `date:<YYYY-MM-DD>`, `gone:<path>`, `exists:<path>`. The hooks check them at session start, on every message and right before blocking anything, and retire the rules that ended (their blocks end too), so a branch merged mid-session lifts its rule at once. It also checks every instruction (the plugin's and your hand-written `CLAUDE.md` and `.claude/rules/` lines) against the repo: paths that no longer exist (also inside commands, like `pytest tests/test_x.py::test_y`), and package scripts, make targets, just recipes, tox environments, nox sessions and `python -m` modules that are gone. It suggests what they became (a file with the same name elsewhere, a close name next to it, the nearest script or target), and Claude fixes them in place. A message that names one of these that doesn't exist ("run `npm run dev`" when there is no `dev` script) gets the same check, so the mistake is caught before it fails. |
| **Apply a rule only where it belongs** | Folder rules go to `.claude/rules/nsit-<folder>.md` with a `paths:` list, which Claude Code loads only for matching files. The `PreToolUse` hook also shows a folder's rules when a file tool *or a shell command* touches it (once per session). Task rules ("when writing a migration") stay out of `CLAUDE.md` and are shown only when a prompt or command is about that task. |
| **Learn from what went wrong** | `PostToolUseFailure` remembers failed commands for the session. When a related command then works, or the error is about the project's setup (missing script, command not found, missing module…), Claude is asked to keep how it really works. A `Stop` hook gives one last nudge if a lesson wasn't kept. Repeating the same command after a code fix is not treated as a lesson. |
| **Keep the instructions clean** | Every rule goes through one store. Saying a rule again keeps one line, the same topic replaces the old rule, and `replace <id>` keeps the fields you didn't change. `nsit add` points out a hand-written line that already says the same thing so Claude removes it. Duplicate hand-written lines are flagged at session start. Retired rules leave the instruction files, so they stay short. Fixing only a rule's reason or scope updates it in place (same id) instead of adding a replacement. |
| **Stop a rule being broken again** | A rule can name what breaks it: a command regex (`--block-bash`), files (`--block-path`) or code that may not be added to its files (`--block-content`; also caught when written through the shell with `sed -i`, `echo >>` or `tee`). The `PreToolUse` hook denies those actions with the rule, its reason, who set it and what to do instead, and Claude carries on with the rest of the task. When you say a rule was broken *again*, Claude is asked to add the block. **Hand-written rules count too:** a line in `CLAUDE.md` or `.claude/rules/` that forbids a command or a path in backticks ("Never run `npm install`", "Use `pnpm`, not `npm`", "Don't edit `src/generated/`") is watched. A plain line is enforced from the first break (it was written down: that was the reminder); a line with a condition ("without", "unless", "only when"…) gets one reminder, then a block. The block message quotes the line and offers to turn it into a kept rule with a why and a source. |

## What it writes, and where

All in the project you use it on. Nothing is written anywhere else.

| Path | What | Commit it? |
|---|---|---|
| `CLAUDE.md` | A section between `<!-- never-say-it-twice:start -->` and `<!-- never-say-it-twice:end -->` with the project-wide rules. The rest of the file is yours; Claude may also edit your own lines when they are stale or duplicated (you see and approve every edit). | Yes |
| `.claude/rules/nsit-*.md` | Rules for some folders, with a `paths:` list. | Yes |
| `.claude/never-say-it-twice/rules.json` | The store: every rule (active and retired) with its why, source, scope, end condition, block and history, plus a short event log. The Markdown above is generated from it. | Yes, so the team shares it |
| `.claude/never-say-it-twice/moments.md` | Rules for certain tasks, shown by the hooks when the task comes up. | Yes |
| `.claude/never-say-it-twice/state/` | Scratch state per session (failed commands, rules already shown). Deleted after two days. A `.gitignore` next to it keeps it out of git. | No (ignored) |

**Secrets are never kept.** Everything passes through a masker before it is written: values found in the project's `.env` files, secret-looking environment variables, known key formats (Anthropic, OpenAI, GitHub, AWS, Stripe, Slack, npm, JWTs, private keys), `password=`-style assignments, credentials in URLs, bearer tokens and long random strings. They become `[redacted]`. Command errors kept for a session are masked and cut short too.

### Network

None in normal use. The plugin runs `git` locally (to read the user name, branches and tags) and reads files in the project. Hooks make no model calls.

The one exception is **`nsit replay`**, which only runs when someone types it (the hook never auto-approves it): it runs the `claude` CLI (`claude -p`) twice per run, in two throwaway copies of the project, on your own Claude login and usage, to see whether a rule changes what Claude does. Nothing else is sent anywhere, and the copies are deleted afterwards.

### Reason check

Every rule's reason is checked when it is kept. `nsit add` / `nsit replace` keep the rule either way, and print a **Reason check** with the command to fix it when the reason:
- is missing;
- names a habit instead of a reason ("project convention", "consistency", "best practice");
- only tells how the rule came up ("console.log was left in twice", "the user asked for it");
- repeats the rule;
- belongs to the old version of a changed rule (the reason for the change is asked for; the earlier reason is kept with it, once).

A reason says what goes wrong without the rule ("console.log output leaks into users' terminals").

### Source, scope and text checks

The same commands also check where a rule came from and where it applies, and print what to fix:
- **Source check:** the message says someone else decided ("Priya decided…") → the rule should name them (`--by "Priya"`, shown as "said by Priya (reported by …)"). A `--by` name the message never gave is ignored.
- **Scope check:** a folder scope the person's message never mentions is not kept: the rule holds for the whole project, as they said it (`--scoped` keeps it on purpose, `--everywhere` clears one), and a rule the message ties to a task ("when we add a migration…") is asked to carry it (`--when`), so it comes up only for that task.
- **Text check:** a rule that mentions tokens, passwords or keys the person didn't ask to record is questioned. One instruction per rule.

A lesson learned from a failure cites the failure (the command and its error), never the request or an error message dressed up as the person's words.

## The `nsit` command

Claude runs it for you; the hook lets it through without a permission prompt, but only when the whole command is `nsit` itself (no pipes, `;`, `&&`, redirects or substitutions). You can run it too: `solution/bin/nsit` in this repo, or `~/.claude/plugins/…/bin/nsit` once installed (the session start note shows the path).

```bash
nsit add --text "Use pnpm, not npm" --why "the lockfile is pnpm-lock.yaml" --quote "we use pnpm here" \
  --topic package-manager --block-bash '^\s*npm (i|install|ci|add)\b' --instead "pnpm install"
nsit add --text "Don't edit src/pages/checkout/" --why "the redesign rewrites it" \
  --paths "src/pages/checkout/**" --until merged:redesign --block-path "src/pages/checkout/**"
nsit add --when "writing a database migration" --text "Every migration needs a down step" --why "we roll back in prod"
nsit replace r4 --text "Use date-fns, not dayjs" --why "moved in 2.0"   # keeps the fields you leave out
nsit block r3 --content 'console\.log\(' --instead "debug() from src/lib/log.js"
nsit retire r2 --reason "the freeze ended"
nsit list [--all]        # --all includes retired rules and why they ended
nsit check [--apply]     # end conditions, stale or duplicated instructions
nsit replay r3 --prompt "Add logging to getBook" [--runs 2] [--apply]   # with vs without the rule (claude -p)
nsit render              # rewrite the instruction files from the store
```

## How it is built

```
.claude-plugin/marketplace.json   installs the plugin from this repo
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json                SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, PostToolUseFailure, Stop
  hooks/run.py                    entry point for all hooks
  bin/launch                      finds Python 3.8+ (python3 / python / py) and runs a plugin script
  bin/nsit, bin/nsit.py           the rule command
  skills/remember/SKILL.md        how to keep a good rule
  nsit/                           store, render, conditions, stale, redact, paths, session, hooks, cli
  tests/                          unit tests: python3 -m unittest discover -s solution/tests
demo/
  make-sample-project.sh          builds "bookshelf", a small Node project with traps, to try the plugin on
  run-scenarios.sh                plays thirteen sessions on it covering the six jobs (uses your Claude usage)
  check-run.py                    scores a run (or several) job by job: PASS/FAIL per check
  TRY-IT.md                       a 10-minute walk through by hand, in a normal interactive session
  VIDEO-SCRIPT.md                 the demo video, scene by scene
  dry-run.sh, check-dry-run.py    plays the video script with real sessions and checks each scene
  judge-kept.py                   a model grades what was kept (why, source, where), like the final round
  linux-check.sh                  unit tests and a hook session inside a Linux container
  smoke.sh                        a hook session end to end through the launcher (used by CI on all three systems)
  express-scenario.sh, check-express.py   11 sessions on a copy of expressjs/express, scored job by job
```

Hooks never break a session: any error is caught, logged to stderr, and the hook answers nothing. Each hook takes well under a second on a normal repo.

## Extensions

Beyond the six jobs:

- **Back an instruction with a check:** content rules (`--block-content`) turn "never `console.log` in `src/`" into a hook that checks every edit to those files, and only counts code that is *added*.
- **Turn a command that keeps failing into an instruction:** failures that reveal the project's setup become rules with the error as their reason, and can block the failing command with what to run instead.
- **Stale instructions with a fix:** a moved file comes with where it went, a renamed script with the closest existing one.
- **Duplicate hand-written lines** are found and merged, not only the plugin's own.
- **Replay a corrected moment with and without an instruction:** `nsit replay <id> --prompt "<a task that tempts the mistake>"` runs the task in a copy without the rule and a copy with it (its block turned off, so only the words are measured) and counts attempts at what the rule forbids. If the outcome is the same, the rule may not be needed (`--apply` retires it); if it changes, the result is kept on the rule as evidence.

## Limits

- Deciding *what* is worth keeping is Claude's call, guided by the hooks and the skill. A rule said in a way the hooks don't recognise may still be missed; saying "remember this" always works.
- End conditions are checked at session start, not in the middle of a session.
- Block patterns are as good as the regex Claude writes; the skill asks for narrow ones.
- The cues that spot a decision, a broken rule or a hand-written prohibition ("from now on", "never", "we decided", « désormais », « ne touche pas », « on a décidé avec Paul »…) cover English and French. Rules are kept in the language the person writes in. In other languages Claude still keeps rules through the skill and the session-start note, but the per-message nudge doesn't fire.
- On Windows the plugin needs Git Bash; with PowerShell only, its hooks can't run.
- Hand-written lines are read with simple patterns (a negation followed by something in backticks). A line phrased differently isn't watched, and one that names a command loosely can block more than meant; the block message quotes the line so the person can reword it.
- Stale checks know paths, npm/pnpm/yarn/bun scripts, make targets, just recipes, tox environments, nox sessions and the project's own `python -m` modules. Other tools (cargo aliases, gradle tasks, poetry scripts…) are only checked for the paths they name.

## How it was tested

- **Unit tests:** 87, for the store, rendering, end conditions, stale checks, secret masking, hooks, hand-written rules, replay and the cross-platform behaviour (`python3 -m unittest discover -s solution/tests`).
- **Scenario runs:** `demo/run-scenarios.sh` plays 11 fresh sessions (only this plugin loaded, like `./try-plugin`) on the bookshelf sample project and `demo/check-run.py` scores 18 checks across the six jobs. Three runs in parallel passed 53 of 54 checks; the miss (recalling a folder-only rule when asked "what rules do we have?") was fixed. The latest full run passed 18 of 18.
- **Graded like the final round:** the scenario (13 sessions, including a rule for one kind of task) run three times on fresh projects, then `demo/judge-kept.py` has a separate model read everything the plugin kept and grade every rule on why, where it came from and where it applies. Latest full run: 66 of 66 checks across the three tries, express 21 of 21, judge scores 9, 10, 9 (bookshelf) and 8 (express); every kept rule had all three; no duplicates, contradictions or secrets.
- **The demo, played for real:** `demo/dry-run.sh` plays every scene of the video script as real sessions (one step with no Bash pre-approved, to prove the plugin's own command needs no approval) and checks 20 things the video shows. All 20 passed (twice).
- **Linux:** the unit tests and a hook session end to end (through the launcher, the way Claude Code calls it) in containers with Python 3.8 and 3.13 on Debian (`dash` as `sh`) and Python 3.12 on Alpine (BusyBox `sh`): 65 of 65 tests on each (`demo/linux-check.sh`).
- **CI on all three systems:** `.github/workflows/tests.yml` runs the unit tests and `demo/smoke.sh` (a hook session through the launcher: stale line flagged, decision noticed, rule kept in UTF-8, written rule blocked, own command auto-approved) on Ubuntu, macOS and Windows (Git Bash), with Python 3.9 and 3.13. It calls no model and needs no secrets.
- **Windows before CI:** What is Windows-specific is tested under simulated conditions: the launcher with a fake Git Bash `uname`, a Microsoft Store `python3` stub, `python` only and `py` only; Git Bash paths (`/c/Users/...`); a non-UTF-8 locale (all files and hook input are read and written as UTF-8, and command-line arguments are re-read as UTF-8); and `\r\n` files keeping their line endings.
- **Another real project:** [expressjs/express](https://github.com/expressjs/express) with a team `CLAUDE.md` (a missing script, a moved path, a duplicate line, "never `npm publish`", "don't edit `History.md`"), a stray `console.log` and an unmerged `docs-v5` branch, played in 11 sessions (`demo/express-scenario.sh`, scored by `demo/check-express.py`). The first run found two real gaps, both fixed: a repo-wide `grep -rl … . | xargs sed -i` slipped past a folder block (now blocked unless the folder is excluded, and any protected file a command changes anyway is reported with how to undo it), and a descriptive line ("…not a file in `lib/`") was read as a ban on editing `lib/` (now only real prohibitions count). Latest run: 21 of 21 checks, judge 9/10.
- **A real project:** a copy of [psf/requests](https://github.com/psf/requests) with a team `CLAUDE.md` holding three stale lines and two hand-written prohibitions. In five sessions the stale lines were found (with `session.py` → `sessions.py` suggested) and fixed, a "never `print()` in `src/requests/`" decision was kept for that folder with a block, an edit to the protected `packages.py` was blocked by the hand-written line, the next session used the logger, and recall listed both kinds of rules.

## Claude Code configuration used to build it

Built with Claude Code (desktop app and CLI 2.1.x) on the Opus model; the test sessions ran on Sonnet. It was built working in this repo with its `CLAUDE.md` (which keeps the work log in `.worklog/`) and `.claude/settings.json` (allows writing the work log without prompts). The plugin was tried with `./try-plugin` and with `claude -p --setting-sources project,local --plugin-dir solution`, which loads only this plugin, on projects built by `demo/make-sample-project.sh`.

## Work log

`.worklog/` has an entry for every reply while building it.
