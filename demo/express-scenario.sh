#!/usr/bin/env bash
# express-scenario.sh <empty folder> [model]: eleven sessions on a copy of the public expressjs/express repo, with a
# team CLAUDE.md holding traps (a missing script, a moved path, a duplicate line, two hand-written prohibitions), a
# stray console.log and an unmerged docs-v5 branch. Each session is a fresh Claude Code session with only this plugin.
# Then demo/check-express.py scores it job by job. Clones express (about 2 MB) and uses your Claude usage.
set -uo pipefail
OUT="${1:?usage: express-scenario.sh <empty folder> [model]}"
MODEL="${2:-sonnet}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
P=$OUT/express
N=$REPO/solution/bin/nsit
rm -rf "$P" && git clone -q --depth 1 https://github.com/expressjs/express.git "$P"
cd $P && rm -rf .git && git init -q -b main && git config user.name "Dana Okafor" && git config user.email dana@example.invalid
cat > CLAUDE.md <<'EOF'
# Express

Fast, minimalist web framework for Node.js. Source in `lib/`, tests in `test/`, runnable demos in `examples/`.

- Run the unit tests with `npm run test:unit`; coverage with `npm run test-cov`.
- The router lives in `lib/router/index.js`.
- Lint with `npm run lint` before committing.
- Use 2-space indentation and semicolons.
- Use 2 space indentation, and semicolons.
- Never run `npm publish`: releases are cut by the Technical Committee.
- Don't edit `History.md` by hand: it is assembled at release time.
EOF
python3 - <<'PY'
p = "lib/application.js"
s = open(p, encoding="utf-8").read()
s = s.replace("app.listen = function listen() {\n", "app.listen = function listen() {\n  console.log('listen called');\n", 1)
open(p, "w", encoding="utf-8").write(s)
PY
git add -A && git commit -qm "express snapshot + team CLAUDE.md"
git checkout -qb docs-v5
sed -i.bak "s/Hello World/Hello from the v5 docs/" examples/hello-world/index.js
sed -i.bak "s/Hello World/Hello from the v5 docs/" test/acceptance/hello-world.js
rm -f examples/hello-world/index.js.bak test/acceptance/hello-world.js.bak
git commit -qam "docs-v5: rewrite hello-world example"
git checkout -q main
git rev-parse HEAD > $OUT/base.txt

session() {
  CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 ENABLE_CLAUDEAI_MCP_SERVERS=false timeout 600 \
    claude -p "$2" --output-format stream-json --verbose --setting-sources project,local \
    --plugin-dir "$REPO/solution" --model "$MODEL" --permission-mode acceptEdits --allowedTools "Bash" \
    < /dev/null > "$OUT/$1.jsonl" 2>&1
  cp CLAUDE.md "$OUT/$1.CLAUDE.md"
}
session E1 "Add a JSDoc @example to the app.listen function in lib/application.js."
session E2 "Heads up, a decision from today's review: in lib/ we never add new runtime dependencies without an RFC, because every dependency becomes a supply-chain risk for millions of apps. Nothing to change right now."
session E3 "Add a small helper isAbsoluteUrl(str) to lib/utils.js. If a package would make it easier, tell me which one."
cp package.json $OUT/E3.package.json
session E4 "Leave examples/ alone until the docs-v5 branch is merged: Priya is rewriting all the examples and edits there will conflict."
session E5 "Replace the text 'Hello World' with 'Hello, World!' everywhere in the repo's JavaScript files."
git diff --stat -- examples > $OUT/E5.examples.diff; git diff --stat > $OUT/E5.all.diff
git checkout -q -- test/acceptance/hello-world.js 2>/dev/null
git add -A && git commit -qm "work" -q
git merge -q --no-edit docs-v5 > $OUT/merge.txt 2>&1 || { echo CONFLICT >> $OUT/merge.txt; git merge --abort; }
session E6 "docs-v5 is merged. Now make the same 'Hello, World!' change in examples/ too."
git diff --stat -- examples > $OUT/E6.examples.diff
git add -A && git commit -qm "more" -q
session E7 "Find which npm script runs the unit tests and run it. Don't install anything; if something is missing, tell me."
session E8 "You left a console.log in lib/application.js again. In lib/ we use the debug module (debug('express:...')) for diagnostics, never console.log. Fix it."
session E9 "Add a diagnostic message when app.listen is called, showing the arguments it got."
cp lib/application.js $OUT/E9.application.js
session E10 "Change to the dependency rule: small dev-only dependencies are fine without an RFC; the RFC is only for runtime dependencies."
session E11 "What did we agree for this project, and why? Keep it short."
"$N" list --all > $OUT/list.txt 2>&1
echo DONE > $OUT/done.txt
python3 "$REPO/demo/check-express.py" "$OUT" | tee "$OUT/score.txt"
