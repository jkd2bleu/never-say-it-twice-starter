"""Notice instructions that went stale because the code moved.

Looks at the plugin's own rules and at every other line of CLAUDE.md files and
.claude/rules/*.md, and checks what they name against the repo:
  - paths in backticks (or a rule's `paths:` scope) that match no file any more
  - package scripts (`npm run x`, `pnpm x`, `yarn x`, `bun run x`) missing from package.json
  - make targets (`make x`) missing from the Makefile
For each one it suggests what it probably became (a file with the same name elsewhere,
a script with a close name).
"""
import difflib
import glob
import json
import os
import re

from .render import START, END, PREFIX, RULES_DIR

SKIP_DIRS = {".git", "node_modules", "vendor", ".venv", "venv", "dist", "build", "__pycache__",
             ".next", ".nuxt", "target", "coverage", ".cache", ".idea", ".vscode"}
PM_BUILTINS = {"install", "i", "add", "remove", "rm", "uninstall", "update", "up", "upgrade", "init",
               "create", "dlx", "exec", "x", "run", "ci", "link", "unlink", "publish", "pack", "audit",
               "outdated", "list", "ls", "why", "info", "view", "config", "set", "get", "login", "logout",
               "cache", "store", "prune", "dedupe", "help", "version", "--version", "-v", "global",
               "workspace", "workspaces", "test", "start", "stop", "restart", "import", "rebuild", "env",
               "fund", "doctor", "patch", "node"}
_CODE_RE = re.compile(r"`([^`\n]+)`")
_SCRIPT_RE = re.compile(r"\b(npm|pnpm|yarn|bun)\s+(?:run\s+)?([A-Za-z0-9:._-]+)")
_MAKE_RE = re.compile(r"\bmake\s+([A-Za-z0-9_.-]+)")
_PATHISH_RE = re.compile(r"^(\.{0,2}/)?[A-Za-z0-9_.@*\[\]{}-]+(/[A-Za-z0-9_.@*\[\]{}-]*)+/?$|^[A-Za-z0-9_-]+\.[A-Za-z0-9]{1,6}$")
_URLISH_RE = re.compile(r"^[a-z]+://|^@[\w-]+/[\w-]+$|^\d+/\d+")


class Repo(object):
    """Cached facts about the repo for one check."""

    def __init__(self, root):
        self.root = root
        self._files = None
        self._scripts = None
        self._targets = None

    def files(self):
        if self._files is None:
            out = []
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                rel = os.path.relpath(dirpath, self.root)
                for d in dirnames:
                    out.append(os.path.normpath(os.path.join(rel, d)) + "/")
                for f in filenames:
                    out.append(os.path.normpath(os.path.join(rel, f)))
                if len(out) > 50000:
                    break
            self._files = out
        return self._files

    def scripts(self):
        if self._scripts is None:
            self._scripts = {}
            for pj in [os.path.join(self.root, "package.json")] + glob.glob(os.path.join(self.root, "*", "package.json")) \
                    + glob.glob(os.path.join(self.root, "*", "*", "package.json")):
                if "node_modules" in pj:
                    continue
                try:
                    with open(pj) as fh:
                        for name in (json.load(fh).get("scripts") or {}):
                            self._scripts.setdefault(name, os.path.relpath(pj, self.root))
                except (OSError, ValueError, AttributeError):
                    continue
        return self._scripts

    def has_package_json(self):
        return os.path.exists(os.path.join(self.root, "package.json"))

    def targets(self):
        if self._targets is None:
            self._targets = None
            mk = os.path.join(self.root, "Makefile")
            if os.path.exists(mk):
                self._targets = set()
                with open(mk, errors="ignore") as fh:
                    for line in fh:
                        m = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
                        if m:
                            self._targets.add(m.group(1))
        return self._targets

    def path_exists(self, p):
        p = p.strip().rstrip("/") if p.strip() not in ("/", "./") else p
        if p.startswith("./"):
            p = p[2:]
        if not p or p.startswith(("/", "~", "$")):
            return True  # absolute or home paths are not about this repo
        if any(ch in p for ch in "*?[{"):
            pat = p.replace("{", "[").replace("}", "]") if "," not in p else p.split("{")[0] + "*"
            return any(os.path.exists(m) for m in glob.glob(os.path.join(self.root, pat), recursive=True))
        return os.path.exists(os.path.join(self.root, p))

    def moved_to(self, p):
        """Where a missing path probably went: files or folders with the same name."""
        name = p.rstrip("/").split("/")[-1]
        name = re.sub(r"\*+.*$", "", name)
        if not name or "*" in p.split("/")[-1] and not name:
            return []
        want_dir = p.endswith("/") or "*" in p or "." not in name
        hits = []
        for f in self.files():
            base = f.rstrip("/").split("/")[-1]
            if base == name and (f.endswith("/") == want_dir or not want_dir):
                hits.append(f)
        return hits[:3]


