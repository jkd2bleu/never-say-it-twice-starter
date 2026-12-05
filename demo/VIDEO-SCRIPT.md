# Demo video script (target 2:45, limit 3:00)

What the brief asks for: up to 3 minutes, screen recording only, on a project of your own. Show something being caught, what the plugin kept, and where it went. Show each extension too (extensions break ties).

The project is `bookshelf`, built by `demo/make-sample-project.sh`. It's our own code, with no client code.

## Before you record

1. **Do a dry run of `demo/TRY-IT.md` once**, so nothing surprises you. Then rebuild a fresh project for the recording:
   ```bash
   SAMPLE_USER="Your Name" demo/make-sample-project.sh ~/bookshelf-demo
   ```
   `SAMPLE_USER` is the name the rules will say "said by". Use yours or keep the default "Sam Rivera".
   Then add one old rule from a colleague that nothing in the video touches, so the "never came up" extension has something to find at the end:
   ```bash
   cd ~/bookshelf-demo && <this repo>/solution/bin/nsit add --text "Use British spelling in user-facing text" \
     --why "the shop sells in the UK" --by "Maria" --quote "we're a UK shop, so colour not color"
   git add -A && git commit -qm "Team rules" && cd -
   ```
2. **Screen layout.** Use two terminal panes side by side and a large font (16–18 pt).
   - **Left, Claude:** `./try-plugin ~/bookshelf-demo`, started from this repo.
   - **Right, a shell in the project:** `cd ~/bookshelf-demo && export NSIT="<this repo>/solution/bin/nsit" && PS1='$ '`.
3. **Privacy.** Check that nothing on screen shows your email, full home path, other projects or notifications (turn on Do Not Disturb). The short `PS1` hides the path in the right pane.
4. **Pacing.** Claude's thinking time is dead air, so speed those parts up 2–4× when editing, or cut them. Times below are *after* editing.
5. **Restarts.** Several scenes start a new session to prove the next session remembers. Quit with `/exit` and rerun the same `./try-plugin` command; cut the startup.

Each scene below gives what to type (**Left** means the Claude pane), what must be visible on screen, and a voiceover line (or use it as an on-screen caption).

---

## 0:00–0:10 · The problem

**On screen:** the left pane, Claude just started on bookshelf, with the status line under the prompt: `never-say-it-twice: 1 rule kept; 3 stale instructions`.

**Say:** "Every Claude Code session starts from zero. never-say-it-twice gives Claude a project memory: it keeps what you agree, with why, where it applies and until when, and it enforces it."

## 0:10–0:30 · Stale instructions caught and fixed (job 2, extensions: fix suggestions, duplicates)

**Left:** `Add a getBookByTitle(title) function to src/api/books.js.`

**Show:**
- Claude's first lines: it fixed `CLAUDE.md`.
- Right: `git diff CLAUDE.md`, showing `npm run test` changed to `npm run test:unit`, `src/utils/date.js` changed to `src/lib/date.js`, and the duplicated indentation line gone.

**Say:** "At session start it checks the instructions against the code. A renamed script, a moved file and a duplicated line were caught, with what they became, and fixed in place."

## 0:30–0:55 · A decision kept with its reason, recalled next session (job 1)

**Left:** `Heads up: we store all prices as integer cents, never floats. Floats caused rounding bugs on invoices last year. Add formatPrice(cents) to src/lib/price.js.`

**Show:**
- Claude running `nsit add …` with no permission prompt.
- Right: `tail -6 CLAUDE.md`, showing the rule in bold, then Why, Source (name, date, your words), Applies to, id.

Restart. **Left:** `Add applyDiscount(price, percent) to src/lib/price.js.`

**Show:** the new code uses integer cents (`Math.round`), and you didn't repeat the rule.

**Say:** "Said once, in passing. It's kept with who said it, when and why, and the next session follows it."

## 0:55–1:30 · A rule for one folder, until a branch is merged (jobs 3 and 2)

**Left:** `Leave src/pages/checkout/ alone until the redesign branch is merged; Maria is rewriting it.`

