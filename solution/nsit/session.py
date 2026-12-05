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


def state_dir(root):
    return os.path.join(root, STORE_DIR, "state")


def ensure_ignored(root):
    """The state folder never goes into git."""
    path = os.path.join(root, STORE_DIR, ".gitignore")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("# Per-session scratch state of never-say-it-twice\nstate/\n")


def cleanup(root):
    d = state_dir(root)
    if not os.path.isdir(d):
        return
    now = time.time()
    for name in os.listdir(d):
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
                with open(self.path, encoding="utf-8") as fh:
                    self.data.update(json.load(fh))
            except (OSError, ValueError):
                pass

    def save(self):
        """Best effort: scratch state must never stop a hook from answering (read-only checkout, full disk...)."""
        try:
            ensure_ignored(self.root)
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(self.data, fh, indent=1)
        except OSError:
            pass

    def not_shown(self, ids):
        new = [i for i in ids if i not in self.data["shown"]]
        self.data["shown"] += new
        return new

