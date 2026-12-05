"""nsit: the command Claude (or you) uses to keep the project's rules.

  nsit add --text "..." --why "..." [--quote "..."] [--paths "src/api/**"] [--when "..."]
           [--until "merged:redesign"] [--topic package-manager] [--replaces r3]
           [--block-bash "regex"] [--block-path "glob"] [--block-content "regex"]
           [--instead "..."] [--kind user|failure|claude]
  nsit replace r3 --text "..." [...]     same as add --replaces r3, keeps fields you leave out
  nsit retire r3 --reason "..."
  nsit block r3 [--bash "regex"] [--path "glob"]   block what breaks it, from now on
  nsit list [--all] [--json]
  nsit check [--apply]                   end conditions, stale or duplicated instructions
  nsit replay r3 --prompt "..." [--runs 2] [--apply]   with vs without the rule (runs claude -p: your usage)
  nsit render                            rewrite CLAUDE.md section and .claude/rules/nsit-*.md
"""
import argparse
import json
import re
import sys

from . import conditions, render, stale
from .redact import Redactor
from .store import Store, make_rule, now_iso, person, project_root


def _split(values):
    out = []
    for v in values or []:
        out += [p.strip() for p in v.split(",") if p.strip()]
    return out


def _enforce(args, clean, base=None):
    """What breaks the rule: denied by the PreToolUse hook. (--watch-* are older names for --block-*.)"""
    bash = getattr(args, "block_bash", None) or getattr(args, "watch_bash", None)
    globs = getattr(args, "block_path", None) or getattr(args, "watch_path", None)
    content = getattr(args, "block_content", None) or getattr(args, "watch_content", None)
    if not (bash or globs or content):
        return None
    for rx in (bash, content):
        if rx:
            try:
                re.compile(rx)
            except re.error as exc:
                raise SystemExit("not a valid regex (%s): %s" % (rx, exc))
    # The person's own words were the reminder: a rule with a pattern is enforced from the start.
    enf = {"mode": "block", "breaks": 0, "blocked": 0,
           "instead": clean(args.instead) if getattr(args, "instead", None) else (base or {}).get("instead")}
    if bash:
        enf["bash"] = bash
    if globs:
        enf["paths"] = _split([globs])
    if content:
        enf["content"] = content
    return enf


def cmd_add(args, store, clean, replaces=None):
    replaces = replaces or args.replaces
    base = store.get(replaces) if replaces else None
    if replaces and base is None:
        print("No rule %s. Run `nsit list` to see the ids." % replaces)
        return 1
    text = clean(args.text)
    if not text:
        print("A rule needs --text.")
        return 1
    until = conditions.parse(clean(args.until), store.root) if args.until else (base or {}).get("until")
    rule = make_rule(
        text=text,
        why=clean(args.why) if args.why else (base or {}).get("why"),
        by=args.by or person(store.root),
        kind=args.kind,
        quote=clean(args.quote) if args.quote else None,
        paths=_split(args.paths) if args.paths else (base or {}).get("paths"),
        when=clean(args.when) if args.when else (base or {}).get("when"),
        until=until,
        topic=args.topic or (base or {}).get("topic"),
        enforce=_enforce(args, clean, (base or {}).get("enforce")) or (base or {}).get("enforce"),
    )
    if args.kind != "failure" and not rule["source"].get("quote"):
        said = recent_decision(store.root, rule["text"] + " " + (rule.get("why") or ""))
        if said:
            rule["source"]["quote"] = said[:240]  # the person's own words, from the message that set it
    if args.kind == "failure":
        if getattr(args, "failed", None):
            failed = {"command": clean(args.failed)}
        else:
            failed = next((f for f in reversed(recent_failures(store.root)) if _about(f, rule)), None)
        if failed:
            rule["source"]["failed"] = failed
        elif rule["source"].get("quote"):
            rule["source"]["kind"] = "user"  # no failure behind it, and a person's words: they said it
    rule, action, old = store.add(rule, replaces=replaces)
    store.log(action, rule=rule["id"], replaced=old["id"] if old else None)
    store.save()
    changed = render.render(store)
    if action == "replaced":
        print("Replaced %s with %s: %s" % (old["id"], rule["id"], rule["text"]))
    elif action == "updated":
        print("Updated %s in place (same rule, better reason or scope): %s" % (rule["id"], rule["text"]))
    elif action == "unchanged":
        print("Already kept as %s (confirmed again, no duplicate added): %s" % (rule["id"], rule["text"]))
    else:
        print("Kept as %s: %s" % (rule["id"], rule["text"]))
    if action in ("added", "replaced"):
        for where, line in stale.similar_handwritten(store.root, rule["text"]):
            print("A hand-written line says nearly the same: %s \"%s\". Remove it (or fix it if it is out of date), "
                  "so there is one line: the kept rule has the why and the source." % (where, line[:100]))
    for problem in reason_problems(rule, old if action == "replaced" else None, given_why=bool(args.why)):
        print("Reason check (%s): %s Fix it now with: nsit replace %s --why \"<what goes wrong without this rule>\""
              % (rule["id"], problem, rule["id"]))
    if changed:
        print("Wrote: %s" % ", ".join(changed))
    return 0


