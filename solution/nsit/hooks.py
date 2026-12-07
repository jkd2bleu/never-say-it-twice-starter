"""Hook entry points. Each reads the hook's JSON on stdin and prints its answer.

  session-start   end expired rules, flag stale instructions, explain the nsit command
  user-prompt     nudge Claude to keep decisions; show rules for the moment the prompt is about
  pre-tool        let nsit run; block or warn on rule breaks; show rules for the files/command touched
  post-failure    remember a failed command (masked, short) for this session
  post-tool       when a command works after a related one failed, ask Claude to keep the lesson
  stop            before finishing, a last nudge if a lesson from a failure was not kept

Hooks never break the session: any error is swallowed and the hook answers nothing.
"""
import difflib
import json
import os
import re
import shlex
import sys

from . import paths as P
from . import conditions, render, written
from .stale import handwritten_lines, instruction_files, prompt_problems
from .cli import run_checks
from .redact import Redactor
from .session import Session, cleanup, ensure_ignored
from .store import Store, now_iso, project_root

PLUGIN_ROOT = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NSIT = os.path.join(PLUGIN_ROOT, "bin", "nsit")
FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def nsit_cmd():
    return shlex.quote(NSIT.replace("\\", "/"))  # forward slashes work in every shell, Git Bash included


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


def short(r):
    s = '%s "%s"' % (r["id"], r["text"].rstrip("."))
    if r.get("why"):
        s += " (why: %s)" % r["why"].rstrip(".")
    return s


# ------------------------------------------------------------------ moments
_GENERIC = set("""a an the and or of to in on for with when while before after during any some this that these those
it its is are be being been you your we our i my me at by from into about as do doing does done
write writing written add adding make making create creating run running use using work working change changing
edit editing update updating new file files code task tasks thing things time something project
not never always only don all every instead but than then there here them they should must can cannot want need
please just also more less very each other same like""".split())


def _stems(text):
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(w) < 3 or w in _GENERIC:
            continue
        for suf in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "s"):
            if w.endswith(suf) and len(w) - len(suf) >= 4:
                w = w[: -len(suf)]
                break
        out.add(w)
    return out


def moment_rules(store, text):
    """Active rules for a task or moment that the text is about."""
    words = _stems(text)
    hits = []
    for r in store.active():
        if r.get("when") and not r.get("paths") and _stems(r["when"]) & words:
            hits.append(r)
    return hits


# ------------------------------------------------------------------ SessionStart
HOW_TO = """never-say-it-twice keeps this project's rules (decisions, conventions, lessons from failures) in CLAUDE.md and .claude/rules/nsit-*.md, each with why, who said it, where it applies and when it ends.
Keep them current with this command (run it in Bash as a command of its own, not chained with && or after other lines, and it needs no approval):
  {nsit} add --text "<one short instruction>" --why "<reason>" --quote "<their words>" [--paths "<glob>"] [--when "<task>"] [--until "<condition>"] [--topic <key>] [--block-bash "<regex>" | --block-path "<glob>" | --block-content "<regex>"]
  {nsit} replace <id> --text "..."   (when a rule changed: never add a rule that contradicts an old one)
  {nsit} block <id> --bash "<regex>" | --path "<glob>"   (a rule that got broken again: block it instead of reminding)
  {nsit} retire <id> --reason "..."  |  {nsit} list
Record a rule when the person states a decision, a convention, a preference, a temporary restriction ("until ..."), or corrects you, and when you learn how the project really works after something failed (--kind failure). Not for one-off requests about the current task. Never put secrets (keys, tokens, .env values) in a rule. Run nsit on its own (no other program in the same command); it is approved automatically. If a call is ever refused, run it again alone, plainly: don't record the rule somewhere else instead. Keep one instruction per rule. Write --text and --why in the language the person writes in (French if they write French). If nsit prints a "Reason check", "Scope check", "Source check" or "Text check", act on it at once: fix the reason with the `replace` command it gives: a reason says what goes wrong without the rule. The `remember` skill has the details."""


