# Push, and where CI stands

**Their words:**
"I consider we're ready. Let's do the push now"
"Where are we currently ?"

**What I did:**
- I checked that the tree was clean, that ./check passed, and that the push would be a fast-forward of the remote's main (38 commits ahead). Then I pushed main to GitHub (dea90b7..9ca81a4).
- I installed the plugin from GitHub with the one-command install, in a throwaway Claude config and project. It installed and enabled version 0.2.0, and the smoke test passed on the installed copy. I deleted the throwaway folders.
- I updated my memory about pushing: main was pushed on 2026-12-07 at the person's request, and from now on I push only when asked.
- I checked GitHub Actions through the public API. ubuntu / Python 3.13 passed. ubuntu / Python 3.9 failed before running anything: GitHub's Ubuntu 26.04 runner no longer offers Python 3.9. windows / Python 3.9 and windows / Python 3.13 failed in the "Unit tests" step; the logs need a GitHub sign-in, so I couldn't read which test failed. The two macOS jobs were still queued.

**Files changed:** none in the repo (only this entry); my memory file about pushing.

**Where it stands:** pushed and installable. Waiting for the person: CI fails on Windows unit tests and on the Ubuntu Python 3.9 setup, and fixing it needs another push.
