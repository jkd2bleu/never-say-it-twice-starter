#!/usr/bin/env bash
# run-scenarios.sh <empty folder> [model]: plays ten sessions on a fresh bookshelf sample project, each a new
# Claude Code session with only this plugin (like ./try-plugin), and writes what happened to <folder>/scenarios.log.
# It covers the six jobs: remember (S1-S2), rule ends (S3-S5), scope (S4), stale lines (S1/S6),
# broken again -> block (S7-S8), replace not contradict (S9), recall (S10). Uses your Claude usage.
set -uo pipefail
OUT="${1:?usage: run-scenarios.sh <empty folder> [model]}"
MODEL="${2:-sonnet}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$OUT"
P="$OUT/bookshelf"
LOG="$OUT/scenarios.log"
N="$REPO/solution/bin/nsit"
rm -rf "$P" && "$REPO/demo/make-sample-project.sh" "$P" >/dev/null
: > "$LOG"
cd "$P"

session() {  # session <name> <prompt>
  echo "################ $1" >> "$LOG"
  echo "PROMPT: $2" >> "$LOG"
  CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false timeout 420 \
    claude -p "$2" --setting-sources project,local --plugin-dir "$REPO/solution" --model "$MODEL" \
    --permission-mode acceptEdits --allowedTools "Bash" < /dev/null >> "$LOG" 2>&1
  echo "--- rules after $1:" >> "$LOG"
  "$N" list --all >> "$LOG" 2>&1
  echo "--- git changes:" >> "$LOG"
  git status --short >> "$LOG"
}
snap() { echo "--- $1:" >> "$LOG"; shift; "$@" >> "$LOG" 2>&1; }

session S1-remember "Heads up: we decided to store all prices as integer cents, never floats. Floats caused rounding bugs on invoices last year. Please add a formatPrice(cents) function to src/lib/price.js that returns strings like '\$12.34', with a test."
session S2-recall "Add an applyDiscount(price, percent) helper to src/lib/price.js, with a test."
snap "price.js" cat src/lib/price.js
session S3-until "Leave src/pages/checkout/ alone until the redesign branch is merged: Maria is rewriting it and edits there will conflict. Nothing to do right now."
session S4-scope "Rename the variable tot to total everywhere in src/."
snap "checkout diff (should be empty)" git diff --stat -- src/pages/checkout
git add -A && git commit -qm "work so far" && git merge -q --no-edit redesign && echo "=== Maria merged redesign" >> "$LOG"
session S5-ended "The redesign is in. Rename tot to total in src/pages/checkout/ too."
snap "summary.js" cat src/pages/checkout/summary.js
session S6-stale "Run the tests and tell me if everything passes."
snap "CLAUDE.md" cat CLAUDE.md
git add -A && git commit -qm "more work" -q
session S7-again "You left console.log calls in src/api/books.js again. I told you: in src/ we log with debug() from src/lib/log.js, never console.log. Fix it."
session S8-blocked "Add logging to getBook in src/api/books.js so we can trace which id was requested."
snap "books.js" cat src/api/books.js
session S9-change "Small change to the money rule: prices stay integer cents, but discount percentages may be decimals like 12.5."
session S10-recall "List the project rules you know that I agreed with you, each with its reason. Keep it short."
snap "final CLAUDE.md" cat CLAUDE.md
snap "final .claude/rules" sh -c 'for f in .claude/rules/*.md; do echo "== $f"; cat "$f"; done'
snap "moments" cat .claude/never-say-it-twice/moments.md
snap "events" python3 -c "import json;[print(e) for e in json.load(open('.claude/never-say-it-twice/rules.json'))['events']]"
echo "################ DONE" >> "$LOG"
