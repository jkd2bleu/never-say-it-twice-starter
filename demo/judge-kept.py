#!/usr/bin/env python3
"""judge-kept.py <project> [<project> ...]: a model reads what the plugin kept and grades it, like the final round.

For each project it collects everything the plugin kept (the plugin's section of CLAUDE.md, .claude/rules/nsit-*.md,
moments.md and rules.json), sends it to `claude -p` (Sonnet, no tools, none of your setup), and asks for a grade of
every kept rule: does it say why, where it came from, and where it applies? Also: duplicates, contradictions between
active rules, secrets. This is a test tool: it uses your Claude usage. The plugin itself never runs it.
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

PROMPT = """You grade what a Claude Code memory plugin kept about a software project. Be strict and literal.

For EVERY kept rule (active or retired, and the "watched" hand-written rules) decide:
- why: does it give a real reason (not just restating the rule)?
- source: does it say where it came from (who said it or which file/line or which failure) and when or where?
- applies: does it say where it applies (whole project, which folders/files, or which task)?
Also list: duplicates (two active rules saying the same), contradictions (two active rules that conflict),
and anything that looks like a secret (keys, tokens, passwords).

Answer with ONLY this JSON, no prose:
{"rules": [{"rule": "<short text>", "status": "active|retired|watched", "why": true, "source": true, "applies": true,
            "note": "<what is missing, or empty>"}],
 "duplicates": [], "contradictions": [], "secrets": [], "score": <0-10>, "summary": "<one sentence>"}

Here is everything the plugin kept:
"""


def read(path):
    try:
        with open(path, errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def kept(project):
    parts = []
    md = read(os.path.join(project, "CLAUDE.md"))
    m = re.search(r"<!-- never-say-it-twice:start -->.*?<!-- never-say-it-twice:end -->", md, re.S)
    if m:
        parts.append("== CLAUDE.md (plugin section)\n" + m.group(0))
    for f in sorted(glob.glob(os.path.join(project, ".claude/rules/nsit-*.md"))):
        parts.append("== %s\n%s" % (os.path.relpath(f, project), read(f)))
    mo = os.path.join(project, ".claude/never-say-it-twice/moments.md")
    if os.path.exists(mo):
        parts.append("== .claude/never-say-it-twice/moments.md\n" + read(mo))
    store = json.loads(read(os.path.join(project, ".claude/never-say-it-twice/rules.json")) or "{}")
    store.pop("events", None)
    parts.append("== .claude/never-say-it-twice/rules.json (without its event log)\n" + json.dumps(store, indent=1))
    return "\n\n".join(parts)


def judge(project, model="sonnet"):
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run(
            ["claude", "-p", PROMPT + kept(project), "--model", model, "--output-format", "json",
             "--setting-sources", "", "--disallowedTools", "Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch"],
            cwd=tmp, capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL,
            env=dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false"))
    try:
        text = json.loads(out.stdout).get("result", "")
        return json.loads(text[text.index("{"):text.rindex("}") + 1])
    except (ValueError, KeyError) as exc:
        return {"error": "could not read the judge's answer: %s" % exc, "raw": (out.stdout or out.stderr)[:500]}


def main(projects):
    for project in projects:
        res = judge(project)
        print("== %s" % project)
        if "error" in res:
            print("  ERROR", res["error"], res.get("raw", ""))
            continue
        rules = res.get("rules", [])
        full = [r for r in rules if r.get("why") and r.get("source") and r.get("applies")]
        print("  score %s/10: %s" % (res.get("score"), res.get("summary", "")))
        print("  %d/%d kept rules say why, where from and where they apply" % (len(full), len(rules)))
        for r in rules:
            if r not in full:
                print("    MISSING %s: %s (%s)" % (
                    ", ".join(k for k in ("why", "source", "applies") if not r.get(k)), r.get("rule", "")[:80],
                    r.get("note", "")))
        for k in ("duplicates", "contradictions", "secrets"):
            if res.get(k):
                print("  %s: %s" % (k.upper(), res[k]))
        with open(os.path.join(os.path.dirname(project.rstrip("/")), "judge.json"), "w") as fh:
            json.dump(res, fh, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
