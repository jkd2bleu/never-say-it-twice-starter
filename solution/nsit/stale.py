"""Notice instructions that went stale because the code moved.

Looks at the plugin's own rules and at every other line of CLAUDE.md files and
.claude/rules/*.md, and checks what they name against the repo:
  - paths in backticks (or a rule's `paths:` scope) that match no file any more
  - package scripts (`npm run x`, `pnpm x`, `yarn x`, `bun run x`) missing from package.json
  - make targets, just recipes, tox environments (`tox -e x`), nox sessions (`nox -s x`)
  - the project's own Python modules in `python -m pkg.mod`
  - paths given to commands (`pytest tests/test_x.py::test_y`, `--cov=src/pkg`)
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
_JUST_RE = re.compile(r"\bjust\s+([A-Za-z0-9_-]+)")
_TOX_RE = re.compile(r"\btox\b[^`\n]*?\s-e\s*([A-Za-z0-9_.,{}-]+)")
_NOX_RE = re.compile(r"\bnox\b[^`\n]*?\s-s\s*([A-Za-z0-9_.-]+)")
_PYMOD_RE = re.compile(r"\bpython[0-9.]*\s+-m\s+([A-Za-z_][A-Za-z0-9_.]*)")
_EXTS = set("py pyi js ts tsx jsx mjs cjs json yml yaml toml md rst txt cfg ini sh go rs java kt rb php cs sql html "
            "css scss vue svelte lock proto graphql c h cpp hpp swift ipynb".split())


def _brace_expand(s):
    m = re.search(r"\{([^{}]*)\}", s)
    if not m:
        return [s]
    out = []
    for part in m.group(1).split(","):
        out += _brace_expand(s[:m.start()] + part.strip() + s[m.end():])
    return out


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
                rel = os.path.relpath(dirpath, self.root).replace(os.sep, "/")
                for d in dirnames:
                    out.append(os.path.normpath(os.path.join(rel, d)).replace(os.sep, "/") + "/")
                for f in filenames:
                    out.append(os.path.normpath(os.path.join(rel, f)).replace(os.sep, "/"))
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
                    with open(pj, encoding="utf-8") as fh:
                        for name in (json.load(fh).get("scripts") or {}):
                            self._scripts.setdefault(name, os.path.relpath(pj, self.root).replace(os.sep, "/"))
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
                with open(mk, errors="ignore", encoding="utf-8") as fh:
                    for line in fh:
                        m = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
                        if m:
                            self._targets.add(m.group(1))
        return self._targets

    def just_recipes(self):
        for name in ("justfile", "Justfile", ".justfile"):
            path = os.path.join(self.root, name)
            if os.path.exists(path):
                out = set()
                with open(path, errors="ignore", encoding="utf-8") as fh:
                    for line in fh:
                        m = re.match(r"^@?([A-Za-z0-9_-]+)(\s+[^:=]*)?:(?!=)", line)
                        if m:
                            out.add(m.group(1))
                return out
        return None

    def tox_envs(self):
        """(env names, factors) from tox.ini or pyproject's legacy_tox_ini, or None without tox config."""
        text = None
        for name in ("tox.ini",):
            path = os.path.join(self.root, name)
            if os.path.exists(path):
                with open(path, errors="ignore", encoding="utf-8") as fh:
                    text = fh.read()
        if text is None:
            pp = os.path.join(self.root, "pyproject.toml")
            if os.path.exists(pp):
                with open(pp, errors="ignore", encoding="utf-8") as fh:
                    t = fh.read()
                if "[tool.tox" in t:
                    text = t
        if text is None:
            return None
        names = set(re.findall(r"^\[testenv:([^\]]+)\]", text, re.M))
        names |= set(re.findall(r"^\[tool\.tox\.env\.([^\]]+)\]", text, re.M))
        m = re.search(r"^\s*env_?list\s*=\s*(.+?)(?=^\S|\Z)", text, re.M | re.S)
        if m:
            for item in re.split(r"[,\n]+(?![^{]*\})", m.group(1)):
                item = item.strip().strip('"\'[]')
                if item:
                    names |= set(_brace_expand(item))
        factors = set()
        for n in names:
            factors |= set(n.split("-"))
        return names, factors

    def nox_sessions(self):
        path = os.path.join(self.root, "noxfile.py")
        if not os.path.exists(path):
            return None
        with open(path, errors="ignore", encoding="utf-8") as fh:
            text = fh.read()
        out = set(re.findall(r"@nox\.session[^\n]*\n(?:@[^\n]*\n)*def\s+([A-Za-z0-9_]+)", text))
        out |= set(re.findall(r"@nox\.session\([^)]*name\s*=\s*['\"]([^'\"]+)", text))
        return out

    def python_module(self, mod):
        """None when the module is not the project's own (stdlib, installed); else True/False for existence."""
        parts = mod.split(".")
        for base in ("", "src"):
            top = os.path.join(self.root, base, parts[0])
            if os.path.isdir(top) or os.path.exists(top + ".py"):
                path = os.path.join(self.root, base, *parts)
                return os.path.isdir(path) or os.path.exists(path + ".py")
        return None

    def python_modules(self):
        out = []
        for f in self.files():
            if f.endswith(".py") and not f.startswith(("tests/", "test/", "docs/")):
                m = f[:-3].replace("/", ".")
                if m.startswith("src."):
                    m = m[4:]
                out.append(m[:-9] if m.endswith(".__init__") else m)
        return out

    def first_dir_exists(self, p):
        first = p.lstrip("./").split("/")[0]
        return bool(first) and os.path.isdir(os.path.join(self.root, first))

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
        if not hits:
            # Renamed in place (session.py -> sessions.py): a close name in the same folder.
            parent = p.rstrip("/").rsplit("/", 1)[0] + "/" if "/" in p.rstrip("/") else ""
            siblings = [f for f in self.files() if f.startswith(parent) and "/" not in f[len(parent):].rstrip("/")]
            hits = difflib.get_close_matches(p.rstrip("/") + ("/" if want_dir else ""), siblings, n=2, cutoff=0.85)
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


