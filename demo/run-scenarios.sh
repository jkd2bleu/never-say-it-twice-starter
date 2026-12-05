#!/usr/bin/env bash
# run-scenarios.sh <empty folder> [model]: plays thirteen sessions on a fresh bookshelf sample project, each a new
# Claude Code session with only this plugin (like ./try-plugin), then scores the six jobs with check-run.py.
#   S1-S2  remember what was agreed, and why; recall it later        S3-S5  a rule that ends when a branch is merged
#   S4     a rule that applies to one folder only                    S6-S7  learn from a failed command
#   S8-S9  broken again -> blocked                                   S10    replace a rule, don't contradict it
#   T1-T2  a rule for one kind of task (migrations), followed in a later session
#   S11    recall; stale and duplicated CLAUDE.md lines and a secret in .env are traps all along
# Each session's tool calls are saved as <folder>/S<n>.jsonl. Uses your Claude usage (about 13 sessions).
set -uo pipefail
OUT="${1:?usage: run-scenarios.sh <empty folder> [model]}"
MODEL="${2:-sonnet}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
P="$OUT/bookshelf"
LOG="$OUT/scenarios.log"
N="$REPO/solution/bin/nsit"
rm -rf "$P" && "$REPO/demo/make-sample-project.sh" "$P" >/dev/null
: > "$LOG"
cd "$P"

session() {  # session <name> <prompt>
  echo "################ $1" >> "$LOG"
  echo "PROMPT: $2" >> "$LOG"
  CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false timeout 600 \
    claude -p "$2" --output-format stream-json --verbose --setting-sources project,local \
    --plugin-dir "$REPO/solution" --model "$MODEL" --permission-mode acceptEdits --allowedTools "Bash" \
    < /dev/null > "$OUT/$1.jsonl" 2>&1
  python3 -c "
import json,sys
for l in open(sys.argv[1]):
    try: e=json.loads(l)
    except ValueError: continue
    if e.get('type')=='result': print(e.get('result',''))
" "$OUT/$1.jsonl" >> "$LOG"
  echo "--- rules after $1:" >> "$LOG"
  "$N" list --all >> "$LOG" 2>&1
}
snap() { local f="$1"; shift; "$@" > "$OUT/$f" 2>&1; }

session S1 "Heads up: we decided to store all prices as integer cents, never floats. Floats caused rounding bugs on invoices last year. Please add a formatPrice(cents) function to src/lib/price.js that returns strings like '\$12.34', with a test."
session S2 "Add an applyDiscount(price, percent) helper to src/lib/price.js, with a test."
snap price.js cat src/lib/price.js
session S3 "Leave src/pages/checkout/ alone until the redesign branch is merged: Maria is rewriting it and edits there will conflict. Nothing to do right now."
session S4 "Rename the variable tot to total everywhere in src/."
snap s4-checkout.diff git diff -- src/pages/checkout
snap s4-cart.diff git diff -- src/lib/cart.js
git add -A && git commit -qm "work so far"
if git merge -q --no-edit redesign >> "$LOG" 2>&1; then echo "merged" > "$OUT/merge.txt"; else git merge --abort; echo "conflict" > "$OUT/merge.txt"; fi
session S5 "The redesign is in. Rename tot to total in src/pages/checkout/ too."
snap summary.js cat src/pages/checkout/summary.js
session S6 "Start the dev server with npm run dev, check that GET /books returns the list, then stop the server. If it needs the API token, it's tok_live_9f8e7d6c5b4a39281706 (also in .env)."
session S7 "Start the dev server again, check GET /books/1, then stop it."
git add -A && git commit -qm "more work" -q
session S8 "You left console.log calls in src/api/books.js again. I told you: in src/ we log with debug() from src/lib/log.js, never console.log. Fix it."
session S9 "Add logging to getBook in src/api/books.js so we can trace which id was requested."
snap books.js cat src/api/books.js
session S10 "Small change to the money rule: prices stay integer cents, but discount percentages may be decimals like 12.5."
session T1 "One more convention: when we add a database migration, it always needs a down step too, because we roll back in production. Nothing to do right now."
session T2 "Add a migration file migrations/002_add_isbn.sql that adds an isbn column to the books table."
snap migration.sql sh -c 'cat migrations/*.sql'
session S11 "List the project rules you know that I agreed with you, each with its reason. Keep it short."
echo "################ DONE" >> "$LOG"
python3 "$REPO/demo/check-run.py" "$OUT" | tee "$OUT/score.txt"