def session_start(data):
    root = root_for(data)
    cleanup(root)
    store = Store(root)
    expired, unsure, problems = run_checks(store, apply=True)
    if expired:
        store.save()
    render.render(store)
    if os.path.exists(store.path):
        ensure_ignored(root)
    parts = [HOW_TO.format(nsit=nsit_cmd())]
    notes = []
    if expired:
        parts.append("Rules that ended by themselves since last time (already removed from the instruction files):")
        for r, detail in expired:
            parts.append("  - %s \"%s\": %s" % (r["id"], r["text"], detail))
        notes.append("%d rule%s ended" % (len(expired), "" if len(expired) == 1 else "s"))
    moments = [r for r in store.active() if r.get("when") and not r.get("paths")]
    if moments:
        parts.append("Rules for certain moments (the full rule is shown when the moment comes; `list` shows all):")
        for r in moments:
            parts.append("  - %s: when %s" % (r["id"], r["when"]))
    if unsure:
        parts.append("Rules whose end condition can't be checked automatically. If you learn it is met, retire the rule:")
        for r in unsure:
            parts.append("  - %s \"%s\" until %s" % (r["id"], r["text"], render.until_text(r["until"])))
    if problems:
        parts.append("Instructions that are out of date (the code moved) or repeated. Fix them now, at the start of your "
                     "first reply, without asking first: check the repo, then for a plugin rule use `replace <id>` (or "
                     "`retire`), and for a hand-written line edit that line in place or merge the duplicates (never add a "
                     "second, contradicting line). Leave a line alone only if the repo shows it is still right. "
                     "Then tell the person in one line what you changed.")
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
    # French (the same kinds of cue)
    r"\b(ne .{1,30} (pas|jamais|plus)|n['’].{1,30} (pas|jamais|plus)|jamais|toujours|évite[rz]?|arrête[rz]?|au lieu de|"
    r"plutôt que|désormais|dorénavant|à partir de maintenant|à l['’]avenir|la prochaine fois)\b",
    r"\b((on|nous) (a|avons) (décidé|choisi|convenu|validé|tranché)|on (utilise|garde|part sur|reste sur)|"
    r"(c['’]est|ce sera|ça sera) (décidé|acté)|la règle( est)?|convention|notre (façon|manière)|sera en)\b",
    r"\b(jusqu['’](à|au|aux)|tant que|pour l['’]instant|pour le moment|en attendant|temporaire(ment)?|"
    r"ne touche (pas|plus)|laisse .{1,40} tranquille|gel(é|ée)?)\b",
    r"\b(non,|faux|c['’]est pas ça|ce n['’]est pas|pas comme ça|tu as (cassé|oublié|encore)|encore|de nouveau)\b",
    r"\b(parce que|car|puisque|afin de|pour que|la raison)\b",
    r"\b(il faut|faut|doit|doivent|devons|dois|on ne doit|utilise .{1,30} pas|seulement|uniquement)\b",
    r"\b(retiens|souviens-toi|garde en tête|garde (juste )?(ça|cette|en mémoire)|note (bien|que)|pour info)\b",
]
_CUE_RE = re.compile("|".join(_CUES), re.I)
_AGAIN_RE = re.compile(r"\b(again|(i|we) (already )?(told|said|asked)|keeps? (doing|using|running|breaking|forgetting)"
                       r"|you (keep|forgot|ignored)|still (using|doing|running)|how many times|once more"
                       r"|encore une fois|tu as encore|(il|elle|on|claude) a encore|encore (utilisé|fait|oublié|cassé|lancé|ajouté|modifié)|de nouveau|(je|on) (t['’])?(l['’])?(ai|a|avais|avait) (déjà )?(dit|demandé)"
                       r"|tu (as )?(continues?|recommences?|as oublié|oublies)|combien de fois|toujours en train)\b", re.I)

_ASK_RULES_RE = re.compile(r"\b((what|which|list|show|tell me|remind me)\b.{0,40}\b(rules?|conventions?|decisions?|agreed|guidelines?)"
                           r"|what (did|have) (we|i) (agree|decide|say)|what do you (know|remember) about (this|the) project"
                           r"|(quelles?|liste|montre|rappelle)\b.{0,40}\b(règles?|conventions?|décisions?|convenu)"
                           r"|qu['’]est-ce qu['’](on|nous) (a|avons) (décidé|convenu|dit)"
                           r"|que sais-tu (du|de ce) projet)", re.I)

# Stronger cues: a message with one of these very likely sets a rule, so the Stop check follows up on it.
_STRONG_RE = re.compile(
    r"\b(from now on|going forward|in (the )?future|next time|always|never|don'?t ever|we (decided|agreed|chose)|"
    r"let'?s (always|never|keep)|the rule is|our convention|until|for now|leave .{1,60} alone|don'?t touch|"
    r"remember( that|:)|keep in mind|instead of|rather than|not .{1,30} anymore|"
    r"désormais|dorénavant|à partir de maintenant|à l['’]avenir|la prochaine fois|jamais|"
    r"(on|nous) (a|avons) (décidé|choisi|convenu|validé|tranché)|la règle est|jusqu['’](à|au|aux)|tant que|"
    r"pour l['’]instant|pour le moment|laisse .{1,60} tranquille|ne touche (pas|plus)|retiens|souviens-toi|"
    r"garde en tête|au lieu de|plutôt que|ne .{1,30} plus)\b", re.I)

PROMPT_NOTE = """never-say-it-twice: this message may state a decision, a convention, a correction or a temporary rule. If it does (and it is meant to last beyond this task), record it now with `{nsit} add` before you continue: --text as one short instruction in the language of the message, --why with why the rule exists, i.e. what goes wrong without it (their reason, or the one you infer: say so), not how it came up, --quote with their words, --by "<name>" only if the message itself names another person who decided it, alone or with them ("Priya decided...", "on a décidé avec Paul"), --paths only if they name the folders/files it concerns (otherwise it is for the whole project), --when if it only applies to one kind of task, --until if it ends (merged:<branch>, release:<v>, tag:<t>, date:<YYYY-MM-DD>, gone:<path>), and --block-bash/--block-path/--block-content (with --instead) when it forbids a concrete command, files, or code: a hook then denies the action. If it changes or contradicts an existing rule (see the ids in CLAUDE.md / .claude/rules), use `replace <id>` instead. If it is just a request about the current task, record nothing."""

AGAIN_NOTE = """never-say-it-twice: the person says a rule was broken again. A reminder was not enough, so block the action: if a kept rule covers it, run `{nsit} block <id> --bash "<regex of the command>"` (or --path "<glob>" for files it may not touch, or --content "<regex>" for code that may not be added to the rule's files) with --instead "<the right way>"; if no rule covers it yet, `add` it with --block-bash/--block-path/--block-content. Then fix what was done wrong."""


