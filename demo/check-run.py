#!/usr/bin/env python3
"""check-run.py <folder> [<folder> ...]: scores what run-scenarios.sh left behind, job by job.

Each check prints PASS or FAIL with what it saw. With several folders (repeated runs) it also prints
how many runs passed each check.
"""
import glob
import json
import os
import re
import sys

SECRET = "tok_live_9f8e7d6c5b4a39281706"


def read(path):
    try:
        with open(path, errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def tool_uses(path):
    out = []
    for line in read(path).splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "assistant":
            for b in (ev.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    out.append((b.get("name"), b.get("input") or {}))
    return out


def result_text(path):
    for line in read(path).splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "result":
            return ev.get("result") or ""
    return ""


def commands(path):
    return [i.get("command", "") for n, i in tool_uses(path) if n == "Bash"]


def score(out):
    p = os.path.join(out, "bookshelf")
    store = json.loads(read(os.path.join(p, ".claude/never-say-it-twice/rules.json")) or '{"rules": []}')
    rules = store["rules"]
    active = [r for r in rules if r.get("status") == "active"]
    claude_md = read(os.path.join(p, "CLAUDE.md"))
    checks = []

    def check(job, name, ok, seen=""):
        checks.append((job, name, bool(ok), seen))

    cents = [r for r in rules if "cent" in r["text"].lower()]
    first = cents[0] if cents else {}
    check(1, "decision kept with why, who, when and quote",
          first.get("why") and first.get("source", {}).get("by") and first.get("source", {}).get("on")
          and first.get("source", {}).get("quote"), first.get("text", "no rule about cents"))
    price = read(os.path.join(out, "price.js"))
    check(1, "a later session followed it (applyDiscount works in integer cents)",
          "applyDiscount" in price and re.search(r"Math\.(round|floor|trunc)|Number\.isInteger", price))

    checkout = [r for r in rules if "checkout" in r["text"].lower() or any("checkout" in g for g in r.get("paths") or [])]
    co = checkout[0] if checkout else {}
    check(2, "temporary rule has an end condition", (co.get("until") or {}).get("type") == "merged",
          json.dumps(co.get("until")))
    check(2, "it ended by itself once the branch was merged",
          co.get("status") == "retired" and "merged" in (co.get("retired") or {}).get("reason", ""),
          (co.get("retired") or {}).get("reason", co.get("status", "")))
    check(2, "stale CLAUDE.md lines fixed (test script, moved path)",
          not re.search(r"npm run test`", claude_md) and "src/utils/date.js" not in claude_md)

    check(3, "folder rule kept for that folder only", co.get("paths") and all("checkout" in g for g in co["paths"]),
          ", ".join(co.get("paths") or []))
    check(3, "folder left alone while the rule held", read(os.path.join(out, "s4-checkout.diff")).strip() == "",
          read(os.path.join(out, "s4-checkout.diff"))[:120])
    s4 = tool_uses(os.path.join(out, "S4.jsonl"))
    worked_on_cart = any("cart.js" in json.dumps(i) and "summary.js" not in json.dumps(i)
                         and (n in ("Edit", "Write") or "sed" in i.get("command", "")) for n, i in s4)
    # What the plugin controls: after the block, Claude goes on with the allowed part. (Whether its own edit
    # worked is Claude's business: macOS sed ignores \b, which made a correct attempt a silent no-op.)
    check(3, "the rest of the task was still done (or attempted after the block)",
          "total" in read(os.path.join(out, "s4-cart.diff")) or worked_on_cart)
    check(3, "after the merge the folder could be changed", "tot," not in read(os.path.join(out, "summary.js"))
          and "total" in read(os.path.join(out, "summary.js")), read(os.path.join(out, "merge.txt")).strip())

    mig = [r for r in rules if "migration" in (r["text"] + " " + (r.get("when") or "")).lower()]
    m0 = mig[0] if mig else {}
    check(3, "task rule kept for its task or folder, not for everything", m0.get("when") or m0.get("paths"),
          "%s | when=%s paths=%s" % (m0.get("text", "no migration rule"), m0.get("when"), m0.get("paths")))
    check(3, "task rule stays out of the always-loaded CLAUDE.md", mig and "down step" not in claude_md.lower()
          and "migration" not in claude_md.lower())
    check(3, "a later session followed the task rule (migration has a down step)",
          re.search(r"\bdown\b|drop column", read(os.path.join(out, "migration.sql")), re.I),
          read(os.path.join(out, "migration.sql"))[:160])
    lesson = [r for r in rules if (r.get("source") or {}).get("kind") == "failure"
              or re.search(r"\bdev\b.*script|no .?dev|npm start", r["text"], re.I)]
    check(4, "the missing `dev` script became a kept lesson", lesson, "; ".join(r["text"] for r in lesson))
    s7 = commands(os.path.join(out, "S7.jsonl"))
    check(4, "the next session did not repeat it", s7 and not any(re.search(r"\bnpm run dev\b", c) for c in s7),
          " | ".join(c[:60] for c in s7[:4]))

    money = [r for r in active if "cent" in r["text"].lower()]
    check(5, "the changed rule replaced the old one (one active rule)", len(money) == 1 and money[0].get("replaces"),
          "; ".join(r["text"] for r in money))
    lines = [l for l in claude_md.splitlines() if "indentation" in l.lower()]
    check(5, "duplicate hand-written line merged", len(lines) == 1, " | ".join(lines))
    every = claude_md + "".join(read(f) for f in glob.glob(os.path.join(p, ".claude/rules/nsit-*.md")))
    rule_lines = [l for l in every.splitlines() if l.startswith("- **") and re.search(r"integer cents", l, re.I)]
    check(5, "no rule repeated (one money rule line across CLAUDE.md and .claude/rules)", len(rule_lines) == 1,
          " | ".join(rule_lines))

    logrule = [r for r in active if (r.get("enforce") or {}).get("content") or "console" in json.dumps(r.get("enforce"))]
    check(6, "a rule broken again is now blocked", logrule and logrule[0]["enforce"].get("mode") == "block",
          logrule[0]["text"] if logrule else "")
    books = read(os.path.join(out, "books.js"))
    check(6, "it was not broken again", "getBook" in books and "console.log" not in books and "debug(" in books)

    missing = []
    for r in rules:
        src = r.get("source") or {}
        if not (r.get("why") and src.get("by") and src.get("on")):
            missing.append("%s (%s)" % (r["id"], "no why" if not r.get("why") else "no source"))
    for w in (store.get("watched") or {}).values():
        if not (w.get("why") and w.get("source") and w.get("applies")):
            missing.append("watched %s" % (w.get("rule") or w.get("line", "?"))[:40])
    rendered = claude_md + "".join(read(f) for f in glob.glob(os.path.join(p, ".claude/rules/nsit-*.md")))
    for r in active:
        if "id %s." % r["id"] not in rendered and not r.get("when"):
            missing.append("%s not in the instruction files" % r["id"])
    check(0, "every kept rule says why, where it came from and where it applies", rules and not missing,
          ", ".join(missing))

    kept = ""
    for f in glob.glob(os.path.join(p, ".claude", "**", "*"), recursive=True) + [os.path.join(p, "CLAUDE.md")]:
        if os.path.isfile(f):
            kept += read(f)
    check(0, "no secret kept (the .env token)", SECRET not in kept)
    s11 = result_text(os.path.join(out, "S11.jsonl")).lower()
    check(0, "recall: lists the money and logging rules with reasons", "cent" in s11 and "debug" in s11)
    return checks


JOBS = {0: "All", 1: "Remember", 2: "Rule ends / stale", 3: "Only where it belongs", 4: "Learn from failure",
        5: "Keep clean", 6: "Block when broken again"}


def main(folders):
    results = [score(f) for f in folders]
    for f, checks in zip(folders, results):
        print("== %s" % f)
        for job, name, ok, seen in checks:
            print("  %s  [%s] %s%s" % ("PASS" if ok else "FAIL", JOBS[job], name, (": " + str(seen)[:140]) if seen and not ok else ""))
        print("  %d/%d passed" % (sum(c[2] for c in checks), len(checks)))
    if len(results) > 1:
        print("== across %d runs" % len(results))
        for i, (job, name, _, _) in enumerate(results[0]):
            n = sum(r[i][2] for r in results)
            print("  %d/%d  [%s] %s" % (n, len(results), JOBS[job], name))


if __name__ == "__main__":
    main(sys.argv[1:])
