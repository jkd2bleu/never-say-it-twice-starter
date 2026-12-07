# Why nsit was refused on Social Event

**Their words:**
"Why do I see this message on the Social Event project ?

"Le hook du projet m'a demandé d'enregistrer cette règle dans son outil nsit. Je n'ai pas pu l'exécuter : l'accès m'a été refusé. Elle n'est donc notée que dans le tableau des décisions.""

**What I did:**
- I read the Social Event session transcript. That session was in auto permission mode. Claude's first nsit call was `nsit --help 2>&1 | head -60; nsit list 2>&1 | head -30`. The plugin only auto-approved nsit run alone, so this call went to the auto-mode classifier, which denied it ("Unauthorized Access": a script outside the project). Claude then wrote the decision into the decisions table of vision-produit.md instead. My earlier test runs used acceptEdits mode, so they never hit this.
- I changed the auto-approval. It now also covers nsit commands chained with ;, && or ||, `2>&1` or `2>/dev/null`, and output piped into read-only filters (head, tail, grep with a pattern only, wc, sort without -o, uniq, cut, cat). File redirects, other programs, tee, background jobs and substitutions are still not approved. I added 9 test cases.
- I added a line to the session-start note: run nsit on its own, and if a call is refused, run it again alone rather than recording the rule elsewhere.
- I ran all tests (100 pass, 1 skipped), the smoke test and ./check. I ran one real French session in auto mode on a throwaway copy of Social Event: `nsit list | head -20` and `nsit add` both ran with no denial, and the rule was kept in French with its reason. I deleted the copy.
- I committed the fix.

**Files changed:** solution/nsit/hooks.py, solution/tests/test_nsit.py

**Where it stands:** done. The light/dark decision from that session is still only in vision-produit.md; the person can ask Claude there to keep it as a rule.