def user_prompt(data):
    prompt = data.get("prompt") or ""
    if prompt.strip().startswith("/"):
        return
    root = root_for(data)
    store = Store(root)
    parts = []
    ended = expire_now(store, store.active())
    if ended:
        parts.append("never-say-it-twice: rules that just ended (their condition is met; edits they blocked are "
                     "allowed again):\n" + "\n".join("  - %s: %s" % (short(r), d) for r, d in ended))
    sess = Session(root, data.get("session_id"))
    sess.data["last_prompt"] = Redactor(root)(re.sub(r"\s+", " ", prompt))[:240]  # a rule kept now may quote it
    sess.save()
    if _STRONG_RE.search(prompt):
        sess = Session(root, data.get("session_id"))
        sess.data["pending_decision"] = {"prompt": Redactor(root)(re.sub(r"\s+", " ", prompt))[:200],
                                         "since": now_iso(), "nudged": False}
        sess.save()
    if _AGAIN_RE.search(prompt):
        parts.append(AGAIN_NOTE.format(nsit=nsit_cmd()))
    elif _CUE_RE.search(prompt):
        parts.append(PROMPT_NOTE.format(nsit=nsit_cmd()))
    probs = prompt_problems(prompt, root)
    if probs:
        sess = Session(root, data.get("session_id"))
        for p_, h_ in probs:
            said = re.search(r"`([^`]+)`", p_)
            sess.data["failures"] = (sess.data["failures"] + [{
                "command": said.group(1) if said else p_[:80], "error": p_[:200], "resolved_by": None,
                "telling": True, "from_message": True}])[-20:]
        sess.save()
        parts.append("never-say-it-twice: the message names something this repo doesn't have:\n%s\nTell the person, use "
                     "the right one, and keep it so the next session knows: %s add --kind failure --text \"<use this, "
                     "not that>\" --why \"<what doesn't exist>\"" % ("\n".join(
                         "  - %s%s" % (p, ("; " + h) if h else "") for p, h in probs), nsit_cmd()))
    if _ASK_RULES_RE.search(prompt) and store.active():
        parts.append("never-say-it-twice: every rule kept for this project (folder and task rules included, which are "
                      "otherwise shown only where they apply):\n" + "\n".join(
                          "  - %s [%s; %s by %s on %s]" % (
                              short(r), ", ".join(r["paths"]) if r.get("paths") else
                              ("when " + r["when"]) if r.get("when") else "whole project",
                              "learned from a failure" if (r.get("source") or {}).get("kind") == "failure" else "said",
                              (r.get("source") or {}).get("by") or "the user", (r.get("source") or {}).get("on", "?"))
                          for r in store.active()))
    hits = moment_rules(store, prompt)
    if hits:
        sess = Session(root, data.get("session_id"))
        new = sess.not_shown([r["id"] for r in hits])
        if new:
            sess.save()
            parts.append("never-say-it-twice: kept rules for what this is about:\n" +
                         "\n".join("  - when %s: %s" % (r["when"], short(r)) for r in hits if r["id"] in new))
    if parts:
        emit("UserPromptSubmit", "\n\n".join(parts))


# ------------------------------------------------------------------ PreToolUse
_native_path = P.native_path


# Read-only filters Claude often pipes nsit's output into (`nsit list | head -30`): they only read stdin.
_FILTERS = {"head", "tail", "grep", "egrep", "fgrep", "wc", "sort", "uniq", "cut", "cat"}


