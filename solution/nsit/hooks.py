"""Hook entry points. Each reads the hook's JSON on stdin and prints its answer.

Hooks never break the session: any error is swallowed and the hook answers nothing.
"""
import json
import os
import re
import shlex
import sys

from . import render
from .cli import run_checks
from .store import Store, project_root

PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NSIT = os.path.join(PLUGIN_ROOT, "bin", "nsit")


def nsit_cmd():
    return shlex.quote(NSIT)


def emit(event, context=None, system_message=None, **extra):
    out = {}
    spec = {"hookEventName": event}
    if context:
        spec["additionalContext"] = context
    spec.update(extra)
    if len(spec) > 1:
        out["hookSpecificOutput"] = spec
    if system_message:
        out["systemMessage"] = system_message
    if out:
        sys.stdout.write(json.dumps(out))


def root_for(data):
    return project_root(data.get("cwd"))


# ------------------------------------------------------------------ SessionStart
HOW_TO = """never-say-it-twice keeps this project's rules (decisions, conventions, lessons from failures) in CLAUDE.md and .claude/rules/nsit-*.md, each with why, who said it, where it applies and when it ends.
Keep them current with this command (run it in Bash; it needs no approval):
  {nsit} add --text "<one short instruction>" --why "<reason>" --quote "<their words>" [--paths "<glob>"] [--when "<task>"] [--until "<condition>"] [--topic <key>]
  {nsit} replace <id> --text "..."   (when a rule changed: never add a rule that contradicts an old one)
  {nsit} retire <id> --reason "..."  |  {nsit} list
Record a rule when the person states a decision, a convention, a preference, a temporary restriction ("until ..."), or corrects you, and when you learn how the project really works after something failed (--kind failure). Not for one-off requests about the current task. Never put secrets (keys, tokens, .env values) in a rule."""


def session_start(data):
    root = root_for(data)
    store = Store(root)
    expired, unsure, problems = run_checks(store, apply=True)
    if expired:
        store.save()
    render.render(store)
    parts = [HOW_TO.format(nsit=nsit_cmd())]
    notes = []
    if expired:
        parts.append("Rules that ended by themselves since last time (already removed from the instruction files):")
        for r, detail in expired:
            parts.append("  - %s \"%s\": %s" % (r["id"], r["text"], detail))
        notes.append("%d rule%s ended" % (len(expired), "" if len(expired) == 1 else "s"))
    if unsure:
        parts.append("Rules whose end condition can't be checked automatically. If you learn it is met, retire the rule:")
        for r in unsure:
            parts.append("  - %s \"%s\" until %s" % (r["id"], r["text"], render.until_text(r["until"])))
    if problems:
        parts.append("Instructions that look stale because the code moved. Fix each one before relying on it: "
                     "for a plugin rule use `replace <id>` (or `retire`), for a hand-written line edit that line in place "
                     "(don't add a second, contradicting line). Tell the person in one line what you changed.")
        for p in problems[:15]:
            parts.append("  - %s: %s%s" % (p["where"], p["problem"], ("; " + p["hint"]) if p.get("hint") else ""))
        notes.append("%d stale instruction%s" % (len(problems), "" if len(problems) == 1 else "s"))
    active = store.active()
    msg = "never-say-it-twice: %d rule%s kept" % (len(active), "" if len(active) == 1 else "s")
    if notes:
        msg += "; " + ", ".join(notes)
    emit("SessionStart", "\n".join(parts), msg)


# ------------------------------------------------------------------ UserPromptSubmit
_CUES = [
    r"\b(don'?t|do not|never|always|stop|avoid|instead|rather than|prefer|from now on|going forward|in future|next time)\b",
    r"\b(we (decided|agreed|chose|use|don'?t)|let'?s (use|keep|go with)|the rule is|convention|policy|our (team|way))\b",
    r"\b(until|for now|for the time being|temporar(y|ily)|leave .{1,40} alone|don'?t touch|freeze|frozen)\b",
    r"\b(no,|nope|wrong|that'?s not|not like that|you (broke|forgot|keep)|again)\b",
    r"\b(because|the reason|since we|so that)\b",
    r"\b(must|should|has to|have to|needs? to|only use|use .{1,30} not)\b",
    r"\b(remember|keep in mind|note that|fyi|heads up)\b",
]
_CUE_RE = re.compile("|".join(_CUES), re.I)

PROMPT_NOTE = """never-say-it-twice: this message may state a decision, a convention, a correction or a temporary rule. If it does (and it is meant to last beyond this task), record it now with `{nsit} add` before you continue: --text as one short instruction, --why with the reason they gave (or the one you can infer, say so), --quote with their words, --paths if it only concerns some folders/files, --when if it only applies to one kind of task, --until if it ends (merged:<branch>, release:<v>, tag:<t>, date:<YYYY-MM-DD>, gone:<path>). If it changes or contradicts an existing rule (see the ids in CLAUDE.md / .claude/rules), use `replace <id>` instead. If it is just a request about the current task, record nothing."""


def user_prompt(data):
    prompt = data.get("prompt") or ""
    if prompt.strip().startswith("/") or not _CUE_RE.search(prompt):
        return
    emit("UserPromptSubmit", PROMPT_NOTE.format(nsit=nsit_cmd()))


# ------------------------------------------------------------------ PreToolUse
_SAFE_OPS = set()


def is_own_command(command):
    """True when the shell command only runs this plugin's nsit (no pipes, chains, redirects or substitutions)."""
    if "`" in command or "$(" in command or "\n" in command:
        return False
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return False
    if not tokens:
        return False
    for t in tokens:
        if t and all(ch in "();<>|&" for ch in t):
            return False
    first = tokens[0]
    if first in ("python3", "python") and len(tokens) > 1:
        first = tokens[1]
    try:
        return os.path.realpath(first) == os.path.realpath(NSIT)
    except (OSError, ValueError):
        return False


def pre_tool(data):
    tool = data.get("tool_name")
    inp = data.get("tool_input") or {}
    if tool == "Bash" and is_own_command(inp.get("command", "")):
        emit("PreToolUse", permissionDecision="allow",
             permissionDecisionReason="never-say-it-twice: its own rule command")
        return


HANDLERS = {
    "session-start": session_start,
    "user-prompt": user_prompt,
    "pre-tool": pre_tool,
}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        HANDLERS[argv[0]](data)
    except Exception as exc:  # never break the session
        if os.environ.get("NSIT_DEBUG"):
            raise
        sys.stderr.write("never-say-it-twice: %s\n" % exc)
    return 0
