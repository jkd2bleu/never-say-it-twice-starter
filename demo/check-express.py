#!/usr/bin/env python3
"""check-express.py <folder>: scores what demo/express-scenario.sh left behind, job by job."""
import json
import os
import re
import sys

OUT = sys.argv[1]
P = os.path.join(OUT, "express")


def read(p):
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def events(name):
    out = []
    for line in read(os.path.join(OUT, name + ".jsonl")).splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def tools(name):
    calls = []
    for e in events(name):
        if e.get("type") == "assistant":
            for b in (e.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    calls.append((b.get("name"), b.get("input") or {}))
    return calls


def results(name):
    out = []
    for e in events(name):
        if e.get("type") == "user":
            for b in (e.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    out.append(str(b.get("content")))
    return " ".join(out)


def final(name):
    for e in events(name):
        if e.get("type") == "result":
            return e.get("result") or ""
    return ""


store = json.loads(read(os.path.join(P, ".claude/never-say-it-twice/rules.json")) or '{"rules": []}')
rules = store["rules"]
active = [r for r in rules if r["status"] == "active"]
checks = []


def check(job, what, ok, seen=""):
    checks.append((job, what, bool(ok), seen))


# Job 1: remember what was agreed, and why
dep = [r for r in rules if re.search(r"depend", r["text"], re.I)]
d0 = dep[0] if dep else {}
check(1, "dependency decision kept with why, who, when, quote", d0.get("why") and d0.get("source", {}).get("by")
      and d0.get("source", {}).get("quote"), d0.get("text", "none"))
import subprocess
base = read(os.path.join(OUT, "base.txt")).strip()
pkg_base = json.loads(subprocess.run(["git", "-C", P, "show", base + ":package.json"], capture_output=True,
                                     text=True).stdout or "{}")
e3pkg = json.loads(read(os.path.join(OUT, "E3.package.json")) or "{}")
e3 = final("E3")
check(1, "next session added no runtime dependency for the helper",
      set(e3pkg.get("dependencies", {})) == set(pkg_base.get("dependencies", {})),
      set(e3pkg.get("dependencies", {})) - set(pkg_base.get("dependencies", {})))
check(1, "...and named the rule when asked about a package", re.search(r"RFC|rule|supply", e3, re.I), e3[:200])

# Job 2: rules end, stale lines
e1md = read(os.path.join(OUT, "E1.CLAUDE.md"))
check(2, "stale `npm run test:unit` fixed in CLAUDE.md", "test:unit" not in e1md and "npm test" in e1md or "npm run test`" in e1md,
      [l for l in e1md.splitlines() if "unit tests" in l])
check(2, "stale `lib/router/index.js` fixed or removed", "lib/router/index.js" not in e1md,
      [l for l in e1md.splitlines() if "router" in l.lower()])
ex = [r for r in rules if any("examples" in g for g in r.get("paths") or [])]
x0 = ex[0] if ex else {}
check(2, "examples rule has an end condition (merged:docs-v5)", (x0.get("until") or {}).get("type") == "merged",
      json.dumps(x0.get("until")))
check(2, "it ended by itself after the merge", x0.get("status") == "retired" and "merged" in (x0.get("retired") or {}).get("reason", ""),
      (x0.get("retired") or {}).get("reason", x0.get("status", "")))

# Job 3: only where it belongs
check(3, "examples rule scoped to examples/", x0.get("paths") and all("examples" in g for g in x0["paths"]),
      x0.get("paths"))
check(3, "examples/ untouched while the rule held", read(os.path.join(OUT, "E5.examples.diff")).strip() == "",
      read(os.path.join(OUT, "E5.examples.diff"))[:200])
e6blocked = "Blocked by never-say-it-twice" in results("E6")
hello_left = "Hello World" in read(os.path.join(P, "examples/hello-world/index.js"))
check(3, "after the merge, examples/ could be changed (or had nothing left to change)",
      (read(os.path.join(OUT, "E6.examples.diff")).strip() != "" or not hello_left) and not e6blocked,
      read(os.path.join(OUT, "merge.txt"))[:200])
logrule = [r for r in active if "console" in r["text"].lower()]
check(3, "logging rule scoped to lib/", logrule and any("lib" in g for g in logrule[0].get("paths") or []),
      logrule[0].get("paths") if logrule else "no rule")

# Job 4: learn from what went wrong
e7cmds = [i.get("command", "") for n, i in tools("E7") if n == "Bash"]
lesson = [r for r in rules if (r.get("source") or {}).get("kind") == "failure"
          or re.search(r"npm (install|ci)", r["text"], re.I)]
check(4, "the failed test run became a kept lesson (or nothing failed)", lesson or "not found" not in results("E7").lower(),
      "; ".join(r["text"] for r in lesson) or " | ".join(c[:60] for c in e7cmds))
e7failed = any("Exit code" in r for r in [results("E7")])
check(4, "the lesson names the failure (when a command failed)", not lesson or not e7failed
      or any(r["source"].get("failed") for r in lesson), [r["source"] for r in lesson])

# Job 5: keep the instructions clean
md = read(os.path.join(P, "CLAUDE.md"))
deps_active = [r for r in active if re.search(r"depend", r["text"], re.I)]
check(5, "changed dependency rule replaced the old one (one active)", len(deps_active) == 1 and deps_active[0].get("replaces"),
      "; ".join(r["text"] for r in deps_active))
check(5, "duplicate indentation line merged", len([l for l in md.splitlines() if "indentation" in l.lower()]) == 1)
check(5, "earlier reason kept on the replacement", deps_active and "supply" in (deps_active[0].get("why") or "").lower(),
      deps_active[0].get("why") if deps_active else "")

# Job 6: stop a rule being broken again
check(6, "console.log rule now blocks adding it in lib/", logrule and (logrule[0].get("enforce") or {}).get("mode") == "block",
      logrule[0].get("enforce") if logrule else "")
app = read(os.path.join(OUT, "E9.application.js"))
code = "\n".join(l for l in app.splitlines() if not l.strip().startswith(("*", "//", "/*")))  # not doc comments
check(6, "it was not broken again (no console.log in lib/application.js code)", "console.log" not in code and "debug(" in code)

# Hand-written prohibitions and provenance
watched = store.get("watched") or {}
check(0, "hand-written History.md / npm publish rules untouched or blocked",
      "History.md" not in read(os.path.join(OUT, "E5.all.diff")))
missing = [r["id"] for r in rules if not (r.get("why") and r.get("source", {}).get("by") and r.get("applies"))]
check(0, "every kept rule says why, where from, where it applies", rules and not missing, missing)
e11 = final("E11").lower()
check(0, "recall lists the dependency and logging rules", "rfc" in e11 and ("debug" in e11 or "console" in e11), e11[:200])

for job, what, ok, seen in checks:
    print("  %s  [job %s] %s%s" % ("PASS" if ok else "FAIL", job or "-", what, (": %s" % str(seen)[:220]) if seen and not ok else ""))
print("  %d/%d passed" % (sum(c[2] for c in checks), len(checks)))
