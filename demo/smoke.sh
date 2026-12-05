#!/bin/sh
# smoke.sh <plugin folder>: a hook session end to end, through bin/launch the way Claude Code calls it
# (sh "<plugin>/bin/launch" hooks/run.py <event>). Works on macOS, Linux and Windows (Git Bash). Exits 1 on failure.
set -e
PLUGIN=$(cd "${1:?usage: smoke.sh <plugin folder>}" && pwd)
P=$(mktemp -d)
cd "$P"
# On Windows (Git Bash) hand Python a C:/ path, as Claude Code does.
P=$(pwd -W 2>/dev/null || pwd)
git init -q && git config user.name "Smoke Tester" && git config user.email smoke@example.invalid
printf -- '- Never run `npm install`; use `pnpm install`.\n- Run `npm run test` first.\n' > CLAUDE.md
printf '{"name":"x","scripts":{"test:unit":"true"}}' > package.json
git add -A && git commit -qm init
export CLAUDE_PROJECT_DIR="$P"
fail() { echo "FAIL: $1"; exit 1; }
hook() { printf '%s' "$2" | sh "$PLUGIN/bin/launch" hooks/run.py "$1"; }

out=$(hook session-start '{"session_id":"s1"}')
echo "$out" | grep -q '"hookEventName": "SessionStart"' || fail "session-start gave no context"
echo "$out" | grep -q 'npm run test' || fail "session-start did not flag the stale script"
echo "ok  session start (stale line flagged)"

out=$(hook user-prompt '{"session_id":"s1","prompt":"From now on we keep prices in integer cents, café ☕"}')
echo "$out" | grep -q "record it now" || fail "prompt cue not noticed"
echo "ok  prompt with a decision (non-ASCII text)"

sh "$PLUGIN/bin/nsit" add --text "Keep prices in integer cents — never floats" --why "floats round badly (café ☕)" \
  --quote "integer cents" >/dev/null || fail "nsit add"
grep -q "café ☕" CLAUDE.md || fail "UTF-8 text not written to CLAUDE.md"
grep -q "Source: said by Smoke Tester" CLAUDE.md || fail "no source in CLAUDE.md"
echo "ok  nsit add writes the rule with why and source (UTF-8)"

out=$(hook pre-tool '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"npm install"}}')
echo "$out" | grep -q '"permissionDecision": "deny"' || fail "written rule not enforced"
echo "ok  written rule blocks npm install"

out=$(hook pre-tool "{\"session_id\":\"s1\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"sh '$PLUGIN/bin/nsit' list\"}}")
echo "$out" | grep -q '"permissionDecision": "allow"' || fail "own command not auto-approved"
echo "ok  plugin's own command auto-approved"

hook stop '{"session_id":"s1","stop_hook_active":false}' >/dev/null
echo "ok  stop"
echo "smoke test passed"