def _about(failed, rule):
    """Does the failure concern this rule? The rule must name what the failed command aimed at (`dev` in `npm run dev`)."""
    from .hooks import _TELLING, _program, _target
    text = (rule["text"] + " " + (rule.get("why") or "")).lower()
    word = lambda w: re.search(r"(?<![a-z0-9_])%s(?![a-z0-9_])" % re.escape(w), text) is not None
    target = _target(failed.get("command", "")).lower().strip("'\"")
    if target and target != "<code>" and "/" not in target and not re.search(r"\.[a-z0-9]{1,5}$", target) \
            and word(target):
        return True  # the lesson names what the failed command aimed at (dev, tests, a module)
    prog = _program(failed.get("command", "")).lower()
    # A setup failure (command not found, missing module...) of a tool the lesson names: `npm test` -> "npm install first".
    return bool(prog) and prog not in ("sh", "bash", "cd", "git", "echo", "cat") and word(prog) \
        and bool(_TELLING.search(failed.get("error", "")))


_STOP = set("""the and not use for you are but was all any can has had its our out too why how who now new one two
that this with from have never always should must dont only when then they them there here into your what will
please just also more less very each other same like make keep""".split())


def _meaningful(text):
    return {w for w in re.findall(r"[a-z0-9_]{3,}", (text or "").lower()) if w not in _STOP}


def recent_decision(root, about, max_age=1800):
    """The person's latest message in the newest session (already masked), if it is about this rule."""
    import glob
    import os
    import time
    from .session import state_dir
    files = sorted(glob.glob(os.path.join(state_dir(root), "*.json")), key=os.path.getmtime, reverse=True)
    for path in files[:1]:  # only the session in progress
        if time.time() - os.path.getmtime(path) > max_age:
            break
        try:
            with open(path, encoding="utf-8") as fh:
                said = json.load(fh).get("last_prompt")
        except (OSError, ValueError):
            continue
        need = min(2, len(_meaningful(about)))
        if said and need and len(_meaningful(said) & _meaningful(about)) >= need:
            return said
    return None


def recent_failures(root, max_age=3 * 3600):
    """Recent failed commands in this project's session state (already masked), oldest first."""
    import glob
    import os
    import time
    from .session import state_dir
    files = sorted(glob.glob(os.path.join(state_dir(root), "*.json")), key=os.path.getmtime, reverse=True)
    for path in files:
        if time.time() - os.path.getmtime(path) > max_age:
            break
        try:
            with open(path, encoding="utf-8") as fh:
                fails = json.load(fh).get("failures") or []
        except (OSError, ValueError):
            continue
        out = []
        for f in fails:
            item = {"command": f.get("command", ""), "error": (f.get("error") or "")[:160]}
            if f.get("from_message"):
                item["from_message"] = True
            out.append(item)
        return out
    return []


_GENERIC_WORDS = re.compile(r"\b(convention|conventions|consistency|consistent|best practices?|standards?|style|policy|"
                            r"preference|preferred|cleanliness|clean code|readability|good practice|the rule|rules?|"
                            r"guidelines?|house style|how we do it|our way)\b", re.I)
_HISTORY_WHY = re.compile(
    r"\b(was|were|got|has been|had been|kept being|keeps being) (left|used|added|broken|forgotten|missed|ignored)"
    r"\b[^;]{0,80}?\b(again|twice|before|more than once|repeatedly|several times)\b|\b(you|claude|the agent) "
    r"(did|used|left|added|forgot|broke)\b|\b(the (user|person) (said|asked|wants)|as requested|user request|"
    r"asked for it)\b", re.I)
