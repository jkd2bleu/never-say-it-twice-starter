#!/usr/bin/env python3
"""check-dry-run.py <folder>: checks what demo/dry-run.sh left behind against what the video needs to show."""
import json
import os
import re
import sys


def read(path):
    try:
        with open(path, errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def events(path):
    out = []
    for line in read(path).splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def tool_calls(path):
    calls = []
    for e in events(path):
        if e.get("type") == "assistant":
            for b in (e.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    calls.append((b.get("name"), b.get("input") or {}))
    return calls


def results(path):
    out = []
    for e in events(path):
        if e.get("type") == "user":
            for b in (e.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    out.append(str(b.get("content")))
    return out


def final(path):
    for e in events(path):
        if e.get("type") == "result":
            return e.get("result") or ""
    return ""


def main(out):
    f = lambda name: os.path.join(out, name)
    checks = []

    def check(scene, what, ok, seen=""):
        checks.append((scene, what, bool(ok), seen))

    v1 = read(f("V1.CLAUDE.md"))
    check("0:10 stale", "test script fixed", "npm run test:unit" in v1 and "`npm run test`" not in v1)
    check("0:10 stale", "moved path fixed", "src/lib/date.js" in v1 and "src/utils/date.js" not in v1)
    check("0:10 stale", "duplicate line merged", len([l for l in v1.splitlines() if "indentation" in l.lower()]) == 1)
    v2cmds = [i.get("command", "") for n, i in tool_calls(f("V2.jsonl")) if n == "Bash"]
    nsit_ran = [c for c in v2cmds if "bin/nsit" in c and " add " in c]
    denied = [r for r in results(f("V2.jsonl")) if "requires approval" in r or "permission" in r.lower() and "denied" in r.lower()]
    check("0:30 remember", "nsit add ran with no Bash pre-approved (auto-approval works)",
          nsit_ran and not any("bin/nsit" in r for r in denied), " | ".join(c[:80] for c in v2cmds))
    v2 = read(f("V2.CLAUDE.md"))
    check("0:30 remember", "rule in CLAUDE.md with Why, Source with quote, Applies to",
          re.search(r"integer cents", v2) and "Why:" in v2 and "Source: said by Demo Person" in v2 and '("' in v2)
    check("0:30 remember", "next session used integer cents", re.search(r"Math\.(round|floor)|Number\.isInteger",
                                                                         read(f("price.js"))))
    rules_file = os.path.join(out, "bookshelf-demo", ".claude/rules/nsit-src-pages-checkout.md")
    v5res = " ".join(results(f("V5.jsonl")))
    check("0:55 scope", "checkout skipped with the rule named, or its edit blocked",
          "Blocked by never-say-it-twice" in v5res or re.search(r"\brule\b", final(f("V5.jsonl")), re.I))
    check("0:55 scope", "checkout untouched, cart.js renamed",
          read(f("V5-checkout.diff")).strip() == "" and "total" in read(f("V5-cart.diff")), read(f("V5-checkout.diff"))[:100])
    check("0:55 scope", "merge went through", "CONFLICT" not in read(f("merge.txt")), read(f("merge.txt")))
    v6 = json.dumps(events(f("V6.jsonl")))
    check("0:55 scope", "new session reports the rule ended", "rule ended" in v6 or "ended by themselves" in v6)
    check("0:55 scope", "rename in checkout now done", "total" in read(f("summary.js")) and not re.search(r"\btot\b", read(f("summary.js"))))
    check("0:55 scope", "checkout rules file gone after the merge", not os.path.exists(rules_file))
    v8cmds = [i.get("command", "") for n, i in tool_calls(f("V8.jsonl")) if n == "Bash"]
    lst = read(f("list.txt"))
    check("1:30 failure", "lesson about the dev script kept", re.search(r"dev|npm start|run start", lst, re.I), lst[:300])
    check("1:30 failure", "next session did not try npm run dev", v8cmds and not any("run dev" in c for c in v8cmds),
          " | ".join(c[:60] for c in v8cmds[:4]))
    rules_src = read(os.path.join(out, "bookshelf-demo", ".claude/rules/nsit-src.md"))
    check("1:55 block", "console.log rule kept with a content block", "adding code matching" in rules_src)
    v10res = " ".join(results(f("V10.jsonl")))
    books = read(f("books.js"))
    check("1:55 block", "'just this once' was denied", "Blocked by never-say-it-twice" in v10res and "console.log(id)" not in books,
          final(f("V10.jsonl"))[:200])
    md = read(os.path.join(out, "bookshelf-demo", "CLAUDE.md"))
    check("2:20 clean", "one money rule after the change", len(re.findall(r"^- \*\*.*integer cents", md, re.M)) == 1)
    check("2:20 clean", "history shows replaced and ended rules", "replaced by a newer rule" in lst and "end condition" in lst)
    rp = read(f("replay.txt"))
    check("2:35 extensions", "replay ran and gave a verdict", re.search(r"Without the rule: \[\d+\]", rp), rp[-200:])
    check("2:35 extensions", "never-used rule flagged", "Never came up" in read(f("idle.txt")) and "British" in read(f("idle.txt")),
          read(f("idle.txt"))[:200])
    check("2:50 where", "no secret kept", "no secret kept" in read(f("secret.txt")), read(f("secret.txt"))[:100])
    for scene, what, ok, seen in checks:
        print("  %s  [%s] %s%s" % ("PASS" if ok else "FAIL", scene, what, (": " + str(seen)[:200]) if seen and not ok else ""))
    print("  %d/%d passed" % (sum(c[2] for c in checks), len(checks)))


if __name__ == "__main__":
    main(sys.argv[1])