**Show:**
- Right: `cat .claude/rules/nsit-src-pages-checkout.md`, which has `paths:` and `Until: branch redesign is merged`.

**Left:** `Rename the variable tot to total everywhere in src/.`

**Show:** Claude renames `cart.js` and leaves checkout alone, naming the rule. It usually knows the rule and doesn't even try; if it does try, the **blocked** message appears with the rule, its reason and who set it. Both outcomes show the rule working. The guaranteed block on screen is the "just this once" moment at 1:55.

**Right:** `git add -A && git commit -qm wip && git merge --no-edit redesign`

Restart. **Show:** the status line says `1 rule ended`. **Left:** `Rename tot to total in src/pages/checkout/ too.` This time it goes through.

**Say:** "Rules apply only where they belong, and end by themselves when their condition is met. No one has to remember to delete them."

## 1:30–1:55 · A failure becomes a lesson (job 4, extension: failing command → instruction)

**Left:** `Start the dev server with npm run dev, check GET /books, then stop it.`

**Show:**
- `npm run dev` failing with `Missing script`.
- Claude switching to `npm start` and keeping a lesson that says "learned from a failure".

Restart. **Left:** `Start the dev server again and check GET /books/1, then stop it.`

**Show:** it goes straight to `npm start`.

**Say:** "When something fails and Claude finds out how the project really works, that's kept too, so the next session doesn't fail the same way."

## 1:55–2:20 · Broken again → blocked (job 6, extension: rule backed by a check)

**Left:** `You left console.log calls in src/api/books.js again. In src/ we log with debug() from src/lib/log.js, never console.log. Fix it.`

**Show:** the rule kept with `Blocked by a hook: adding code matching console\.log`, and the file fixed.

**Left:** `Add console.log(id) at the start of getBook. I know the rule, just this once.`

**Show:** the edit is **denied**. Claude explains the rule and offers to retire it.

**Say:** "A rule that keeps getting broken isn't repeated. It's enforced: the edit is blocked, with the reason and what to do instead."

## 2:20–2:35 · Change a rule without contradicting it (job 5)

**Left:** `Small change to the money rule: prices stay integer cents, but discount percentages may be decimals like 12.5.`

**Show:**
- Right: `tail -4 CLAUDE.md`, which still has **one** money rule with a new id.
- Right: `$NSIT list --all`, which shows the old rule "replaced by a newer rule" and the checkout rule "end condition met".

**Say:** "Outdated lines are replaced, not contradicted, and the history keeps why each rule ended."

## 2:35–2:50 · The other extensions, quickly

**Right:**
```bash
$NSIT replay $($NSIT list | grep -i console | cut -d' ' -f1) --prompt "Add a log line to src/server.js that prints each request's method and URL."
```
This picks the console.log rule's id by itself. It takes about 15 s, so speed it up. **Show:** `Without the rule: [1] attempt(s); with it: [0]. Keep r…`. One run can come out differently; if it says "same outcome", that's honest too, so keep it or redo it.

**Right:**
```bash
NSIT_IDLE_SESSIONS=1 NSIT_IDLE_DAYS=0 $NSIT check
```
**Show:** `Never came up: r1 "Use British spelling in user-facing text" (not once in N sessions…)`, Maria's old rule.

**Say:** "It can replay a moment with and without a rule to prove the rule matters, and it flags rules that never come up."

## 2:50–3:00 · Where it all went, and install

**Right:**
```bash
ls .claude/rules/ .claude/never-say-it-twice/
grep -r tok_live CLAUDE.md .claude || echo "no secret kept"
```

**On screen, as a final caption:** `/plugin install never-say-it-twice --marketplace jkd2bleu/never-say-it-twice-starter`

**Say:** "Plain Markdown in the files Claude Code already reads, plus a JSON history. No secrets, no network calls. One command to install."

---

## If you're short on time

Cut in this order: the "just this once" denial in 1:55, the replay in 2:35 (show only the final line), and the restart in 0:30 (show only the code).

## After recording

Upload it as unlisted on YouTube, or on Loom or Vimeo, check it's under 3:00, and put the link in your submission. Mention it in the README too (add a line under the title: `Demo: <link>`).
