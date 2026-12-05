"""Glob matching for rule scopes (`src/api/**`, `*.sql`, `docs/`), and finding paths in commands."""
import os
import re
import shlex

_cache = {}


def glob_re(pattern):
    if pattern in _cache:
        return _cache[pattern]
    p = pattern.strip()
    if p.startswith("./"):
        p = p[2:]
    if p.endswith("/"):
        p += "**"
    if "/" not in p.rstrip("*"):
        p = "**/" + p  # a bare name or *.ext matches at any depth
    out, i = "", 0
    while i < len(p):
        c = p[i]
        if p.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif p.startswith("**", i):
            out += ".*"
            i += 2
        elif c == "*":
            out += "[^/]*"
            i += 1
        elif c == "?":
            out += "[^/]"
            i += 1
        elif c == "{":
            j = p.find("}", i)
            if j < 0:
                out += re.escape(c)
                i += 1
            else:
                out += "(?:%s)" % "|".join(re.escape(x) for x in p[i + 1:j].split(","))
                i = j + 1
        else:
            out += re.escape(c)
            i += 1
    rx = re.compile("^%s(?:/.*)?$" % out)
    _cache[pattern] = rx
    return rx


def matches(pattern, rel):
    rel = rel.replace(os.sep, "/")
    if rel.startswith("./"):
        rel = rel[2:]
    return bool(glob_re(pattern).match(rel))


def native_path(p, windows=None):
    """Git Bash writes C:/x as /c/x; on Windows turn it back into C:/x so it compares with real paths."""
    windows = os.name == "nt" if windows is None else windows
    m = re.match(r"^/([a-zA-Z])/(.*)$", p or "")
    return "%s:/%s" % (m.group(1).upper(), m.group(2)) if windows and m else p


def rel_to(root, path):
    """A path relative to the project, or None when it is outside it."""
    if not path:
        return None
    path = native_path(path)
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    root = os.path.realpath(root)
    if full != root and not full.startswith(root + os.sep):
        return None
    return os.path.relpath(full, root).replace(os.sep, "/")


def paths_in_command(command, root, cwd=None):
    """Words of a shell command that look like project paths."""
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        words = command.split()
    out = []
    base = cwd or root
    for w in words:
        if w.startswith("-") and "=" in w:
            w = w.split("=", 1)[1]
        if not w or w.startswith("-") or "://" in w:
            continue
        if "/" in w or re.search(r"\.[A-Za-z0-9]{1,6}$", w):
            rel = rel_to(root, os.path.join(base, w) if not os.path.isabs(w) else w)
            if rel and rel != ".":
                out.append(rel)
    return out


def tool_paths(tool, inp, root, cwd=None):
    """The project paths a tool call touches."""
    if tool == "Bash":
        return paths_in_command(inp.get("command", ""), root, cwd)
    out = []
    for key in ("file_path", "notebook_path", "path"):
        v = inp.get(key)
        if v:
            rel = rel_to(root, v)
            if rel:
                out.append(rel)
    return out