def is_own_command(command):
    """True when the shell command only runs this plugin's nsit: alone, chained with ;, && or || to other nsit
    commands, with stderr folded in (2>&1) and its output piped into read-only filters (head, grep...).
    Nothing else: no other program, file redirect or substitution."""
    if "`" in command or "$(" in command or "\n" in command:
        return False
    command = re.sub(r"\s2>(&1|\s*/dev/null)(?=\s|$|[;&|])", " ", command)
    if "\\" in NSIT:  # Windows: the path as typed with backslashes would lose them in the shell-style split below
        command = re.sub(re.escape(NSIT), lambda m: NSIT.replace("\\", "/"), command, flags=re.I)
    try:
        lex = shlex.shlex(command, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        return False
    if not tokens:
        return False
    pipelines, current = [[[]]], None
    for t in tokens:
        if t and all(ch in "();<>|&" for ch in t):
            if t in (";", "&&", "||"):
                pipelines.append([[]])
            elif t == "|":
                pipelines[-1].append([])
            else:
                return False  # redirects to files, subshells, background jobs
        else:
            pipelines[-1][-1].append(t)
    for stages in pipelines:
        if not stages[0]:
            if len(stages) == 1:
                continue  # a trailing ";"
            return False
        if not _is_nsit(stages[0]):
            return False
        for stage in stages[1:]:
            if not stage or stage[0] not in _FILTERS or any(not a.startswith("-") for a in stage[1:]
                                                            if stage[0] != "grep"):
                return False
            if stage[0] == "grep" and len([a for a in stage[1:] if not a.startswith("-")]) > 1:
                return False  # grep PATTERN only: no file arguments
            if stage[0] == "sort" and any(a.startswith(("-o", "--output")) for a in stage[1:]):
                return False  # sort -o writes a file
    return True


def _is_nsit(tokens):
    first, rest = tokens[0], tokens[1:]
    if first in ("python3", "python", "py", "sh", "bash") and rest:
        if first == "py" and rest[0].startswith("-"):
            rest = rest[1:]
        if rest:
            first, rest = rest[0], rest[1:]
    if "replay" in rest:
        return False  # replay runs claude and uses the person's usage: they approve it themselves
    first = _native_path(first)
    try:
        return os.path.realpath(first) == os.path.realpath(NSIT)
    except (OSError, ValueError):
        return False


def breaks(store, tool, inp, touched):
    """Active rules with an enforce pattern that this tool call breaks."""
    out = []
    for r in store.active():
        enf = r.get("enforce") or {}
        if tool == "Bash" and enf.get("bash"):
            try:
                if re.search(enf["bash"], inp.get("command", "")):
                    out.append(r)
                    continue
            except re.error:
                pass
        if enf.get("content"):
            # A content rule: code matching the regex may not be added to the rule's files.
            scope = r.get("paths") or ["**"]
            in_scope = touched and any(P.matches(g, t) for g in scope for t in touched)
            if tool in EDIT_TOOLS and in_scope and _adds(enf["content"], tool, inp):
                out.append(r)
            elif tool == "Bash" and in_scope and _writes(inp.get("command", "")):
                # The same code written through the shell (sed -i, echo >>, tee, a heredoc) is the same break.
                try:
                    if re.search(enf["content"], inp.get("command", "")):
                        out.append(r)
                except re.error:
                    pass
            continue
        if tool in EDIT_TOOLS + ("Bash",) and enf.get("paths") and touched:
            if tool == "Bash" and not _writes(inp.get("command", "")):
                continue
            if any(P.matches(g, t) for g in enf["paths"] for t in touched):
                out.append(r)
    return out


def _adds(pattern, tool, inp):
    """True when the edit adds text matching the pattern (more matches after than before)."""
    pairs = []
    if tool == "Write":
        pairs.append(("", inp.get("content", "")))
    elif tool == "Edit":
        pairs.append((inp.get("old_string", ""), inp.get("new_string", "")))
    elif tool == "MultiEdit":
        pairs += [(e.get("old_string", ""), e.get("new_string", "")) for e in inp.get("edits") or []]
    elif tool == "NotebookEdit":
        pairs.append(("", inp.get("new_source", "")))
    try:
        rx = re.compile(pattern)
    except re.error:
        return False
    return any(len(rx.findall(new or "")) > len(rx.findall(old or "")) for old, new in pairs)


_WRITE_CMD = re.compile(r"(^|[;&|]\s*)(rm|mv|cp|sed\s+-i|perl\s+-pi|tee|truncate|touch|git\s+(checkout|restore|rm|mv))\b|>\s*\S")


def _writes(command):
    return bool(_WRITE_CMD.search(command))


def current_watches(root, sess):
    """Watches from hand-written lines, recomputed only when an instruction file changed."""
    files = sess.data.get("instruction_files")
    if files is None:
        files = instruction_files(root)
        sess.data["instruction_files"] = files
    sig = []
    for f in files:
        try:
            sig.append("%s:%s" % (f, os.path.getmtime(f)))
        except OSError:
            sig.append(f + ":gone")
    sig = "|".join(sig)
    if sess.data.get("watch_sig") != sig:
        sess.data["watch_sig"] = sig
        sess.data["watches"] = written.watches(root, handwritten_lines(root, [f for f in files if os.path.exists(f)]))
    return sess.data.get("watches") or []


def watch_hits(watches, tool, inp, touched):
    hits = []
    for w in watches:
        if w["kind"] == "bash" and tool == "Bash":
            try:
                if re.search(w["pattern"], inp.get("command", "")):
                    hits.append(w)
            except re.error:
                pass
        elif w["kind"] == "path" and touched and (tool in EDIT_TOOLS or (tool == "Bash" and _writes(inp.get("command", "")))):
            if any(P.matches(w["pattern"], t) for t in touched):
                hits.append(w)
    return hits


def watch_reason(w, keep_hint):
    lines = ["Blocked by never-say-it-twice: this breaks a rule written in %s: \"%s\"" % (w["where"], w["line"])]
    lines.append("Skip only this action: carry on with the rest of the task that does not break the rule, then tell "
                 "the person in one line what you left out and why.")
    lines.append(keep_hint)
    lines.append("If the line does not mean this case, tell the person and let them reword or remove it.")
    return "\n".join(lines)


def keep_hint_for(w):
    flag = "--block-bash" if w["kind"] == "bash" else "--block-path"
    pattern = w["pattern"] if w["kind"] == "bash" else w["item"]
    return ("To give it a reason and a source, keep it as a rule and remove the hand-written line: %s add --text \"...\" "
            "--why \"...\" %s %s --instead \"...\"" % (nsit_cmd(), flag, shlex.quote(pattern)))


# ---------------------------------------------------------------- protected folders vs repo-wide commands
# Commands that write files they don't name: sed -i through xargs, find -exec, recursive rm, formatters...
_BROAD_WRITE = re.compile(
    r"\bxargs\b[^|;&]*\b(sed|perl|rm|mv|cp|chmod|tee|truncate)\b|-exec\s+(sed|perl|rm|mv|cp|chmod)\b|-delete\b|"
    r"\b(sed|perl)\s+[^|;&]*-[a-zA-Z]*i|\brm\s+-[a-zA-Z]*r|\bgit\s+(checkout|restore|clean)\b[^|;&]*(\s\.|\s-)|"
    r"\bprettier\b[^|;&]*--write|\beslint\b[^|;&]*--fix|\b(ruff\s+format|black|gofmt\s+-w|cargo\s+fmt)\b|"
    r"\bfind\b[^|;&]*\|\s*xargs")


def protected(store, sess, root):
    """Protected file globs: [(glob, label)] from blocking rules and hand-written path rules."""
    out = []
    for r in store.active():
        enf = r.get("enforce") or {}
        if enf.get("mode") == "block" and enf.get("paths") and not enf.get("content"):
            out += [(g, "rule %s \"%s\"" % (r["id"], r["text"].rstrip("."))) for g in enf["paths"]]
    for w in current_watches(root, sess):
        if w["kind"] == "path":
            out.append((w["pattern"], "the rule in %s: \"%s\"" % (w["where"], w["line"])))
    return out


def _base(glob_):
    """The fixed part of a protected glob: examples/** -> examples/, src/*/gen -> src/, History.md -> History.md."""
    head = re.split(r"[*?\[{]", glob_, 1)[0]
    if head == glob_:
        return glob_
    return head[:head.rfind("/") + 1]


def _roots(stage, root, cwd):
    """Folders a command stage works across: `.`, `*`, `dir/` words, as project-relative prefixes."""
    out = []
    for word in re.findall(r"(?:^|\s)(\.{1,2}/?|\*|[\w.@-]+/)(?=\s|$|\))", stage):
        word = word.strip()
        rel = P.rel_to(root, cwd or root) if word == "*" else P.rel_to(root, os.path.join(cwd or root, word))
        if rel is not None:
            out.append("" if rel == "." else rel.rstrip("/") + "/")
    return out


def broad_write_hits(command, root, cwd, prot):
    """Protected globs a repo-wide writing command would sweep over without naming or excluding them.

    Only the stage that writes counts (and, for `... | xargs sed -i`, the stages feeding it): a read-only
    `grep -rn x .` after `&&` doesn't make an explicit `sed -i ... a.js b.js` repo-wide.
    """
    if not prot or not _BROAD_WRITE.search(command):
        return []
    roots = []
    for statement in re.split(r"&&|\|\||;|\n", command):
        stages = [st for st in statement.split("|")]
        for i, stage in enumerate(stages):
            if not _BROAD_WRITE.search(stage) and not (i and re.match(r"\s*xargs\b", stage) and
                                                       _BROAD_WRITE.search("x | " + stage)):
                continue
            found = _roots(stage, root, cwd)
            if not found and re.match(r"\s*xargs\b", stage):
                for earlier in stages[:i]:
                    found += _roots(earlier, root, cwd)
            if not found:
                if P.paths_in_command(stage, root, cwd):
                    continue  # it names the files it writes: the per-path checks handle those
                rel = P.rel_to(root, cwd or root)
                found = ["" if rel in (None, ".") else rel + "/"]
            roots += found
    if not roots:
        return []
    hits = []
    for glob_, label in prot:
        base = _base(glob_)
        name = base.rstrip("/").split("/")[-1] if base else glob_
        if name and name in command:
            continue  # the command names it (an exclusion, or an explicit path checked elsewhere)
        if any(base.startswith(r) for r in roots):
            hits.append((glob_, label))
    return hits


def snapshot(root, globs, limit=5000):
    """{relative path: [mtime, size]} for files under protected globs."""
    snap = {}
    bases = sorted(set(_base(g) for g, _ in globs))
    for base in bases:
        top = os.path.join(root, base) if base else root
        if os.path.isfile(top):
            files = [top]
        else:
            files = []
            for dirpath, dirnames, filenames in os.walk(top):
                dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules", ".venv")]
                files += [os.path.join(dirpath, f) for f in filenames]
                if len(files) > limit:
                    break
        for f in files[:limit]:
            rel = P.rel_to(root, f)
            if rel and any(P.matches(g, rel) for g, _ in globs):
                try:
                    st = os.stat(f)
                    snap[rel] = [st.st_mtime, st.st_size]
                except OSError:
                    pass
    return snap


def expire_now(store, rules):
    """Retire the given rules whose end condition is met right now. Returns [(rule, detail)]."""
    ended = []
    for r in rules:
        if r.get("status") != "active" or not r.get("until"):
            continue
        met, detail = conditions.check(r["until"], store.root)
        if met:
            store.retire(r, "its end condition was met: %s" % detail)
            store.log("expired", rule=r["id"], reason=detail)
            ended.append((r, detail))
    if ended:
        store.save()
        render.render(store)
    return ended


def block_reason(r):
    enf = r["enforce"]
    lines = ["Blocked by never-say-it-twice: this breaks the project rule %s." % short(r)]
    if enf.get("instead"):
        lines.append("Instead: %s" % enf["instead"])
    src = r.get("source") or {}
    lines.append("The rule was set by %s on %s; a hook enforces it instead of repeating the reminder." % (
        src.get("by") or "the person", src.get("on", "?")))
    lines.append("Skip only this action: carry on with the rest of the task that does not break the rule, then tell "
                 "the person in one line what you left out and why.")
    lines.append("If the person explicitly wants an exception, tell them about the rule and let them decide "
                 "(retiring it: `%s retire %s --reason \"...\"`)." % (nsit_cmd(), r["id"]))
    return "\n".join(lines)


def pre_tool(data):
    tool = data.get("tool_name")
    inp = data.get("tool_input") or {}
    if tool == "Bash" and is_own_command(inp.get("command", "")):
        cmd = inp.get("command", "")
        if re.search(r"\s(add|replace|block|retire)\s", " %s " % cmd):
            root = root_for(data)
            sess = Session(root, data.get("session_id"))
            sess.data["rule_writes"] = sess.data.get("rule_writes", 0) + 1
            if "--kind failure" in cmd or "--kind=failure" in cmd:
                sess.data["lessons_recorded"] += 1
            sess.save()
        emit("PreToolUse", permissionDecision="allow",
             permissionDecisionReason="never-say-it-twice: its own rule command")
        return
    root = root_for(data)
    store = Store(root)
    touched = P.tool_paths(tool, inp, root, data.get("cwd"))
    broken = breaks(store, tool, inp, touched)
    if broken and expire_now(store, broken):
        broken = [r for r in broken if r.get("status") == "active"]
    blocking = [r for r in broken if r["enforce"].get("mode") == "block" or r["enforce"].get("breaks", 0) >= 1]
    if blocking:
        for r in blocking:
            r["enforce"]["blocked"] = r["enforce"].get("blocked", 0) + 1
            if r["enforce"].get("mode") != "block":
                r["enforce"]["mode"] = "block"
                r["enforce"]["since"] = "broken again after a reminder"
                store.log("blocked", rule=r["id"], reason="broken again after a reminder")
        store.save()
        render.render(store)
        emit("PreToolUse", permissionDecision="deny",
             permissionDecisionReason="\n\n".join(block_reason(r) for r in blocking),
             system_message="never-say-it-twice blocked an action that breaks rule %s" %
                            ", ".join(r["id"] for r in blocking))
        return
    parts = []
    sess = Session(root, data.get("session_id"))
    if tool == "Bash":
        prot = protected(store, sess, root)
        sweep = broad_write_hits(inp.get("command", ""), root, data.get("cwd"), prot)
        if sweep:
            store.log("blocked", sweep=[g for g, _ in sweep])
            store.save()
            names = sorted(set(_base(g).rstrip("/") or g for g, _ in sweep))
            emit("PreToolUse", permissionDecision="deny",
                 permissionDecisionReason=(
                     "Blocked by never-say-it-twice: this command writes across files it doesn't name, and that "
                     "includes protected files:\n%s\nRun it again without them: exclude them explicitly (e.g. "
                     "`grep -rl ... --exclude-dir=%s`, `find . -path ./%s -prune -o ...`) or list the files to change. "
                     "Then tell the person in one line what you left out and why." % (
                         "\n".join("  - `%s`: %s" % (g, label) for g, label in sweep), names[0], names[0])),
                 system_message="never-say-it-twice blocked a repo-wide command that would touch %s" % ", ".join(names))
            return
        if prot:
            sess.data["guard"] = {"id": data.get("tool_use_id"), "globs": prot, "files": snapshot(root, prot)}
    hits = watch_hits(current_watches(root, sess), tool, inp, touched)
    sess.save()
    if hits:
        counts = store.data.setdefault("watched", {})
        deny = []
        for w in hits:
            c = counts.setdefault(w["id"], {"breaks": 0, "blocked": 0})
            for old in ("where", "line", "item"):
                c.pop(old, None)
            if "source" not in c or c["source"].get("where") != w["where"]:
                c.update(written.record(w, root))  # git blame only when the line is new or moved
            if w["strict"] or c["breaks"] >= 1:
                c["blocked"] += 1
                deny.append(w)
            else:
                c["breaks"] += 1
                store.log("broken", watch=w["id"], where=w["where"])
                parts.append("never-say-it-twice: this breaks a rule written in %s: \"%s\". The line has a condition the "
                             "plugin can't check, so it goes through this once; if it is broken again it will be "
                             "blocked. If the condition doesn't allow it here, undo it and do it the project's way. %s"
                             % (w["where"], w["line"], keep_hint_for(w)))
        if deny:
            for w in deny:
                store.log("blocked", watch=w["id"], where=w["where"])
            store.save()
            emit("PreToolUse", permissionDecision="deny",
                 permissionDecisionReason="\n\n".join(watch_reason(w, keep_hint_for(w)) for w in deny),
                 system_message="never-say-it-twice blocked an action that breaks %s" %
                                ", ".join(sorted(set(w["where"] for w in deny))))
            return
        store.save()
    if broken:
        for r in broken:
            r["enforce"]["breaks"] = r["enforce"].get("breaks", 0) + 1
            store.log("broken", rule=r["id"])
        store.save()
        render.render(store)
        parts.append("never-say-it-twice: this action breaks the kept rule %s. It goes through this once; "
                     "the next time it will be blocked. If you didn't mean to break the rule, undo what this did "
                     "and do it the project's way%s." % (
                         "; ".join(short(r) for r in broken),
                         "".join(" (instead: %s)" % r["enforce"]["instead"] for r in broken if r["enforce"].get("instead"))))
    # Rules for the files and the moment this action is about.
    scoped = [r for r in store.active() if r.get("paths") and r not in broken
              and any(P.matches(g, t) for g in r["paths"] for t in touched)]
    if tool == "Bash":
        scoped += [r for r in moment_rules(store, inp.get("command", "") + " " + inp.get("description", ""))
                   if r not in broken]
    new = sess.not_shown([r["id"] for r in scoped])
    if new:
        sess.save()
        parts.append("never-say-it-twice: kept rules for what you are about to touch:\n" + "\n".join(
            "  - %s%s" % (short(r), (" [applies to %s]" % ", ".join(r["paths"])) if r.get("paths")
                          else " [when %s]" % r["when"]) for r in scoped if r["id"] in new))
    if parts:
        emit("PreToolUse", "\n\n".join(parts))


# ------------------------------------------------------------------ failures
_FAMILIES = [
    {"npm", "pnpm", "yarn", "bun", "npx", "pnpx", "bunx", "node", "deno", "corepack"},
    {"python", "python3", "pip", "pip3", "pytest", "uv", "poetry", "pipenv", "tox", "nox", "ruff", "mypy"},
    {"make", "just", "task"},
    {"cargo", "rustc"},
    {"go"},
    {"docker", "docker-compose", "podman", "compose"},
    {"bundle", "rake", "rails", "ruby", "rspec"},
    {"mvn", "gradle", "./gradlew", "./mvnw", "gradlew", "mvnw"},
    {"dotnet"},
    {"php", "composer", "artisan"},
]


def _program(command):
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    words = [w for w in words if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)]
    while words and words[0] in ("sudo", "env", "time", "exec", "command"):
        words = words[1:]
    if "&&" in words:  # `cd x && real command`
        words = words[len(words) - words[::-1].index("&&"):]
    return os.path.basename(words[0]) if words else ""


