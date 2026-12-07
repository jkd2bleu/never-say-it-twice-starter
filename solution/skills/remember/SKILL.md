---
name: remember
description: Keep a project rule, decision, convention or lesson so later sessions know it, with why, who said it, where it applies and when it ends. Use when the person states a decision or preference, says to leave something alone "until" something happens, corrects you, or when a command failed and you found out how the project really works. Also use to change or end a rule that is out of date.
---

# Keep a project rule

Rules are kept with the plugin's `nsit` command. Never edit the plugin's section of `CLAUDE.md` or the `.claude/rules/nsit-*.md` files by hand: `nsit` regenerates them.

The command is `${CLAUDE_PLUGIN_ROOT}/bin/nsit` (the session start note shows the full path). It runs without asking for approval.

## Decide first

- **Keep it** when it should still hold tomorrow: a decision, a convention, a preference, a restriction for a while, a correction of something you did, or how the project really works after something failed.
- **Don't keep** a one-off request about the current task ("make this button blue"), or anything you only guessed.
- **Change, don't add**: if it updates or contradicts a rule already kept (see the `id` at the end of each rule in `CLAUDE.md` or `.claude/rules/`), use `nsit replace <id>`. Saying the same rule again is fine: `nsit add` notices and keeps one line.

## Fields

| Flag | What to put |
|---|---|
| `--text` | One short instruction, in the imperative, in the language the person writes in: "Use pnpm, not npm." / « Utiliser pnpm, pas npm. » One instruction per rule: don't add side facts you noticed, and never anything about credentials. |
| `--why` | In the person's language too. Why the rule exists: what goes wrong without it ("print output ends up in users' stdout"), not the story of how it came up ("it was left in twice"). Use their reason; if you infer it, say "(inferred)". A rule without a why gets broken. |
| `--quote` | The person's own words, short. Never an error message or your own wording. |
| `--by` | Only when the message itself names another person as the one who decided: "Priya decided we freeze the API" → `--by "Priya"`; also when it was decided with them ("on a décidé avec Paul" → `--by "Paul"`). Never a name the message doesn't give, never someone it only mentions ("Maria is rewriting it": the person decided, not Maria), never a meeting or a team. The rule then says "said by Priya (reported by <the person>)". |
| `--paths` | Globs, only when the person names the folder or files ("in `src/api/`…", "leave checkout alone"): `"src/api/**"`. "All prices…", "we always…" is the whole project: leave it out. A scope the message doesn't mention is not kept (add `--scoped` if it really is only about those files); `--everywhere` on `replace` clears a scope. |
| `--when` | When the person ties the rule to a kind of task ("when we add a migration…", "before you commit…"): `"adding a database migration"`. These rules stay out of `CLAUDE.md`; a hook shows them when a prompt or command is about that task. |
| `--until` | When it ends: `merged:<branch>`, `release:<version>`, `tag:<tag>`, `date:YYYY-MM-DD`, `gone:<path>`, `exists:<path>`, or plain text if none fits. |
| `--topic` | A short key (`package-manager`, `date-library`): a later rule with the same topic and scope replaces this one. |
| `--kind` | `user` (they said it, default; also when they correct you), `failure` (learned from a command or tool that failed, not from a person), `claude` (you proposed it and they agreed). |
| `--failed` | With `--kind failure`: the command that failed. Leave it out to use the session's latest failure (the plugin remembers it); the rule's source then names it. |
| `--block-bash` | The rule forbids a command: a regex of it. A hook denies matching commands. |
| `--block-path` | The rule forbids touching some files ("leave X alone"): their globs. A hook denies edits to them. |
| `--block-content` | The rule forbids some code in its files (`--paths`): a regex of what may not be added, e.g. `"console\.log\("`. |
| `--instead` | With a block: what to do instead, shown when the action is denied. |

Add a block when the rule names a concrete command, files or code and the person was clear ("never", "don't", "leave alone"). Keep the regex narrow so it only catches the real break. When the rule ends (`--until`) the block ends with it.

When the person says a rule was broken **again**, don't just apologise: run `nsit block <id> --bash "<regex>"` (or `--path "<glob>"`, or `--content "<regex of code>"`) with `--instead`, so a hook blocks it from then on.

Never put a secret in a rule (keys, tokens, passwords, `.env` values). The plugin masks the ones it recognises, but don't rely on it.

## Examples

```bash
nsit add --text "Use pnpm, not npm" --why "the lockfile is pnpm-lock.yaml; npm creates a second lockfile" \
  --quote "we use pnpm here, not npm" --topic package-manager --block-bash "^\s*npm (i|install|ci|add)\b" --instead "pnpm install"

nsit add --text "Don't change files in src/pages/checkout/" --why "the checkout redesign rewrites them; edits would conflict" \
  --quote "leave checkout alone until the redesign is merged" --paths "src/pages/checkout/**" --until "merged:redesign" \
  --block-path "src/pages/checkout/**" --instead "ask before changing checkout; the redesign branch owns it"

nsit add --kind failure --text "Run the tests with 'pnpm test:unit'; 'pnpm test' needs a running database" \
  --why "'pnpm test' failed with ECONNREFUSED on port 5432" --when "running tests" --block-bash "^pnpm test\s*$" --instead "pnpm test:unit"

nsit block r1 --bash "^\s*npm (i|install)\b" --instead "pnpm install" --reason "npm was used again on 2026-12-06"

nsit replace r4 --text "Use date-fns for dates, not dayjs" --why "we moved to date-fns in the 2.0 release"
nsit retire r2 --reason "the freeze ended"
```

`nsit` checks the reason. If it prints **Reason check**, fix it right away with the `nsit replace <id> --why "..."` it shows:
- a habit is not a reason: "project convention", "consistency", "best practice" → say what goes wrong without the rule;
- the story is not a reason: "it was left in twice" → say why it matters;
- a changed rule needs the reason for the change, not only the old one (the old reason is kept with it).

After keeping a rule, tell the person in one short line what you kept (or changed) and where.
