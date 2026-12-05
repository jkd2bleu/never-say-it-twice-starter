"""Short-lived state for one Claude session: failed commands, rules already shown.

Kept in .claude/never-say-it-twice/state/<session>.json (git-ignored), and deleted
after two days. Command errors are masked for secrets and cut short before they are kept.
"""
import json
import os
import re
import time

from .store import STORE_DIR

MAX_AGE = 2 * 24 * 3600
USAGE_FILE = "usage.json"
# A rule that never came up in this many sessions and days is proposed for retirement.
IDLE_SESSIONS = int(os.environ.get("NSIT_IDLE_SESSIONS", "15"))
IDLE_DAYS = int(os.environ.get("NSIT_IDLE_DAYS", "14"))


def state_dir(root):
    return os.path.join(root, STORE_DIR, "state")


def ensure_ignored(root):
    """The state folder never goes into git."""
    path = os.path.join(root, STORE_DIR, ".gitignore")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write("# Per-session scratch state of never-say-it-twice\nstate/\n")


def cleanup(root):
    d = state_dir(root)
    if not os.path.isdir(d):
        return
    now = time.time()
    for name in os.listdir(d):
        if name == USAGE_FILE:
            continue
        p = os.path.join(d, name)
        try:
            if now - os.path.getmtime(p) > MAX_AGE:
                os.remove(p)
        except OSError:
            pass


class Session(object):
    def __init__(self, root, session_id):
        self.root = root
        sid = re.sub(r"[^A-Za-z0-9_-]", "", session_id or "default")[:80] or "default"
        self.path = os.path.join(state_dir(root), sid + ".json")
        self.data = {"failures": [], "shown": [], "lessons_recorded": 0, "stop_nudged": False,
                     "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        if os.path.exists(self.path):
            try:
                with open(self.path) as fh:
                    self.data.update(json.load(fh))
            except (OSError, ValueError):
                pass

    def save(self):
        ensure_ignored(self.root)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as fh:
            json.dump(self.data, fh, indent=1)

    def not_shown(self, ids):
        new = [i for i in ids if i not in self.data["shown"]]
        self.data["shown"] += new
        return new


class Usage(object):
    """How often each rule came up: shown for a file or a task, blocked an action, or matched what was being done.

    Kept per machine in state/usage.json (git-ignored, never cleaned up): sessions seen, and per rule the
    number of times it came up, when last, and the session count when tracking started.
    """

    def __init__(self, root):
        self.root = root
        self.path = os.path.join(state_dir(root), USAGE_FILE)
        self.data = {"sessions": 0, "rules": {}}
        if os.path.exists(self.path):
            try:
                with open(self.path) as fh:
                    self.data.update(json.load(fh))
            except (OSError, ValueError):
                pass

    def save(self):
        ensure_ignored(self.root)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as fh:
            json.dump(self.data, fh, indent=1)

    def _entry(self, rule_id):
        return self.data["rules"].setdefault(rule_id, {"seen": 0, "last": None, "from_session": self.data["sessions"],
                                                       "from_day": time.strftime("%Y-%m-%d")})

    def new_session(self, active_ids):
        self.data["sessions"] += 1
        for rid in active_ids:
            self._entry(rid)

    def seen(self, rule_ids):
        for rid in rule_ids:
            e = self._entry(rid)
            e["seen"] += 1
            e["last"] = time.strftime("%Y-%m-%d")

    def idle(self, rules, sessions=None, days=None):
        """Active rules that never came up since tracking started, after enough sessions and days."""
        sessions = IDLE_SESSIONS if sessions is None else sessions
        days = IDLE_DAYS if days is None else days
        out = []
        today = time.time()
        for r in rules:
            e = self.data["rules"].get(r["id"])
            if not e or e["seen"]:
                continue
            n = self.data["sessions"] - e["from_session"]
            try:
                age = (today - time.mktime(time.strptime(e["from_day"], "%Y-%m-%d"))) / 86400.0
            except (ValueError, TypeError):
                age = 0
            if n >= sessions and age >= days:
                out.append((r, n))
        return out
