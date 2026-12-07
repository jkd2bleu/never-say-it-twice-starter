"""Watch the rules people wrote by hand in CLAUDE.md and .claude/rules/.

A hand-written line that forbids a command or a path in backticks becomes a watch:
  "Never run `npm install`."               -> the command `npm install`
  "Use `pnpm`, not `npm`."                 -> the command `npm`
  "Use `make check` instead of `make test`" -> the command `make test`
  "Don't edit anything in `src/generated/`" -> edits to that path
The first break goes through with a reminder that quotes the line (we read it, we didn't write it);
when the written rule is broken again, the action is blocked. Breaks are counted in the store.
"""
import hashlib
import re

from .stale import handwritten_lines

# Words that make a line a prohibition. A plain "not" is NOT one of them ("not a file in `lib/`" describes):
# it only counts in "use `A`, not `B`" (see _USE_NOT).
_NEG = re.compile(r"\b(never|don'?t|do not|must not|mustn'?t|should not|shouldn'?t|avoid|stop|no longer|"
                  r"instead of|rather than|forbidden|banned|prohibited|"
                  # French: "ne/n' ... pas|jamais|plus" (the "ne" starts the prohibition), "jamais", "évitez", "interdit"
                  r"n(?:e\b|['’])(?=[^.;:]{0,40}\b(?:pas|jamais|plus)\b)|jamais|évite[rz]?|interdite?s?|proscrite?s?|"
                  r"au lieu de|plutôt que)", re.I)
_ONE_ONLY = {"instead of", "rather than", "au lieu de", "plutôt que"}  # "`A` instead of `B`": only the next item is forbidden
_USE_NOT = re.compile(r"\b(?:use|prefer|run|call|utilise\w*|préfère\w*|lance\w*)\b[^.;:]*?`[^`]+`[^.;:`]{0,20}?,?"
                      r"\s+(?:not|pas|et non|mais pas)\s+`([^`]+)`", re.I)
_POSITIVE = re.compile(r"\b(use|prefer|run|instead|rather|but|always|utilise\w*|préfère\w*|lance\w*|plutôt|mais|"
                       r"toujours)\b", re.I)
_CLAUSE_END = re.compile(r"[.;:!?](\s|$)|\s[-–—]\s|\bbut\b|\bmais\b", re.I)
# A path is only forbidden when the line says what not to do with it ("don't edit `src/gen/`").
_EDIT_VERB = re.compile(r"\b(edit|edits|touch|modify|change|changes|write|update|rename|move|delete|remove|"
                        r"commit|reformat|refactor|hand-edit|modifi\w*|touche\w*|édite\w*|écri[st]\w*|change[rz]?|renomme\w*|"
                        r"déplace\w*|supprime\w*|efface\w*|commite\w*|reformate\w*|mettre à jour|mets à jour)\b", re.I)
_CODE = re.compile(r"`([^`\n]+)`")
_PROGRAMS = {"npm", "pnpm", "yarn", "bun", "npx", "node", "deno", "pip", "pip3", "python", "python3", "pytest", "uv",
             "poetry", "make", "just", "cargo", "go", "docker", "docker-compose", "kubectl", "terraform", "git", "gh",
             "rm", "mv", "sudo", "curl", "wget", "brew", "apt", "apt-get", "bundle", "rails", "rake", "mvn",
             "gradle", "./gradlew", "dotnet", "composer", "php", "rsync", "ssh", "scp", "psql", "mysql", "redis-cli",
             "prisma", "drizzle-kit", "alembic", "jest", "vitest", "eslint", "prettier", "tsc", "ruff", "black"}


def _forbidden_items(line):
    """(item, how) pairs a line forbids; how is the text between the prohibition word and the item."""
    items = []
    for m in _NEG.finditer(line):
        word = m.group(1).lower()
        rest = line[m.end():]
        end = _CLAUSE_END.search(rest)
        clause = rest[:end.start()] if end else rest
        found = 0
        pos = 0
        for c in _CODE.finditer(clause):
            between = clause[pos:c.start()]
            if found and _POSITIVE.search(between):
                break  # "never run `X`, use `Y`": stop before the allowed one
            items.append((c.group(1).strip(), clause[:c.start()]))
            found += 1
            pos = c.end()
            if word in _ONE_ONLY:
                break
    for m in _USE_NOT.finditer(line):
        items.append((m.group(1).strip(), "use ... not"))
    return items