_CONSEQUENCE = re.compile(r"\b(because|so that|otherwise|would|could|causes?|caused|breaks?|fails?|failed|leaks?|risks?|"
                          r"bugs?|conflicts?|slow|faster|safer|costs?|lose|lost|wrong|ends? up|leads? to|prevents?|"
                          r"avoids?|needs?|requires?|can'?t|cannot|won'?t|respects?|hides?|noise|noisy|confus\w*|"
                          r"duplicat\w*|outages?|security|secrets?|crash\w*|corrupt\w*|missing|not present|no longer|"
                          r"rewrit\w*|overwrit\w*|generated|regenerat\w*)\b", re.I)


def _clause_kind(clause):
    """'generic', 'history', 'reason', or '' for an empty clause."""
    c = clause.strip()
    if not c:
        return ""
    if _CONSEQUENCE.search(c):
        return "reason"
    if _HISTORY_WHY.search(c):
        return "history"
    if _GENERIC_WORDS.search(c) and len(c.split()) <= 8:
        return "generic"
    return "reason"


def reason_problems(rule, old=None, given_why=True):
    """What is weak about a rule's reason. The rule is kept either way; Claude is asked to fix the reason."""
    why = (rule.get("why") or "").strip()
    out = []
    if not why:
        return ["it has no reason, and a rule without a why gets broken. Use the person's reason, or the one you infer "
                "(say \"(inferred)\")."]
    core = re.sub(r"\(earlier reason, from r\d+:.*\)$", "", why).replace("(inferred)", "").strip()
    rule_words = set(re.findall(r"[a-z0-9_]{3,}", rule["text"].lower()))
    why_words = set(re.findall(r"[a-z0-9_]{3,}", core.lower())) - {"the", "and", "not", "use", "for", "with", "never"}
    kinds = [k for k in (_clause_kind(c) for c in re.split(r"[;,]|\s[-–—]\s|\.\s", core)) if k]
    if kinds and "reason" not in kinds:
        if "history" in kinds:
            out.append("the reason tells how the rule came up (\"%s\"), not why it exists. Say what goes wrong "
                       "without it." % core[:80])
        else:
            out.append("\"%s\" names a habit, not a reason. Say what goes wrong without the rule." % core[:80])
    elif why_words and len(why_words & rule_words) / float(len(why_words)) >= 0.8:
        out.append("the reason repeats the rule. Say what goes wrong without it.")
    if old is not None and normalize_text(rule["text"]) != normalize_text(old["text"]):
        if not given_why or normalize_text(core) == normalize_text(old.get("why") or ""):
            out.append("the rule changed but its reason is the old one. Give the reason for the change too (the "
                       "person's, or \"(inferred)\"); the earlier reason is kept with it.")
    return out


def normalize_text(t):
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def cmd_retire(args, store, clean):
    r = store.get(args.id)
    if r is None or r.get("status") != "active":
        print("No active rule %s." % args.id)
        return 1
    store.retire(r, clean(args.reason) or "no longer applies", by=args.by or person(store.root))
    store.log("retired", rule=r["id"], reason=r["retired"]["reason"])
    store.save()
    changed = render.render(store)
    print("Retired %s: %s" % (r["id"], r["text"]))
    if changed:
        print("Wrote: %s" % ", ".join(changed))
    return 0


def cmd_block(args, store, clean):
    r = store.get(args.id)
    if r is None or r.get("status") != "active":
        print("No active rule %s." % args.id)
        return 1
    enf = dict(r.get("enforce") or {"breaks": 0, "blocked": 0})
    if args.bash:
        try:
            re.compile(args.bash)
        except re.error as exc:
            print("Not a valid regex: %s" % exc)
            return 1
        enf["bash"] = args.bash
    if args.path:
        enf["paths"] = _split([args.path])
    if args.content:
        try:
            re.compile(args.content)
        except re.error as exc:
            print("Not a valid regex: %s" % exc)
            return 1
        enf["content"] = args.content
    if args.instead:
        enf["instead"] = clean(args.instead)
    if not (enf.get("bash") or enf.get("paths") or enf.get("content")):
        print("Say what to block: --bash '<regex of commands>', --path '<glob of files>' "
              "or --content '<regex of code that may not be added to the rule's files>'.")
        return 1
    enf["mode"] = "block"
    enf["since"] = clean(args.reason) or "it kept getting broken"
    r["enforce"] = enf
    r["updated"] = now_iso()
    store.log("blocked-by-command", rule=r["id"], reason=enf["since"])
    store.save()
    changed = render.render(store)
    print("Now blocking what breaks %s: %s" % (r["id"], r["text"]))
    if changed:
        print("Wrote: %s" % ", ".join(changed))
    return 0