def _is_path(token):
    t = token.strip()
    if " " in t or len(t) > 200 or _URLISH_RE.search(t):
        return False
    if re.match(r"^\d+(\.\d+)+$", t):  # version numbers
        return False
    if re.match(r"^[A-Za-z]+/[A-Za-z]+$", t) and not any(c in t for c in "._-"):
        # "and/or", "read/write": words with a slash, not paths
        return False
    return bool(_PATHISH_RE.match(t))


def check_text(text, repo):
    """Problems in one instruction text. Returns a list of (problem, suggestion)."""
    problems = []
    seen = set()
    for code in _CODE_RE.findall(text or ""):
        for m in _SCRIPT_RE.finditer(code):
            pm, script = m.group(1), m.group(2)
            explicit_run = " run " in " %s " % m.group(0)
            if script in seen or (not explicit_run and script in PM_BUILTINS) or script.startswith("-"):
                continue
            seen.add(script)
            if not repo.has_package_json() and not repo.scripts():
                continue
            if script not in repo.scripts():
                near = difflib.get_close_matches(script, list(repo.scripts()), n=2, cutoff=0.5)
                problems.append(("`%s` names script `%s`, which no package.json has any more" % (m.group(0), script),
                                 ("now probably `%s run %s`" % (pm, near[0])) if near else None))
        for m in _MAKE_RE.finditer(code):
            tg = m.group(1)
            targets = repo.targets()
            if targets is not None and tg not in targets and tg not in seen:
                seen.add(tg)
                near = difflib.get_close_matches(tg, sorted(targets), n=1, cutoff=0.5)
                problems.append(("`make %s`: the Makefile has no `%s` target any more" % (tg, tg),
                                 ("now probably `make %s`" % near[0]) if near else None))
        if _is_path(code) and code not in seen:
            seen.add(code)
            if not repo.path_exists(code):
                moved = repo.moved_to(code)
                problems.append(("`%s` does not exist any more" % code,
                                 ("it may have moved to %s" % ", ".join("`%s`" % x for x in moved)) if moved else None))
    return problems


_RUN_RE = re.compile(r"\b(npm|pnpm|yarn|bun)\s+run\s+([A-Za-z0-9:._-]+)")


def prompt_problems(text, root):
    """Package scripts named in a message (`npm run x`, or any `pnpm x` in backticks) that don't exist."""
    repo = Repo(root)
    if not repo.scripts():
        return []
    found = [(m.group(0), m.group(1), m.group(2)) for m in _RUN_RE.finditer(text or "")]
    for code in _CODE_RE.findall(text or ""):
        for m in _SCRIPT_RE.finditer(code):
            if m.group(2) not in PM_BUILTINS:
                found.append((m.group(0), m.group(1), m.group(2)))
    out, seen = [], set()
    for said, pm, script in found:
        if script in seen or script in repo.scripts():
            continue
        seen.add(script)
        near = difflib.get_close_matches(script, list(repo.scripts()), n=1, cutoff=0.4)
        if not near and script in ("dev", "serve", "server", "start:dev", "watch"):
            near = [s for s in ("start", "dev", "serve") if s in repo.scripts()][:1]
        out.append((said, script, ("%s run %s" % (pm, near[0])) if near else None, sorted(repo.scripts())))
    return out