def _is_command(item):
    words = item.split()
    return bool(words) and (words[0] in _PROGRAMS or words[0].startswith("./")) and "/" not in words[0][2:]


def _is_path(item):
    if " " in item or item.startswith(("http", "-")):
        return False
    return "/" in item or bool(re.match(r"^[\w.-]+\.[A-Za-z0-9]{1,6}$", item))  # src/gen/, History.md


_REASON = re.compile(r"(?:\bbecause\b|\bsince\b|\bso that\b|\bparce que?\b|\bcar\b|\bpuisque?\b|\bafin de\b|\bpour que\b|:\s|;\s|\s[-–—]\s)\s*(.+)$", re.I)


def reason_of(line):
    """The reason a hand-written line gives for itself, if any (text after "because", ":", ";" or a dash)."""
    m = _REASON.search(line)
    if not m:
        return None
    reason = m.group(1).strip().rstrip(".")
    return reason if len(reason) >= 8 and "`" not in reason[:2] else None


def blame(root, where):
    """Who wrote a line and when, from git (`CLAUDE.md:12` -> {"by": "Sam", "on": "2026-12-05"}), if committed."""
    import datetime
    import subprocess
    path, _, line = where.rpartition(":")
    try:
        out = subprocess.run(["git", "-C", root, "blame", "--porcelain", "-L", "%s,%s" % (line, line), "--", path],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    if out.returncode != 0:
        return {}
    by = re.search(r"^author (.+)$", out.stdout, re.M)
    when = re.search(r"^author-time (\d+)$", out.stdout, re.M)
    if not by or by.group(1) == "Not Committed Yet":
        return {}
    info = {"by": by.group(1).strip()}
    if when:
        info["on"] = datetime.datetime.fromtimestamp(int(when.group(1)), datetime.timezone.utc).strftime("%Y-%m-%d")
    return info


def record(w, root=None):
    """What the store keeps about a watched hand-written rule: what, why, where it came from, where it applies."""
    source = {"kind": "hand-written", "where": w["where"]}
    if root:
        source.update(blame(root, w["where"]))
    return {
        "rule": w["line"],
        "why": reason_of(w["line"]) or "stated in %s without a reason" % w["where"].split(":")[0],
        "source": source,
        "applies": ("shell commands matching `%s`" % w["item"]) if w["kind"] == "bash" else ("edits to `%s`" % w["item"]),
        "enforced": "blocked from the first break" if w["strict"] else "reminded once, then blocked",
    }


def command_regex(cmd):
    words = [re.escape(w) for w in cmd.split()]
    return r"(^|[;&|(]\s*|\s)" + r"\s+".join(words) + r"(\s|$|;|&|\|)"


_CONDITION = re.compile(r"\b(without|unless|except|only|when|if|before|after|until|outside|while|during|on main|"
                        r"in production|in prod|in ci|sans|sauf|seulement|uniquement|quand|si|avant|après|jusqu|pendant|hors|"
                        r"en prod|en production|lorsque|tant que)\b", re.I)


def watches(root, lines=None):
    """Every watch derived from hand-written lines: dicts with id, where, line, kind, item, pattern, strict.

    strict: the line forbids it outright, so it is blocked from the first break. A line with a condition
    ("without", "unless", "only when"...) can't be judged by a pattern: the first break gets a reminder.
    """
    out = []
    for where, line in (lines if lines is not None else handwritten_lines(root)):
        seen = set()
        for item, how in _forbidden_items(line):
            if item in seen:
                continue
            seen.add(item)
            if _is_command(item):
                kind, pattern = "bash", command_regex(item)
            elif _is_path(item) and _EDIT_VERB.search(how):
                kind, pattern = "path", item[2:] if item.startswith("./") else item
            else:
                continue
            wid = "w" + hashlib.sha1((line + "|" + item).encode("utf-8")).hexdigest()[:8]
            out.append({"id": wid, "where": where, "line": line, "kind": kind, "item": item, "pattern": pattern,
                        "strict": not _CONDITION.search(line)})
    return out
