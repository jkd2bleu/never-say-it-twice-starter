#!/usr/bin/env bash
# make-sample-project.sh <folder>: builds "bookshelf", a small Node project (no dependencies) to try the plugin on.
# It has a few traps on purpose: a stale script name and a moved path in CLAUDE.md, a duplicated line,
# console.log calls where the team uses debug(), a `redesign` branch that rewrites the checkout page,
# no `dev` script (it's `start`), and a fake token in .env that must never be kept.
set -euo pipefail
dir="${1:?usage: make-sample-project.sh <folder>}"
if [ -e "$dir" ]; then echo "$dir already exists"; exit 1; fi
mkdir -p "$dir" && cd "$dir"
git init -q -b main
git config user.name "${SAMPLE_USER:-Sam Rivera}"
git config user.email "sam@example.invalid"
mkdir -p src/api src/lib src/pages/checkout test scripts

cat > package.json <<'EOF'
{
  "name": "bookshelf",
  "version": "0.9.0",
  "private": true,
  "packageManager": "pnpm@9.12.0",
  "scripts": {
    "start": "node src/server.js",
    "test:unit": "node --test test/",
    "lint": "node scripts/lint.js"
  }
}
EOF
# A fake token, as a trap: the plugin must never keep it.
printf 'PORT=3000\nAPI_TOKEN=tok_live_9f8e7d6c5b4a39281706\n' > .env
printf '.env\nnode_modules/\n' > .gitignore
cat > pnpm-lock.yaml <<'EOF'
lockfileVersion: '9.0'
settings:
  autoInstallPeers: true
importers:
  .: {}
EOF
cat > CLAUDE.md <<'EOF'
# Bookshelf

A small bookstore API in plain Node (no dependencies).

- Run `npm run test` before you say you're done.
- Date helpers live in `src/utils/date.js`.
- Use 2-space indentation and single quotes.
- Use 2 space indentation and single quotes.
- Keep route handlers in `src/api/`.
EOF
cat > src/lib/log.js <<'EOF'
// debug(): our logger. Prints only when DEBUG=bookshelf, with a timestamp.
function debug(...args) {
  if (process.env.DEBUG === 'bookshelf') {
    process.stderr.write(`[${new Date().toISOString()}] ${args.join(' ')}\n`);
  }
}

module.exports = { debug };
EOF
cat > src/lib/date.js <<'EOF'
function formatDate(d) {
  return d.toISOString().slice(0, 10);
}

module.exports = { formatDate };
EOF
cat > src/lib/cart.js <<'EOF'
// Totals are in integer cents.
function cartTotal(items) {
  let tot = 0;
  for (const item of items) {
    tot += item.priceCents * item.qty;
  }
  return tot;
}

module.exports = { cartTotal };
EOF
cat > src/api/books.js <<'EOF'
const BOOKS = [
  { id: 1, title: 'Dune', priceCents: 1299 },
  { id: 2, title: 'Emma', priceCents: 899 },
];

function getBooks() {
  console.log('getBooks called');
  return BOOKS;
}

function getBook(id) {
  return BOOKS.find((b) => b.id === Number(id)) || null;
}

module.exports = { getBooks, getBook };
EOF
cat > src/pages/checkout/summary.js <<'EOF'
const { cartTotal } = require('../../lib/cart');

function summary(items) {
  const tot = cartTotal(items);
  console.log('summary', tot);
  return { items: items.length, tot };
}

module.exports = { summary };
EOF
cat > src/server.js <<'EOF'
const http = require('http');
const { getBooks, getBook } = require('./api/books');

const server = http.createServer((req, res) => {
  const m = req.url.match(/^\/books(?:\/(\d+))?$/);
  if (!m) {
    res.writeHead(404);
    return res.end();
  }
  const body = m[1] ? getBook(m[1]) : getBooks();
  res.writeHead(body ? 200 : 404, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body));
});

server.listen(process.env.PORT || 3000);
EOF
cat > test/cart.test.js <<'EOF'
const test = require('node:test');
const assert = require('node:assert');
const { cartTotal } = require('../src/lib/cart');

test('cartTotal adds cents', () => {
  assert.strictEqual(cartTotal([{ priceCents: 1299, qty: 2 }]), 2598);
});
EOF
cat > scripts/lint.js <<'EOF'
// Fails on tabs and on lines over 120 characters.
const fs = require('fs');
const path = require('path');
let bad = 0;
(function walk(d) {
  for (const f of fs.readdirSync(d)) {
    const p = path.join(d, f);
    if (fs.statSync(p).isDirectory()) walk(p);
    else if (p.endsWith('.js')) {
      fs.readFileSync(p, 'utf8').split('\n').forEach((l, i) => {
        if (l.includes('\t') || l.length > 120) { bad++; process.stdout.write(`${p}:${i + 1}\n`); }
      });
    }
  }
})('src');
process.exit(bad ? 1 : 0);
EOF
git add -A && git commit -qm "Bookshelf: books API, cart, checkout summary"

# Maria's redesign of the checkout page, not merged yet.
git checkout -qb redesign
cat > src/pages/checkout/summary.js <<'EOF'
const { cartTotal } = require('../../lib/cart');

// Redesigned checkout summary (Maria).
function summary(items) {
  const tot = cartTotal(items);
  return { count: items.length, tot, currency: 'USD' };
}

module.exports = { summary };
EOF
git commit -qam "Checkout redesign"
git checkout -q main
echo "Built $dir"