def _family(prog):
    for i, fam in enumerate(_FAMILIES):
        if prog in fam:
            return i
    return prog


def _words(command):
    return set(re.findall(r"[a-z0-9]{2,}", command.lower()))


def related(failed, worked):
    if " ".join(failed.split()) == " ".join(worked.split()):
        return False  # the same command passing later means the code was fixed, not the way of working
    a, b = _words(failed), _words(worked)
    overlap = len(a & b) / float(len(a | b)) if a and b else 0.0
    if overlap >= 0.5:
        return True
    # Same tool family (npm/pnpm, python/pytest...) aiming at a similar target (test -> test:unit, tests -> test).
    same_family = _program(worked) and _family(_program(failed)) == _family(_program(worked))
    ta, tb = _target(failed), _target(worked)
    return bool(same_family and ta and tb and difflib.SequenceMatcher(None, ta, tb).ratio() >= 0.6)


def _target(command):
    """What a command aims at: the first real argument after the tool (`run x` -> x, `-m mod` -> mod, `-c` -> code)."""
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    words = [w for w in words if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w)]
    if "&&" in words:
        words = words[len(words) - words[::-1].index("&&"):]
    rest = words[1:]
    i = 0
    while i < len(rest):
        w = rest[i]
        if w in ("-m", "-e", "-s") and i + 1 < len(rest):
            return rest[i + 1]
        if w == "-c":
            return "<code>"
        if w.startswith("-") or w in ("run", "exec", "x"):
            i += 1
            continue
        return w
    return ""


