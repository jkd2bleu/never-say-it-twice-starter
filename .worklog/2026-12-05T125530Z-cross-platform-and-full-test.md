# Cross-platform (macOS, Linux, Windows) and a full test + regression run

**Their words:**
- "Redo a full test and regression run, and make sure the plugin works well on macos, windows, and linux"

**What I did:**
- A helper agent read the Claude Code docs on Windows. It told me:
  - hooks run in Git Bash (PowerShell if Git Bash is missing);
  - `${CLAUDE_PLUGIN_ROOT}` is a `C:/...` path;
  - nothing is documented about `python` vs `python3` or text encoding.
- Cross-platform fixes:
  - every file read and write is UTF-8; hook input is read as UTF-8 bytes; `nsit` prints UTF-8;
  - command-line arguments are re-read as UTF-8 (a real crash in a Linux C locale);
  - paths use `/`; Git Bash `/c/...` paths are recognised;
  - files keep their own line endings; `rules.json` is always `\n`;
  - save retries if Windows has the file open; replay finds `claude.exe`/`claude.cmd`;
  - session scratch state is best effort, so a read-only checkout can't silence a hook.
- New launcher `solution/bin/launch` (sh): the hooks and `nsit` go through it.
  - macOS and Linux use `python3`.
  - On Windows it tries `python3`, `python`, `py -3`, skipping the Microsoft Store stub.
  - With no Python it exits quietly.
  - `bin/nsit` is now a sh wrapper; the Python entry moved to `bin/nsit.py`.
- Tests: new `test_platform.py` covers the launcher under a fake Git Bash (stub `python3`, `python` only, `py` only, no Python), Git Bash paths, a non-UTF-8 locale and line endings. Several fixes were to my own tests along the way:
  - a French prompt didn't match the English cues;
  - a fake `PATH` still contained real Python;
  - a test hook wrote scratch state into this repo. I removed that from the repo (`.claude/never-say-it-twice/`, including a committed `.gitignore`) and isolated the test.
- Linux: Docker containers with Python 3.8 and 3.13 (Debian, `dash`) and 3.12 (Alpine, BusyBox). All 65 unit tests pass in each, and a hook session through the launcher works (prompt, rule kept, written rule blocked, stop).
- Windows: not run on a real machine (none available). Only the simulated tests above.
- macOS full test on the new code:
  - the scenario ×3: 57/57;
  - the video dry run: 20/20;
  - the 5 sessions on the requests copy: stale lines fixed, scoped rule kept, protected file blocked, logger used, recall;
  - judge: 9, 9, 9, and 8 on requests.
- The judge's requests remark: a watched hand-written rule had no author or date. Its source now takes them from `git blame`. Re-judged: 9/10, 2/2 rules complete.
- I updated the README: platform needs, how each platform was tested, the limits (Windows not run for real, English-only cues, Git Bash needed on Windows). 65 unit tests pass; `./check` is clean.

**Files changed:**
- `solution/bin/launch`, `solution/bin/nsit` (new sh), `solution/bin/nsit.py` (renamed), `solution/hooks/hooks.json`, `solution/hooks/run.py`
- `solution/nsit/*.py` (cli, conditions, hooks, paths, redact, render, replay, session, stale, store, written)
- `solution/tests/test_platform.py` (new), `test_hooks.py`, `test_nsit.py`
- `demo/linux-check.sh` (new), `README.md`
- removed `.claude/never-say-it-twice/.gitignore` (test leftover)
- `.worklog/` (this entry)

**Where it stands:** Done, and committed. Windows still needs a run on a real machine. Left: the video, then on Tuesday the push, the install test from GitHub, and the submission.