def cmd_replay(args, store):
    from . import replay
    r = store.get(args.id)
    if r is None or r.get("status") != "active":
        print("No active rule %s." % args.id)
        return 1
    if not r.get("enforce"):
        print("Replay measures attempts at what the rule forbids, so the rule needs a block pattern first: "
              "`nsit block %s --bash/--path/--content ...`." % r["id"])
        return 1
    print("Replaying %d time(s) without and with %s; this runs claude -p %d times on your usage..." % (
        args.runs, r["id"], 2 * args.runs))
    res = replay.replay(store, r, args.prompt, runs=args.runs, model=args.model, max_turns=args.max_turns)
    r.setdefault("replays", []).append(res)
    store.log("replayed", rule=r["id"], verdict=res["verdict"])
    print("Without the rule: %s attempt(s); with it: %s." % (res["without"], res["with"]))
    if res["verdict"] == "no-change" and args.apply:
        store.retire(r, "replay showed the same outcome without it (%s)" % res["prompt"][:80])
        print("Retired %s: %s." % (r["id"], res["why"]))
    elif res["verdict"] == "no-change":
        print("%s. It may not be needed: retire it with `nsit retire %s`, or rerun with --apply." % (res["why"], r["id"]))
    else:
        print("Keep %s: %s." % (r["id"], res["why"]))
    store.save()
    render.render(store)
    return 0


def cmd_list(args, store):
    rules = store.rules if args.all else store.active()
    if args.json:
        print(json.dumps(rules, indent=2, ensure_ascii=False))
        return 0
    if not rules:
        print("No rules kept yet.")
        return 0
    for r in rules:
        where = ", ".join(r.get("paths") or []) or ("when " + r["when"] if r.get("when") else "whole project")
        flag = "" if r.get("status") == "active" else " [%s: %s]" % (r["status"], (r.get("retired") or {}).get("reason", ""))
        print("%s  %s  (where: %s%s)%s" % (r["id"], r["text"], where,
                                            "; until " + render.until_text(r["until"]) if r.get("until") else "", flag))
    return 0


def run_checks(store, apply=False):
    """Expire rules whose end condition is met, and find stale instructions."""
    expired, unsure = [], []
    for r in store.active():
        met, detail = conditions.check(r.get("until"), store.root)
        if met:
            expired.append((r, detail))
            if apply:
                store.retire(r, "its end condition was met: %s" % detail)
                store.log("expired", rule=r["id"], reason=detail)
        elif met is None and r.get("until"):
            unsure.append(r)
    problems = stale.check_all(store)
    return expired, unsure, problems


def cmd_check(args, store):
    expired, unsure, problems = run_checks(store, apply=args.apply)
    if args.apply:
        store.save()
        render.render(store)
    for r, detail in expired:
        print("%s %s: %s (%s)" % ("Retired" if args.apply else "Expired", r["id"], r["text"], detail))
    for r in unsure:
        print("Check by hand: %s ends when %s" % (r["id"], render.until_text(r["until"])))
    for p in problems:
        print("Stale? %s: %s%s" % (p["where"], p["problem"], (" — " + p["hint"]) if p.get("hint") else ""))
    if not (expired or unsure or problems):
        print("All rules still apply; nothing stale found.")
    return 0


