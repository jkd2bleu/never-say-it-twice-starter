# Push held until the last day; install tested from a fresh local clone

**Their words:**
- "Since it's a public repo, we'll do a push only the last day, to avoid other people cheating at us"

**What I did:**
- I noted their decision in my memory for this project: no `git push` before the last day (deadline Wed 9 Dec, 09:00 CET).
- I tested the one-command install without publishing anything:
  - I cloned this repo into my scratch folder, and installed the plugin from the clone into a throwaway Claude Code config folder, so their own setup was not touched.
  - The marketplace was added, the plugin was installed (version 0.2.0) and is enabled.
  - From the installed copy: `bin/nsit` and `hooks/run.py` keep their run permission, `nsit` kept a rule, and the session-start hook pointed Claude to the installed `nsit`.
  - I deleted the throwaway config afterwards.
- Installing from GitHub itself still needs testing after the push.

**Files changed:**
- `.worklog/` (this entry)

**Where it stands:** Waiting for them. The push and the GitHub install test are set for the last day; the demo video is still to do.
