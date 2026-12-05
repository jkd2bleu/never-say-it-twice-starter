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

_NEG = re.compile(r"\b(never|don'?t|do not|does not|must not|mustn'?t|should not|shouldn'?t|avoid|stop|no longer|"
                  r"not|instead of|rather than|forbidden|banned|prohibited)\b", re.I)
_ONE_ONLY = {"not", "instead of", "rather than"}  # "use A, not B": only the next item is forbidden
_POSITIVE = re.compile(r"\b(use|prefer|run|instead|rather|but|always)\b", re.I)
_CLAUSE_END = re.compile(r"[.;:!?](\s|$)|\s[-–—]\s|\bbut\b", re.I)
_CODE = re.compile(r"`([^`\n]+)`")
_PROGRAMS = {"npm", "pnpm", "yarn", "bun", "npx", "node", "deno", "pip", "pip3", "python", "python3", "pytest", "uv",
             "poetry", "make", "just", "cargo", "go", "docker", "docker-compose", "kubectl", "terraform", "git", "gh",
             "rm", "mv", "sudo", "curl", "wget", "brew", "apt", "apt-get", "bundle", "rails", "rake", "mvn",
             "gradle", "./gradlew", "dotnet", "composer", "php", "rsync", "ssh", "scp", "psql", "mysql", "redis-cli",
             "prisma", "drizzle-kit", "alembic", "jest", "vitest", "eslint", "prettier", "tsc", "ruff", "black"}


def _forbidden_items(line):
    """Backticked items a line forbids."""
    items = []
    for m in _NEG.finditer(line):
        word = m.group(1).lower()
        rest = line[m.end():]
        end = _CLAUSE_END.search(rest)
        clause = rest[:end.start()] if end else rest
        found = []
        pos = 0
        for c in _CODE.finditer(clause):
            between = clause[pos:c.start()]
            if found and _POSITIVE.search(between):
                break  # "never run `X`, use `Y`": stop before the allowed one
            found.append(c.group(1).strip())
            pos = c.end()
            if word in _ONE_ONLY:
                break
        items += found
    return items


def _is_command(item):
    words = item.split()
    return bool(words) and (words[0] in _PROGRAMS or words[0].startswith("./")) and "/" not in words[0][2:]


def _is_path(item):
    return " " not in item and ("/" in item or item.endswith("/")) and not item.startswith(("http", "-"))


_REASON = re.compile(r"(?:\bbecause\b|\bsince\b|\bso that\b|:\s|;\s|\s[-–—]\s)\s*(.+)$", re.I)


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
                        r"in production|in prod|in ci)\b", re.I)


def watches(root, lines=None):
    """Every watch derived from hand-written lines: dicts with id, where, line, kind, item, pattern, strict.

    strict: the line forbids it outright, so it is blocked from the first break. A line with a condition
    ("without", "unless", "only when"...) can't be judged by a pattern: the first break gets a reminder.
    """
    out = []
    for where, line in (lines if lines is not None else handwritten_lines(root)):
        for item in dict.fromkeys(_forbidden_items(line)):
            if _is_command(item):
                kind, pattern = "bash", command_regex(item)
            elif _is_path(item):
                kind, pattern = "path", item[2:] if item.startswith("./") else item
            else:
                continue
            wid = "w" + hashlib.sha1((line + "|" + item).encode("utf-8")).hexdigest()[:8]
            out.append({"id": wid, "where": where, "line": line, "kind": kind, "item": item, "pattern": pattern,
                        "strict": not _CONDITION.search(line)})
    return out
