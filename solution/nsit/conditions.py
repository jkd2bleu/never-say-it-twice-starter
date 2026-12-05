"""End conditions: when a rule stops applying by itself.

An `--until` value is one of:
  date:2026-12-20        the rule ends on that day
  merged:<branch>        ends once <branch> is merged into the main branch
  tag:<name>             ends once the git tag exists (also tries v<name>)
  release:<version>      ends once tag <version>/v<version> exists, or package.json/pyproject reaches it
  exists:<path>          ends once the path exists
  gone:<path>            ends once the path is gone
  anything else          kept as text: Claude is reminded to check it at session start
"""
import datetime
import json
import os
import re

from .store import git


def parse(raw, root=None):
    raw = (raw or "").strip()
    if not raw:
        return None
    m = re.match(r"^(date|merged|tag|release|exists|gone)\s*:\s*(.+)$", raw, re.I)
    if not m:
        return {"type": "manual", "raw": raw, "text": raw}
    kind, value = m.group(1).lower(), m.group(2).strip().strip("`")
    cond = {"type": kind, "value": value, "raw": raw}
    if kind == "date":
        try:
            datetime.date.fromisoformat(value)
        except ValueError:
            return {"type": "manual", "raw": raw, "text": raw}
        cond["text"] = "%s" % value
    elif kind == "merged":
        cond["text"] = "branch `%s` is merged into %s" % (value, main_branch(root) if root else "main")
        if root:
            cond["main_at_start"] = git(root, "rev-parse", main_branch(root))
            cond["tip"] = git(root, "rev-parse", "--verify", "-q", value)
    elif kind == "tag":
        cond["text"] = "tag `%s` exists" % value
    elif kind == "release":
        cond["text"] = "version %s is released" % value
    elif kind == "exists":
        cond["text"] = "`%s` exists" % value
    elif kind == "gone":
        cond["text"] = "`%s` is gone" % value
    return cond


def main_branch(root):
    ref = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if ref:
        return ref
    for name in ("main", "master", "trunk", "develop"):
        if git(root, "rev-parse", "--verify", "-q", "refs/heads/" + name):
            return name
    return "HEAD"


def _is_ancestor(root, a, b):
    if not a or not b:
        return False
    return git(root, "merge-base", "--is-ancestor", a, b) is not None


def _version_tuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def _project_version(root):
    pj = os.path.join(root, "package.json")
    if os.path.exists(pj):
        try:
            with open(pj, encoding="utf-8") as fh:
                return json.load(fh).get("version")
        except (OSError, ValueError):
            pass
    pp = os.path.join(root, "pyproject.toml")
    if os.path.exists(pp):
        with open(pp, encoding="utf-8") as fh:
            m = re.search(r'^version\s*=\s*"([^"]+)"', fh.read(), re.M)
            if m:
                return m.group(1)
    return None


def _tag_exists(root, name):
    for t in (name, "v" + name if not name.startswith("v") else name[1:]):
        if git(root, "rev-parse", "--verify", "-q", "refs/tags/" + t):
            return t
    return None


def check(cond, root):
    """Returns (met, detail). met is True, False, or None when it can't be checked by itself."""
    if not cond:
        return False, None
    kind = cond.get("type")
    value = cond.get("value", "")
    if kind == "date":
        met = datetime.date.today() >= datetime.date.fromisoformat(value)
        return met, "the date %s has come" % value if met else None
    if kind == "tag":
        t = _tag_exists(root, value)
        return (True, "tag `%s` now exists" % t) if t else (False, None)
    if kind == "release":
        t = _tag_exists(root, value)
        if t:
            return True, "tag `%s` now exists" % t
        v = _project_version(root)
        if v and _version_tuple(v) >= _version_tuple(value):
            return True, "the project version is now %s" % v
        return False, None
    if kind == "exists":
        met = bool(_glob_any(root, value))
        return met, "`%s` now exists" % value if met else None
    if kind == "gone":
        met = not _glob_any(root, value)
        return met, "`%s` is gone" % value if met else None
    if kind == "merged":
        main = main_branch(root)
        tip = git(root, "rev-parse", "--verify", "-q", value) or cond.get("tip")
        if tip and tip != cond.get("tip"):
            cond["tip"] = tip  # remember the latest tip, in case the branch is deleted after merging
        if not tip:
            return None, None
        merged_now = _is_ancestor(root, tip, main)
        merged_before = _is_ancestor(root, tip, cond.get("main_at_start"))
        if merged_now and not merged_before:
            return True, "branch `%s` is merged into %s" % (value, main)
        return False, None
    return None, None


def _glob_any(root, pattern):
    import glob
    return [m for m in glob.glob(os.path.join(root, pattern), recursive=True) if os.path.exists(m)]