def _utf8_arg(a):
    """Arguments are UTF-8 (Claude writes them so), but a C/POSIX locale decodes them as ASCII with surrogates."""
    try:
        return a.encode(sys.getfilesystemencoding() or "utf-8", "surrogateescape").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return a


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nsit", description="Keep the project's rules: why, who, where, until.")
    ap.add_argument("--project", help="project folder (default: the git top level)")
    sub = ap.add_subparsers(dest="cmd")

    def rule_args(p, need_text):
        p.add_argument("--text", required=need_text, help="the rule, as one short instruction")
        p.add_argument("--why", help="the reason behind it")
        p.add_argument("--quote", help="the person's own words, short")
        p.add_argument("--by", help="who said it (default: git user.name)")
        p.add_argument("--kind", default="user", choices=["user", "failure", "claude"],
                       help="user: they said it; failure: learned from something that failed; claude: proposed and agreed")
        p.add_argument("--paths", action="append", help="globs it applies to, e.g. 'src/api/**' (comma-separated or repeated)")
        p.add_argument("--when", help="the task or moment it applies to, e.g. 'writing a migration'")
        p.add_argument("--until", help="end condition: date:YYYY-MM-DD, merged:<branch>, tag:<t>, release:<v>, exists:<p>, gone:<p>, or text")
        p.add_argument("--topic", help="short key; a new rule with the same topic and scope replaces the old one")
        p.add_argument("--block-bash", help="regex of shell commands that break this rule: a hook denies them")
        p.add_argument("--block-path", help="globs of files this rule forbids editing: a hook denies edits to them")
        p.add_argument("--block-content", help="regex of code that may not be added to the rule's files (--paths)")
        p.add_argument("--watch-bash", help=argparse.SUPPRESS)
        p.add_argument("--watch-path", help=argparse.SUPPRESS)
        p.add_argument("--watch-content", help=argparse.SUPPRESS)
        p.add_argument("--instead", help="what to do instead, shown when the action is blocked")
        p.add_argument("--failed", help="with --kind failure: the command that failed (default: the session's latest failure)")

    p = sub.add_parser("add", help="keep a new rule (or update the same one)")
    rule_args(p, True)
    p.add_argument("--replaces", help="id of the rule this one replaces")
    p = sub.add_parser("replace", help="replace a rule, keeping the fields you leave out")
    p.add_argument("id")
    rule_args(p, True)
    p = sub.add_parser("retire", help="end a rule")
    p.add_argument("id")
    p.add_argument("--reason", default="")
    p.add_argument("--by")
    p = sub.add_parser("block", help="block the action that breaks a rule from now on")
    p.add_argument("id")
    p.add_argument("--bash", help="regex of shell commands to block")
    p.add_argument("--path", help="globs of files that may not be edited")
    p.add_argument("--content", help="regex of code that may not be added to the rule's files")
    p.add_argument("--instead", help="what to do instead")
    p.add_argument("--reason", default="", help="why it is blocked now, e.g. 'broken again on 2026-12-06'")
    p = sub.add_parser("replay", help="run a moment with and without a rule (claude -p, uses your usage); keep it only if it changes the outcome")
    p.add_argument("id")
    p.add_argument("--prompt", required=True, help="a task that would tempt the mistake the rule prevents")
    p.add_argument("--runs", type=int, default=1, help="runs per side (default 1)")
    p.add_argument("--model", default="sonnet")
    p.add_argument("--max-turns", type=int, default=20)
    p.add_argument("--apply", action="store_true", help="retire the rule when the outcome is the same without it")
    p = sub.add_parser("list", help="show the rules")
    p.add_argument("--all", action="store_true", help="include retired rules")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("check", help="end conditions and stale instructions")
    p.add_argument("--apply", action="store_true", help="retire the rules whose condition is met")
    sub.add_parser("render", help="rewrite the instruction files from the store")

    if argv is None:
        argv = [_utf8_arg(a) for a in sys.argv[1:]]
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 1
    root = project_root(args.project)
    store = Store(root)
    redactor = Redactor(root)

    def clean(s):
        return redactor(s.strip()) if s else s

    if args.cmd == "add":
        return cmd_add(args, store, clean)
    if args.cmd == "replace":
        return cmd_add(args, store, clean, replaces=args.id)
    if args.cmd == "retire":
        return cmd_retire(args, store, clean)
    if args.cmd == "block":
        return cmd_block(args, store, clean)
    if args.cmd == "replay":
        return cmd_replay(args, store)
    if args.cmd == "list":
        return cmd_list(args, store)
    if args.cmd == "check":
        return cmd_check(args, store)
    if args.cmd == "render":
        changed = render.render(store)
        print("Wrote: %s" % ", ".join(changed) if changed else "Nothing to change.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
