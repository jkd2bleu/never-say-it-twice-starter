# Windows CI fixes, and where they stand

**Their words:**
"Yes, fix and push"
"Where are we currently ?"

**What I did:**
- I changed the CI workflow so that failing tests are written as annotations, readable without a GitHub sign-in (new `.github/annotate.py`). I replaced Python 3.9 on Ubuntu with 3.10, because GitHub's Ubuntu runner no longer offers 3.9. I pushed it (dc340ea).
- From the annotations I read 7 Windows failures, all with one root cause: Windows paths with backslashes. The `launch` and `nsit` scripts looked for "/" in their own path and didn't find their folder. The check that auto-approves the plugin's own command lost the backslashes when splitting the command.
- I fixed both. The scripts convert backslashes to "/" in plain sh. The hooks show the nsit path with forward slashes and recognise it when typed with backslashes. My first version used `tr`, which a local test without `tr` caught. I had already pushed that version (3a5abbb), because my command chain didn't stop on the failed test. I then pushed the plain-sh version (672f7fb). Locally: 104 tests pass (1 skipped), the smoke test passes, and ./check passes.
- I stopped my background CI waiter because it was using up GitHub's unauthenticated API limit. I checked the Actions page in the browser pane instead: run #1 failed (the one fixed above), and runs #2, #3 and #4 are still queued, waiting for runners.

**Files changed:** .github/workflows/tests.yml, .github/annotate.py, solution/bin/launch, solution/bin/nsit, solution/nsit/hooks.py

**Where it stands:** not finished. The fixes are pushed, but CI hasn't run on them yet (queued), so the Windows fix is still unverified.
