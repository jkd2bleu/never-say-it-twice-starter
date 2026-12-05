#!/bin/sh
# linux-check.sh: runs inside a Linux container (see the README). Unit tests, then a hook session end to end
# through bin/launch, the way Claude Code calls it: sh "<plugin>/bin/launch" hooks/run.py <event>.
set -e
cd /plugin
echo "== $(python3 --version), $(readlink -f /bin/sh 2>/dev/null || echo /bin/sh), $(uname -sm)"
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests 2>&1 | tail -3
P=$(mktemp -d)
cd "$P" && git init -q && git config user.name "Linux Tester" && git config user.email t@example.invalid
printf -- '- Never run `npm install`; use `pnpm install`.\n- Run `npm run test` first.\n' > CLAUDE.md
printf '{"name":"x","scripts":{"test:unit":"true"}}' > package.json
export CLAUDE_PROJECT_DIR="$P"
hook() { printf '%s' "$2" | sh /plugin/bin/launch hooks/run.py "$1"; echo; }
echo "-- session-start:"; hook session-start '{"session_id":"l1"}' | cut -c1-160
echo "-- prompt:"; hook user-prompt '{"session_id":"l1","prompt":"From now on we keep prices in integer cents"}' | cut -c1-120
sh /plugin/bin/nsit add --text "Keep prices in integer cents" --why "floats round badly" --quote "integer cents" | head -1
echo "-- blocked:"; hook pre-tool '{"session_id":"l1","tool_name":"Bash","tool_input":{"command":"npm install"}}' | cut -c1-160
echo "-- stop:"; hook stop '{"session_id":"l1","stop_hook_active":false}'
grep -c "integer cents" CLAUDE.md
