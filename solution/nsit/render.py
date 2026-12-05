"""Write the active rules where Claude Code reads them.

- Rules for the whole project go into a marked section of the project's CLAUDE.md.
- Rules for some folders go into .claude/rules/nsit-<name>.md with a `paths:` list,
  which Claude Code loads only when it works with matching files.
Everything outside the marked section of CLAUDE.md is left as it is.
"""
import glob
import os
import re

START = "<!-- never-say-it-twice:start -->"
END = "<!-- never-say-it-twice:end -->"
RULES_DIR = os.path.join(".claude", "rules")
PREFIX = "nsit-"


def until_text(until):
    if not until:
        return None
    return until.get("text") or until.get("raw")


def rule_block(r):
    text = r["text"].strip()
    lines = ["- **%s**" % (text if text[-1:] in ".!?" else text + ".")]
    meta = []
    if r.get("why"):
        meta.append("Why: %s" % r["why"].rstrip("."))
    src = r.get("source") or {}
    who = src.get("by") or "the user"
    kind = src.get("kind", "user")
    failed = src.get("failed") or {}
    if kind == "failure" and failed.get("from_message"):
        fail = "learned when a request named `%s`, which this repo doesn't have (%s's session)" % (
            failed.get("command", "?"), who)
    elif kind == "failure" and failed.get("command"):
        fail = "learned when `%s` failed%s in %s's session" % (
            failed["command"][:80], (" (%s)" % failed["error"][:80]) if failed.get("error") else "", who)
    elif kind == "failure" and failed.get("error"):
        fail = "learned from the error \"%s\" in %s's session" % (failed["error"][:100].replace('"', "'"), who)
    else:
        fail = "learned from a failure in %s's session" % who
    if src.get("reported_by"):
        who = "%s (reported by %s)" % (who, src["reported_by"])
    origin = {"user": "said by %s" % who, "failure": fail,
              "claude": "agreed with %s" % who}.get(kind, "said by %s" % who)
    s = "Source: %s, %s" % (origin, src.get("on", "?"))
    if src.get("quote"):
        s += ' ("%s")' % src["quote"].replace('"', "'")
    meta.append(s)
    if r.get("paths"):
        meta.append("Applies to: %s" % ", ".join("`%s`" % p for p in r["paths"]))
    elif r.get("when"):
        meta.append("Applies: when %s" % r["when"])
    else:
        meta.append("Applies to: whole project")
    if until_text(r.get("until")):
        meta.append("Until: %s" % until_text(r["until"]))
    enf = r.get("enforce")
    if enf:
        what = " and ".join(x for x in (
            ("commands matching `%s`" % enf["bash"]) if enf.get("bash") else "",
            ("adding code matching `%s`" % enf["content"]) if enf.get("content") else "",
            ("edits to %s" % ", ".join("`%s`" % g for g in enf["paths"])) if enf.get("paths") and not enf.get("content") else "",
        ) if x)
        meta.append("Blocked by a hook: %s" % what)
    meta.append("id %s" % r["id"])
    lines.append("  " + " · ".join(meta) + ".")
    return "\n".join(lines)


def claude_md_section(rules):
    body = [START, "## Project rules", "",
            "_Kept by the never-say-it-twice plugin: each rule says why, who said it and where it applies. "
            "Change them with the plugin's `nsit` command so outdated lines are replaced, not added to._", ""]
    for r in rules:
        body.append(rule_block(r))
    body.append(END)
    return "\n".join(body)


def _write_if_changed(path, content):
    """Write UTF-8, keeping the file's own line endings (\n by default, \r\n if it already used them)."""
    old, newline = None, "\n"
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as fh:
            raw = fh.read()
        newline = "\r\n" if "\r\n" in raw else "\n"
        old = raw.replace("\r\n", "\n")
    if old == content:
        return False
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as fh:
        fh.write(content)
    return True


def render_claude_md(root, rules):
    path = os.path.join(root, "CLAUDE.md")
    text = ""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if rules:
        section = claude_md_section(rules)
        if pattern.search(text):
            new = pattern.sub(lambda m: section, text, count=1)
        else:
            new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + section + "\n"
    else:
        if not pattern.search(text):
            return False
        new = pattern.sub("", text, count=1)
        new = re.sub(r"\n{3,}", "\n\n", new).rstrip("\n") + "\n"
        if not new.strip():
            os.remove(path)
            return True
    return _write_if_changed(path, new)


def slug(paths):
    first = paths[0]
    s = re.sub(r"\*+", "", first)
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    s = s or "files"
    if len(paths) > 1:
        s += "-and-%d-more" % (len(paths) - 1)
    return s[:60]


def scoped_file(paths, rules):
    head = ["---", "paths:"]
    for p in paths:
        head.append('  - "%s"' % p.replace('"', '\\"'))
    head += ["---", "", "# Rules for %s" % ", ".join("`%s`" % p for p in paths), "",
             "_Kept by the never-say-it-twice plugin. Claude Code loads this file only when working "
             "with these files._", ""]
    return "\n".join(head + [rule_block(r) for r in rules]) + "\n"


def render_scoped(root, rules):
    groups = {}
    for r in rules:
        key = tuple(r["paths"])
        groups.setdefault(key, []).append(r)
    wanted = {}
    used = set()
    for paths, rs in sorted(groups.items()):
        name = slug(list(paths))
        base, n = name, 2
        while name in used:
            name = "%s-%d" % (base, n)
            n += 1
        used.add(name)
        wanted[os.path.join(root, RULES_DIR, PREFIX + name + ".md")] = scoped_file(list(paths), rs)
    changed = []
    for path in glob.glob(os.path.join(root, RULES_DIR, PREFIX + "*.md")):
        if path not in wanted:
            os.remove(path)
            changed.append(path)
    for path, content in wanted.items():
        if _write_if_changed(path, content):
            changed.append(path)
    return changed


MOMENTS = os.path.join(".claude", "never-say-it-twice", "moments.md")


def render_moments(root, rules):
    """Rules for a task or moment: kept out of the always-loaded files, shown by a hook when the moment comes."""
    path = os.path.join(root, MOMENTS)
    if not rules:
        if os.path.exists(path):
            os.remove(path)
            return True
        return False
    lines = ["# Rules for certain moments", "",
             "_Kept by the never-say-it-twice plugin. Not loaded all the time: its hooks show a rule when "
             "a prompt or a command matches its moment._", ""]
    for r in rules:
        lines.append(rule_block(r))
    return _write_if_changed(path, "\n".join(lines) + "\n")


def render(store):
    """Regenerate every file from the store. Returns the files that changed (relative paths)."""
    active = store.active()
    root = store.root
    changed = []
    if render_claude_md(root, [r for r in active if not r.get("paths") and not r.get("when")]):
        changed.append("CLAUDE.md")
    changed += [os.path.relpath(p, root).replace(os.sep, "/") for p in render_scoped(root, [r for r in active if r.get("paths")])]
    if render_moments(root, [r for r in active if r.get("when") and not r.get("paths")]):
        changed.append(MOMENTS)
    return changed