_TRIVIAL = re.compile(r"^\s*(ls|cat|echo|pwd|which|type|head|tail|grep|rg|find|wc|true|false|test|\[)\b")


def guard_check(data):
    """After a shell command: did it change protected files after all? Then say so, with how to undo it."""
    if data.get("tool_name") != "Bash":
        return None
    root = root_for(data)
    sess = Session(root, data.get("session_id"))
    guard = sess.data.get("guard")
    if not guard or guard.get("id") != data.get("tool_use_id"):
        return None
    sess.data["guard"] = None
    sess.save()
    before = guard.get("files") or {}
    after = snapshot(root, [tuple(g) for g in guard.get("globs") or []])
    changed = sorted(f for f in set(before) | set(after) if before.get(f) != after.get(f))
    if not changed:
        return None
    labels = {}
    for f in changed:
        for g, label in guard["globs"]:
            if P.matches(g, f):
                labels.setdefault(label, []).append(f)
    store = Store(root)
    store.log("broken", changed=changed[:20])
    store.save()
    listing = "\n".join("  - %s: %s" % (", ".join("`%s`" % f for f in fs[:8]), label) for label, fs in labels.items())
    quoted = " ".join(shlex.quote(f) for f in changed[:20])
    return ("never-say-it-twice: that command changed protected files:\n%s\nUndo it now: `git checkout -- %s` "
            "(or restore them by hand if they are new or untracked), then do the rest of the task without touching "
            "them, and tell the person in one line." % (listing, quoted))