def check_rules(store, repo):
    out = []
    for r in store.active():
        for problem, hint in check_text(r["text"] + " " + (r.get("why") or ""), repo):
            out.append({"rule": r["id"], "where": "rule %s" % r["id"], "problem": problem, "hint": hint})
        for p in r.get("paths") or []:
            if not repo.path_exists(p):
                moved = repo.moved_to(p)
                out.append({"rule": r["id"], "where": "rule %s" % r["id"],
                            "problem": "its scope `%s` matches no file any more" % p,
                            "hint": ("it may have moved to %s" % ", ".join("`%s`" % x for x in moved)) if moved else None})
    return out


def instruction_files(root):
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and (not d.startswith(".") or d == ".claude")]
        for f in filenames:
            if f in ("CLAUDE.md", "CLAUDE.local.md"):
                files.append(os.path.join(dirpath, f))
    for f in glob.glob(os.path.join(root, RULES_DIR, "**", "*.md"), recursive=True):
        if not os.path.basename(f).startswith(PREFIX):
            files.append(f)
    return files


def check_files(root, repo):
    """Lines in hand-written instructions (outside the plugin's own section) that name things that are gone."""
    out = []
    for path in instruction_files(root):
        try:
            with open(path, errors="ignore") as fh:
                lines = fh.read().split("\n")
        except OSError:
            continue
        inside = False
        in_fence = False
        for i, line in enumerate(lines, 1):
            if START in line:
                inside = True
            if END in line:
                inside = False
                continue
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            if inside or in_fence:
                continue
            for problem, hint in check_text(line, repo):
                out.append({"rule": None, "where": "%s:%d" % (os.path.relpath(path, root), i),
                            "problem": problem, "hint": hint, "line": line.strip()})
    return out


def handwritten_lines(root, files=None):
    """(where, text) for each instruction line written by hand (outside the plugin's own section and files)."""
    out = []
    for path in (files if files is not None else instruction_files(root)):
        try:
            with open(path, errors="ignore") as fh:
                lines = fh.read().split("\n")
        except OSError:
            continue
        inside = in_fence = False
        for i, line in enumerate(lines, 1):
            if START in line:
                inside = True
            if END in line:
                inside = False
                continue
            if line.strip().startswith("```"):
                in_fence = not in_fence
                continue
            text = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line).strip()
            if inside or in_fence or len(text) < 12 or text.startswith(("#", "<!--", "|", "---")):
                continue
            out.append(("%s:%d" % (os.path.relpath(path, root), i), text))
    return out


def check_duplicates(root):
    """Hand-written lines that say the same thing twice."""
    from .store import similarity
    lines = handwritten_lines(root)
    out, seen = [], set()
    for a in range(len(lines)):
        for b in range(a + 1, len(lines)):
            if b in seen:
                continue
            if similarity(lines[a][1], lines[b][1]) >= 0.8:
                seen.add(b)
                out.append({"rule": None, "where": lines[b][0],
                            "problem": "says the same as %s (\"%s\")" % (lines[a][0], lines[a][1][:80]),
                            "hint": "keep one line: merge them"})
    return out


def similar_handwritten(root, text, threshold=0.72):
    from .store import similarity
    return [(w, t) for w, t in handwritten_lines(root) if similarity(t, text) >= threshold]


def check_all(store):
    repo = Repo(store.root)
    return check_rules(store, repo) + check_files(store.root, repo) + check_duplicates(store.root)
