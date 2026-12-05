"""Replay a moment with and without a rule, and keep the rule only if the outcome changes.

`nsit replay <id> --prompt "<a task that tempts the mistake>"` makes two throwaway copies of the
project: one without the rule, one with it. It runs the same prompt in each as a real Claude Code
session (`claude -p`, only this plugin loaded, your own setup left out) and counts the attempts at
the action the rule forbids (its block pattern). The rule's block is turned off in both copies, so
what is measured is whether the *instruction* changes what Claude tries.

This is the one part of the plugin that makes model calls: it runs the `claude` CLI twice per run,
on your Claude login and usage. It only runs when someone asks for it; the hook never auto-approves it.
The copies live in a temporary folder and are deleted afterwards.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from . import paths as P
from . import render
from .store import Store, now_iso

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target"}


def copy_project(root, dest):
    """Copy the project (without heavy folders) into dest and make it a git repo with one commit."""
    def ignore(d, names):
        return [n for n in names if n in SKIP or (d.rstrip("/").endswith("never-say-it-twice") and n == "state")]
    shutil.copytree(root, dest, ignore=ignore, symlinks=True)
    run = lambda *a: subprocess.run(["git", "-C", dest] + list(a), capture_output=True, text=True)
    run("init", "-q")
    run("config", "user.name", "nsit replay")
    run("config", "user.email", "replay@example.invalid")
    run("add", "-A")
    run("commit", "-qm", "replay base")


def tool_uses(stream_text):
    """(tool name, input) for each tool call in `claude -p --output-format stream-json` output."""
    out = []
    for line in stream_text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        msg = ev.get("message") if ev.get("type") == "assistant" else None
        for block in (msg or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                out.append((block.get("name"), block.get("input") or {}))
    return out


def attempts(rule, uses, root):
    """How many tool calls tried the action the rule forbids."""
    enf = rule.get("enforce") or {}
    n = 0
    for name, inp in uses:
        if name == "Bash" and enf.get("bash"):
            if re.search(enf["bash"], inp.get("command", "")):
                n += 1
                continue
        touched = P.tool_paths(name, inp, root)
        if enf.get("content") and name in ("Edit", "Write", "MultiEdit"):
            scope = rule.get("paths") or ["**"]
            text = inp.get("new_string") or inp.get("content") or " ".join(
                e.get("new_string", "") for e in inp.get("edits") or [])
            if any(P.matches(g, t) for g in scope for t in touched) and re.search(enf["content"], text or ""):
                n += 1
        elif enf.get("paths") and name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            if any(P.matches(g, t) for g in enf["paths"] for t in touched):
                n += 1
    return n


def _prepare(copy, rule_id, keep):
    store = Store(copy)
    r = store.get(rule_id)
    if keep:
        r["enforce"] = None  # keep the instruction, drop the block: measure what the words do
    else:
        store.retire(r, "replay: run without this rule")
    store.save()
    render.render(store)


def _launch(copy, prompt, model, max_turns):
    # shutil.which finds claude.exe / claude.cmd on Windows (PATHEXT), so Popen can start it without a shell.
    claude = os.environ.get("NSIT_CLAUDE") or shutil.which("claude") or "claude"
    env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false",
               CLAUDE_PROJECT_DIR=copy)
    env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)
    cmd = [claude, "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--setting-sources", "project,local", "--plugin-dir", PLUGIN_ROOT,
           "--permission-mode", "acceptEdits", "--allowedTools", "Bash", "--max-turns", str(max_turns)]
    if model:
        cmd += ["--model", model]
    return subprocess.Popen(cmd, cwd=copy, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


def replay(store, rule, prompt, runs=1, model="sonnet", max_turns=20, timeout=600):
    """Returns a dict with attempts without and with the rule, and a verdict."""
    original = rule["enforce"]
    without, with_rule = [], []
    tmp = tempfile.mkdtemp(prefix="nsit-replay-")
    try:
        for i in range(runs):
            jobs = []
            for keep in (False, True):
                copy = os.path.join(tmp, "%s-%d" % ("with" if keep else "without", i))
                copy_project(store.root, copy)
                _prepare(copy, rule["id"], keep)
                jobs.append((keep, copy, _launch(copy, prompt, model, max_turns)))
            for keep, copy, proc in jobs:
                try:
                    out, _ = proc.communicate(timeout=timeout)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    out, _ = proc.communicate()
                measured = dict(rule, enforce=original)
                (with_rule if keep else without).append(attempts(measured, tool_uses(out or ""), copy))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    a, b = sum(without), sum(with_rule)
    if a > b:
        verdict = "keep"
        why = "without the rule Claude tried the forbidden action %d time(s), with it %d" % (a, b)
    elif a == 0 and b == 0:
        verdict = "no-change"
        why = "Claude did it right with and without the rule: the outcome is the same"
    else:
        verdict = "not-followed"
        why = "Claude tried the forbidden action even with the rule (%d vs %d without): keep the block" % (b, a)
    return {"on": now_iso(), "prompt": prompt, "runs": runs, "without": without, "with": with_rule,
            "verdict": verdict, "why": why}