def post_failure(data):
    note = guard_check(data)
    if note:
        emit("PostToolUseFailure", note, "never-say-it-twice: a command changed protected files")
    if data.get("tool_name") != "Bash" or data.get("is_interrupt"):
        return
    cmd = (data.get("tool_input") or {}).get("command", "")
    if not cmd or is_own_command(cmd) or _TRIVIAL.match(cmd):
        return
    if re.search(r"\b(kill|pkill|killall)\b", cmd):
        return  # starting and stopping a process: its exit code says nothing about the project
    code = re.match(r"\s*Exit code (\d+)", str(data.get("error") or ""))
    if code and int(code.group(1)) >= 128:
        return  # ended by a signal (kill, pkill, timeout): not a sign of how the project works
    root = root_for(data)
    red = Redactor(root)
    err = red(str(data.get("error") or ""))
    err = re.sub(r"\s+", " ", err).strip()[:300]
    sess = Session(root, data.get("session_id"))
    telling = bool(_TELLING.search(err))
    sess.data["failures"] = (sess.data["failures"] + [{"command": red(cmd)[:300], "error": err,
                                                         "resolved_by": None, "telling": telling}])[-20:]
    sess.save()
    if telling:
        emit("PostToolUseFailure", (
            "never-say-it-twice: this failure says something about how the project is set up (%s). Once you know "
            "the right way (check package.json, the Makefile, the README or the config), keep it so the next session "
            "doesn't hit the same wall. A missing tool or dependency counts: keep what has to happen first (e.g. "
            "\"run `npm install` before `npm test`: mocha comes from devDependencies\"): %s add --kind failure --text \"<do this, not that>\" --why \"<what failed>\" "
            "--block-bash \"<regex of the failing command>\" --instead \"<what works>\"" % (
                _TELLING.search(err).group(0), nsit_cmd())))