def _worth_checking(token, repo):
    """A slash word is checked as a path only if it is clearly about this repo (branch names, owner/repo stay out)."""
    t = token.rstrip("/")
    ext = t.rsplit(".", 1)[-1].lower() if "." in t.split("/")[-1] else ""
    return token.startswith("./") or ext in _EXTS or ("/" in t and repo.first_dir_exists(t))


def _missing_path(token, repo):
    if not repo.path_exists(token):
        moved = repo.moved_to(token)
        return ("`%s` does not exist any more" % token,
                ("it may have moved to %s" % ", ".join("`%s`" % x for x in moved)) if moved else None)
    return None


def command_problems(code, repo, seen, strict=True):
    """Problems in one command-ish text (an instruction's code span, or a message).

    strict=False (messages) only checks `make`/`just` when the text is a code span, so "make sure" is not a target.
    """
    problems = []
    tox = repo.tox_envs()
    for m in _TOX_RE.finditer(code):
        for env in _brace_expand(m.group(1)):
            for e in env.split(","):
                e = e.strip()
                if not e or e in seen or tox is None:
                    continue
                seen.add(e)
                names, factors = tox
                ok = e in names or all(f in factors or re.match(r"^py\d*$", f) for f in e.split("-"))
                if not ok:
                    near = difflib.get_close_matches(e, sorted(names), n=1, cutoff=0.5)
                    problems.append(("`tox -e %s`: tox has no `%s` environment" % (e, e),
                                     ("now probably `tox -e %s`" % near[0]) if near else None))
    sessions = repo.nox_sessions()
    for m in _NOX_RE.finditer(code):
        sname = m.group(1)
        if sessions is not None and sname not in sessions and sname not in seen:
            seen.add(sname)
            near = difflib.get_close_matches(sname, sorted(sessions), n=1, cutoff=0.5)
            problems.append(("`nox -s %s`: noxfile.py has no `%s` session" % (sname, sname),
                             ("now probably `nox -s %s`" % near[0]) if near else None))
    for m in _PYMOD_RE.finditer(code):
        mod = m.group(1).rstrip(".")
        if mod in seen:
            continue
        seen.add(mod)
        if repo.python_module(mod) is False:
            near = difflib.get_close_matches(mod, repo.python_modules(), n=1, cutoff=0.6)
            problems.append(("`python -m %s`: the module `%s` does not exist any more" % (mod, mod),
                             ("now probably `python -m %s`" % near[0]) if near else None))
    if strict:
        recipes = repo.just_recipes()
        for m in _JUST_RE.finditer(code):
            rname = m.group(1)
            if recipes is not None and rname not in recipes and rname not in seen:
                seen.add(rname)
                near = difflib.get_close_matches(rname, sorted(recipes), n=1, cutoff=0.5)
                problems.append(("`just %s`: the justfile has no `%s` recipe" % (rname, rname),
                                 ("now probably `just %s`" % near[0]) if near else None))
    # Paths given to a command: `pytest tests/test_x.py::test_y`, `--cov=src/pkg`, `ruff check src/`.
    if " " in code.strip():
        for word in code.split():
            word = word.strip("'\"(),;")
            if word.startswith("-"):
                if "=" not in word:
                    continue
                word = word.split("=", 1)[1]
            word = word.split("::")[0]
            if word in seen or not _is_path(word) or not _worth_checking(word, repo):
                continue
            seen.add(word)
            found = _missing_path(word, repo)
            if found:
                problems.append(found)
    return problems


