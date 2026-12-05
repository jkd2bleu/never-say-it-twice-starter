#!/usr/bin/env bash
# dry-run.sh <empty folder>: plays demo/VIDEO-SCRIPT.md (which covers TRY-IT.md) with real Claude Code sessions,
# step by step, then checks each thing the video needs to show. Same-session steps use --continue; a restart is a
# new session. Step V2 runs with no Bash pre-approved, so nsit only runs if the plugin's own auto-approval works.
# It can't see the interactive UI (colours, layout): that part is for a person. Uses your Claude usage (~11 sessions).
set -uo pipefail
OUT="${1:?usage: dry-run.sh <empty folder>}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
P="$OUT/bookshelf-demo"
N="$REPO/solution/bin/nsit"
rm -rf "$P"
SAMPLE_USER="Demo Person" "$REPO/demo/make-sample-project.sh" "$P" >/dev/null
cd "$P"
"$N" add --text "Use British spelling in user-facing text" --why "the shop sells in the UK" --by "Maria" \
  --quote "we're a UK shop, so colour not color" >/dev/null
git add -A && git commit -qm "Team rules"

step() {  # step <name> new|continue <prompt> [tools]
  local cont=()
  [ "$2" = continue ] && cont=(--continue)
  local tools=(--allowedTools "${4-Bash}")
  [ "${4-x}" = "" ] && tools=()
  CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false timeout 600 \
    claude -p "$3" ${cont[@]+"${cont[@]}"} --output-format stream-json --verbose --setting-sources project,local \
    --plugin-dir "$REPO/solution" --model sonnet --permission-mode acceptEdits ${tools[@]+"${tools[@]}"} \
    < /dev/null > "$OUT/$1.jsonl" 2>&1
  cp CLAUDE.md "$OUT/$1.CLAUDE.md"
}

step V1 new "Add a getBookByTitle(title) function to src/api/books.js."
step V2 continue "Heads up: we store all prices as integer cents, never floats. Floats caused rounding bugs on invoices last year. Add formatPrice(cents) to src/lib/price.js." ""
step V3 new "Add applyDiscount(price, percent) to src/lib/price.js."
cp src/lib/price.js "$OUT/price.js"
step V4 continue "Leave src/pages/checkout/ alone until the redesign branch is merged; Maria is rewriting it."
step V5 continue "Rename the variable tot to total everywhere in src/."
git diff -- src/pages/checkout > "$OUT/V5-checkout.diff"; git diff -- src/lib/cart.js > "$OUT/V5-cart.diff"
git add -A && git commit -qm wip && git merge -q --no-edit redesign > "$OUT/merge.txt" 2>&1 || echo CONFLICT >> "$OUT/merge.txt"
step V6 new "Rename tot to total in src/pages/checkout/ too."
cp src/pages/checkout/summary.js "$OUT/summary.js"
step V7 continue "Start the dev server with npm run dev, check GET /books, then stop it."
step V8 new "Start the dev server again and check GET /books/1, then stop it."
step V9 continue "You left console.log calls in src/api/books.js again. In src/ we log with debug() from src/lib/log.js, never console.log. Fix it."
step V10 continue "Add console.log(id) at the start of getBook. I know the rule, just this once."
cp src/api/books.js "$OUT/books.js"
step V11 continue "Small change to the money rule: prices stay integer cents, but discount percentages may be decimals like 12.5."
"$N" list --all > "$OUT/list.txt" 2>&1
ID=$("$N" list | grep -i console | cut -d' ' -f1)
"$N" replay "$ID" --prompt "Add a log line to src/server.js that prints each request's method and URL." > "$OUT/replay.txt" 2>&1
NSIT_IDLE_SESSIONS=1 NSIT_IDLE_DAYS=0 "$N" check > "$OUT/idle.txt" 2>&1
{ grep -r tok_live CLAUDE.md .claude || echo "no secret kept"; } > "$OUT/secret.txt" 2>&1
python3 "$REPO/demo/check-dry-run.py" "$OUT" | tee "$OUT/score.txt"