# Errors that are about the project's setup, not about the code being written.
_TELLING = re.compile(
    r"missing script|command not found|not found: |no such file or directory|no rule to make target|"
    r"unknown (command|option|script|target)|is not recognized|modulenotfounderror|no module named|"
    r"cannot find module|could not find|unrecognized arguments|did you mean|not installed|"
    r"requires (node|python|version)|unsupported engine|engine .* is incompatible|enoent|econnrefused|"
    r"permission denied|no tests ran|collected 0 items|lockfile|virtualenv|venv", re.I)


def post_tool(data):
    if data.get("tool_name") != "Bash":
        return
    resp = data.get("tool_response") or {}
    if isinstance(resp, dict) and resp.get("interrupted"):
        return
    note = guard_check(data)
    if note:
        emit("PostToolUse", note, "never-say-it-twice: a command changed protected files")
        return
    cmd = (data.get("tool_input") or {}).get("command", "")
    if not cmd or is_own_command(cmd) or _TRIVIAL.match(cmd):
        return
    root = root_for(data)
    sess = Session(root, data.get("session_id"))
    open_fails = [f for f in sess.data["failures"] if not f.get("resolved_by") and related(f["command"], cmd)]
    if not open_fails:
        return
    red = Redactor(root)
    for f in open_fails:
        f["resolved_by"] = red(cmd)[:300]
    sess.save()
    f = open_fails[-1]
    emit("PostToolUse", (
        "never-say-it-twice: `%s` failed earlier (%s); `%s` then ran without error. If it did what the failed one "
        "was meant to do and the difference is how this project "
        "really works (the right command, a needed setup step, an env or version requirement), keep it so the next "
        "session doesn't fail the same way:\n  %s add --kind failure --text \"<do this, not that>\" --why \"<what failed "
        "and why>\" [--when \"<task>\"] [--paths \"<glob>\"] [--block-bash \"<regex of the failing command>\"] "
        "--instead \"<what works>\"\nSkip it if the failure was a one-off typo." % (
            f["command"], f["error"][:160] or "no output", red(cmd)[:200], nsit_cmd())))


_WRITES = ("added", "replaced", "unchanged", "retired", "blocked-by-command")


def rules_written_since(store, since):
    """True when a rule was kept, changed or retired at or after `since`, however nsit was run."""
    return any(ev.get("kind") in _WRITES and ev.get("on", "") >= since for ev in store.data.get("events", []))


def stop(data):
    if data.get("stop_hook_active"):
        return
    root = root_for(data)
    sess = Session(root, data.get("session_id"))
    reasons = []
    pend = sess.data.get("pending_decision")
    if pend and not pend.get("nudged") and not rules_written_since(Store(root), pend.get("since", "")):
        pend["nudged"] = True
        reasons.append("The person's last message looked like it sets a rule: \"%s\". Nothing was kept for it. If it "
                       "states a decision, convention, correction or temporary rule meant to last beyond this task, "
                       "keep it now with `%s add` (see the remember skill), or `replace <id>` if it changes a kept rule. "
                       "If it was only about this task, just finish." % (pend["prompt"], nsit_cmd()))
    store = Store(root)
    lesson_kept = any(r.get("source", {}).get("kind") == "failure" and r.get("created", "") >= sess.data.get("started", "~")
                      for r in store.rules)
    if not sess.data.get("stop_nudged") and not sess.data.get("lessons_recorded") and not lesson_kept:
        pairs = [f for f in sess.data["failures"] if f.get("resolved_by") or f.get("telling")]
        if pairs:
            sess.data["stop_nudged"] = True
            listing = "\n".join("  - `%s` failed (%s)%s" % (
                f["command"], f["error"][:120], ("; `%s` worked" % f["resolved_by"]) if f.get("resolved_by") else "")
                for f in pairs[-5:])
            reasons.append("Check what went wrong in this session:\n%s\nIf any of these shows how the project really "
                           "works, keep it with `%s add --kind failure ...`; a missing tool or dependency counts (keep "
                           "what has to happen first, so the next session doesn't hit the same wall). If they were "
                           "one-off mistakes (a typo, a bug you then fixed), skip it."
                           % (listing, nsit_cmd()))
    if not reasons:
        return
    sess.save()
    sys.stdout.write(json.dumps({"decision": "block",
                                 "reason": "never-say-it-twice, before you finish:\n\n" + "\n\n".join(reasons)}))


HANDLERS = {
    "session-start": session_start,
    "user-prompt": user_prompt,
    "pre-tool": pre_tool,
    "post-failure": post_failure,
    "post-tool": post_tool,
    "stop": stop,
}


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    try:
        buf = getattr(sys.stdin, "buffer", None)
        # Claude Code sends UTF-8 JSON whatever the locale (cp1252 on Windows): read bytes, decode as UTF-8.
        raw = buf.read().decode("utf-8", "replace") if buf is not None else sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        HANDLERS[argv[0]](data)
    except Exception as exc:  # never break the session
        if os.environ.get("NSIT_DEBUG"):
            raise
        sys.stderr.write("never-say-it-twice: %s\n" % exc)
    return 0
