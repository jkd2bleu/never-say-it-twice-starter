"""Remove secrets from any text before the plugin keeps it.

Anything the plugin writes between sessions passes through `redact()` first:
known key formats, `KEY=value` assignments with secret-looking names, credentials
in URLs, bearer tokens, long high-entropy strings, and the literal values found in
the project's `.env` files and in secret-looking environment variables.
"""
import math
import os
import re

MASK = "[redacted]"

_TOKEN_PATTERNS = [
    r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}",
    r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}",
    r"glpat-[A-Za-z0-9_-]{20,}",
    r"npm_[A-Za-z0-9]{30,}",
    r"AKIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_-]{35}",
    r"xox[abprs]-[A-Za-z0-9-]{10,}",
    r"(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{16,}",
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
]
_TOKEN_RE = re.compile("|".join("(?:%s)" % p for p in _TOKEN_PATTERNS))
_URL_CREDS_RE = re.compile(r"([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@", re.I)
_BEARER_RE = re.compile(r"(\b[Bb]earer\s+)[A-Za-z0-9._~+/=-]{12,}")
_SECRET_NAME = r"[A-Za-z0-9_.-]*(?:secret|token|passw(?:or)?d|pwd|api[_-]?key|access[_-]?key|private[_-]?key|credential|auth[_-]?key|client[_-]?secret|dsn)[A-Za-z0-9_.-]*"
_ASSIGN_RE = re.compile(
    r"(?i)(\b%s\b\s*(?:=|:|\bis\b)\s*)(['\"]?)([^\s'\"`]{4,})\2" % _SECRET_NAME
)
_LONG_RE = re.compile(r"[A-Za-z0-9+/_-]{32,}={0,2}")
_HEX_RE = re.compile(r"^[0-9a-f]{7,64}$", re.I)
_SECRET_ENV_NAME = re.compile(r"(?i)(secret|token|passw|api_?key|access_?key|private|credential|auth)")
_SKIP_DIRS = {".git", "node_modules", "vendor", ".venv", "venv", "dist", "build", "__pycache__"}


def _entropy(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = float(len(s))
    return -sum(c / n * math.log(c / n, 2) for c in counts.values())


def _looks_random(s):
    if _HEX_RE.match(s):  # git hashes and checksums are fine to keep
        return False
    if "/" in s and not re.search(r"[0-9]", s):  # long paths
        return False
    has_digit = re.search(r"[0-9]", s) is not None
    has_alpha = re.search(r"[A-Za-z]", s) is not None
    return has_digit and has_alpha and _entropy(s) >= 3.8


def env_file_values(root):
    """Literal values from the project's .env files (never the .example ones)."""
    values = set()
    if not root or not os.path.isdir(root):
        return values
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        if dirpath[len(root):].count(os.sep) > 3:
            dirnames[:] = []
        for name in filenames:
            if not (name == ".env" or name.startswith(".env.") or name.endswith(".env")):
                continue
            if re.search(r"\.(example|sample|template|dist)$", name):
                continue
            try:
                with open(os.path.join(dirpath, name), "r", errors="ignore", encoding="utf-8") as fh:
                    for line in fh:
                        m = re.match(r"\s*(?:export\s+)?[A-Za-z_][A-Za-z0-9_.]*\s*=\s*(.*)$", line)
                        if not m:
                            continue
                        val = m.group(1).strip().strip("'\"")
                        if len(val) >= 6:
                            values.add(val)
            except OSError:
                continue
    return values


def env_var_values():
    vals = set()
    for k, v in os.environ.items():
        if _SECRET_ENV_NAME.search(k) and v and len(v) >= 8:
            vals.add(v)
    return vals


class Redactor(object):
    def __init__(self, root=None):
        literals = env_file_values(root) | env_var_values()
        # Longest first so a value that contains another is masked whole.
        self.literals = sorted(literals, key=len, reverse=True)

    def __call__(self, text):
        if not text:
            return text
        out = text
        for val in self.literals:
            if val in out:
                out = out.replace(val, MASK)
        out = _TOKEN_RE.sub(MASK, out)
        out = _URL_CREDS_RE.sub(lambda m: m.group(1) + MASK + "@", out)
        out = _BEARER_RE.sub(lambda m: m.group(1) + MASK, out)
        out = _ASSIGN_RE.sub(lambda m: m.group(1) + m.group(2) + MASK + m.group(2), out)
        out = _LONG_RE.sub(lambda m: MASK if _looks_random(m.group(0)) else m.group(0), out)
        return out


def redact(text, root=None):
    return Redactor(root)(text)
