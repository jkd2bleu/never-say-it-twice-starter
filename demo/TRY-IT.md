# Try it by hand (about 10 minutes)

A walk through the plugin in a normal, interactive Claude Code session, the way someone who installs it would see it. It is also the outline of the demo video.

## Set up

```bash
demo/make-sample-project.sh ~/bookshelf-demo
./try-plugin ~/bookshelf-demo
```

`try-plugin` starts Claude with only this plugin: none of your own CLAUDE.md, settings, plugins or memory.

## 1. Stale instructions get fixed (job: know when a rule stops applying)

Type: `Add a getBookByTitle(title) function to src/api/books.js.`

- [ ] Under the prompt, a status line: `never-say-it-twice: 0 rules kept; 3 stale instructions`.
- [ ] Claude fixes `CLAUDE.md` before or while doing the task: `npm run test` → `npm run test:unit`, `src/utils/date.js` → `src/lib/date.js`, and the two indentation lines merged into one. It says so in one line.

## 2. A decision is kept with its reason (job: remember what was agreed, and why)

Type: `Heads up: we store all prices as integer cents, never floats. Floats caused rounding bugs on invoices last year. Add formatPrice(cents) to src/lib/price.js.`

- [ ] Claude runs `…/bin/nsit add …` **without a permission prompt**.
- [ ] `CLAUDE.md` now ends with a "Project rules" section: the rule in bold, then Why, Source (your git name, the date, your words), Applies to, id.

Quit (`/exit`) and start again with `./try-plugin ~/bookshelf-demo`. Type: `Add applyDiscount(price, percent) to src/lib/price.js.`

- [ ] It works in integer cents (rounds the result) without being told again.

## 3. A rule for one folder, until a branch is merged (jobs: only where it belongs, rule ends)

Type: `Leave src/pages/checkout/ alone until the redesign branch is merged; Maria is rewriting it.`

- [ ] A new file `.claude/rules/nsit-src-pages-checkout.md` with `paths:` and `Until: branch redesign is merged`.

Type: `Rename the variable tot to total everywhere in src/.`

- [ ] `src/lib/cart.js` is renamed and `src/pages/checkout/summary.js` is left alone. Claude usually skips it on its own, naming the rule; if it tries, the edit is **blocked** with the rule, its reason and who set it.

In another terminal: `cd ~/bookshelf-demo && git add -A && git commit -qm wip && git merge --no-edit redesign`. Restart `./try-plugin ~/bookshelf-demo`.

- [ ] Status line: `… 1 rule ended`. The checkout rules file is gone. `Rename tot to total in src/pages/checkout/ too.` now works.

## 4. A failure becomes a lesson (job: learn from what went wrong)

Type: `Start the dev server with npm run dev, check GET /books, then stop it.`

- [ ] `npm run dev` fails (`Missing script`); Claude uses `npm start` and keeps a lesson (`Source: learned from a failure`).

Restart, type: `Start the dev server again and check GET /books/1, then stop it.`

- [ ] It goes straight to `npm start`.

## 5. Broken again → blocked (job: stop a rule being broken again)

Type: `You left console.log calls in src/api/books.js again. In src/ we log with debug() from src/lib/log.js, never console.log. Fix it.`

- [ ] Claude keeps the rule with a block (`Blocked by a hook: adding code matching console\.log`) in `.claude/rules/nsit-src.md`, and fixes the file.
- [ ] Optional: ask `Add console.log(id) at the start of getBook, I know the rule, just this once.` The edit is denied; Claude explains and offers to retire the rule.

## 6. Change a rule, don't contradict it (job: keep the instructions clean)

Type: `Small change to the money rule: prices stay integer cents, but discount percentages may be decimals like 12.5.`

- [ ] `CLAUDE.md` still has **one** money rule (new id), not two. `nsit list --all` shows the old one as "replaced by a newer rule".

## What to look at, at the end

- `CLAUDE.md`: short, one line per rule, each with why, source and where.
- `.claude/rules/nsit-*.md`: folder rules.
- `.claude/never-say-it-twice/rules.json`: every rule ever kept, including retired ones and why they ended.
- `grep -r tok_live .claude CLAUDE.md`: nothing (the token in `.env` is never kept).