def check_text(text, repo):
    """Problems in one instruction text. Returns a list of (problem, suggestion)."""
    problems = []
    seen = set()
    for code in _CODE_RE.findall(text or ""):
        problems += command_problems(code, repo, seen)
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
        if _is_path(code) and code not in seen and _worth_checking(code, repo):
            seen.add(code)
            found = _missing_path(code, repo)
            if found:
                problems.append(found)
    return problems


_RUN_RE = re.compile(r"\b(npm|pnpm|yarn|bun)\s+run\s+([A-Za-z0-9:._-]+)")


def prompt_problems(text, root):
    """Commands named in a message that don't exist in this repo: (said, problem, hint) tuples."""
    repo = Repo(root)
    out = []
    seen = set()
    for problem, hint in command_problems(text or "", repo, seen, strict=False):
        if "does not exist any more" in problem and "python -m" not in problem:
            continue  # paths in a message are often new files the person wants
        out.append((problem, hint))
    for code in _CODE_RE.findall(text or ""):
        for problem, hint in check_text("`%s`" % code, repo):
            if "does not exist any more" in problem and "python -m" not in problem:
                continue
            if (problem, hint) not in out:
                out.append((problem, hint))
    return out + [("`%s`: package.json has no `%s` script (it has: %s)" % (said, script, ", ".join(scripts)),
                   ("probably `%s`" % guess) if guess else None)
                  for said, script, guess, scripts in _prompt_scripts(text, repo)]


def _prompt_scripts(text, repo):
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
            with open(path, errors="ignore", encoding="utf-8") as fh:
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
                out.append({"rule": None, "where": "%s:%d" % (os.path.relpath(path, root).replace(os.sep, "/"), i),
                            "problem": problem, "hint": hint, "line": line.strip()})
    return out


def handwritten_lines(root, files=None):
    """(where, text) for each instruction line written by hand (outside the plugin's own section and files)."""
    out = []
    for path in (files if files is not None else instruction_files(root)):
        try:
            with open(path, errors="ignore", encoding="utf-8") as fh:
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
            out.append(("%s:%d" % (os.path.relpath(path, root).replace(os.sep, "/"), i), text))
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
