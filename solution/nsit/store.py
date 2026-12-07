"""The rule store: one JSON file per project, the single source of truth.

`.claude/never-say-it-twice/rules.json` holds every rule, active and retired, with
where it came from. The Markdown that Claude reads (CLAUDE.md and .claude/rules/)
is generated from it by render.py, so a rule is written once and replaced in place.
"""
import datetime
import difflib
import json
import os
import re
import subprocess
import tempfile
import time

STORE_DIR = os.path.join(".claude", "never-say-it-twice")
STORE_FILE = os.path.join(STORE_DIR, "rules.json")
SIMILAR = 0.86  # text similarity above which a new rule is treated as the same rule


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def today():
    return datetime.date.today().isoformat()


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip()


def project_root(start=None):
    """The project the rules belong to: Claude's project dir, else the git top level, else cwd."""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return os.path.realpath(env)
    start = start or os.getcwd()
    top = git(start, "rev-parse", "--show-toplevel")
    return os.path.realpath(top or start)


def person(root):
    """Who said it: the git user name of the person working, else 'the user'."""
    name = git(root, "config", "user.name")
    return name or "the user"


def normalize(text):
    text = (text or "").lower()
    text = re.sub(r"[`*_\"'.,;:!?()\[\]]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def similarity(a, b):
    return difflib.SequenceMatcher(None, normalize(a), normalize(b)).ratio()


class Store(object):
    def __init__(self, root):
        self.root = root
        self.path = os.path.join(root, STORE_FILE)
        self.data = {"version": 1, "next_id": 1, "rules": [], "events": []}
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            self.data.update(loaded)
            self.data.setdefault("events", [])

    # ---------------------------------------------------------------- access
    @property
    def rules(self):
        return self.data["rules"]

    def active(self):
        return [r for r in self.rules if r.get("status") == "active"]

    def get(self, rule_id):
        rule_id = rule_id.strip()
        if not rule_id.startswith("r"):
            rule_id = "r" + rule_id
        for r in self.rules:
            if r["id"] == rule_id:
                return r
        return None

    # ---------------------------------------------------------------- changes
    def _new_id(self):
        n = self.data["next_id"]
        self.data["next_id"] = n + 1
        return "r%d" % n

    def find_same(self, rule):
        """An active rule this one updates: same topic and scope, or nearly the same words."""
        for r in self.active():
            if rule.get("topic") and r.get("topic") == rule.get("topic") and \
                    sorted(r.get("paths") or []) == sorted(rule.get("paths") or []):
                return r
        best, best_score = None, 0.0
        for r in self.active():
            score = similarity(r["text"], rule["text"])
            if score > best_score:
                best, best_score = r, score
        if best is not None and best_score >= SIMILAR:
            return best
        return None

    def add(self, rule, replaces=None):
        """Add a rule. Returns (rule, action, old) with action in added/updated/replaced/unchanged."""
        old = self.get(replaces) if replaces else self.find_same(rule)
        if old is not None and old.get("status") != "active":
            old = None if not replaces else old
        stamp = now_iso()
        clear_scope = bool(rule.pop("_clear_scope", False))
        by_given = bool(rule.pop("_by_given", False))
        if old is not None:
            if normalize(old["text"]) == normalize(rule["text"]):
                if clear_scope:
                    old["paths"], old["when"] = [], None
                if replaces and by_given and rule["source"]["by"] != old["source"].get("by"):
                    # A corrected source: who decided, and who passed it on (if someone else decided).
                    old["source"]["by"] = rule["source"]["by"]
                    if rule["source"].get("reported_by"):
                        old["source"]["reported_by"] = rule["source"]["reported_by"]
                    else:
                        old["source"].pop("reported_by", None)
                # Same rule said again, or only its reason/scope improved: keep one rule and one id.
                note = re.search(r"\(earlier reason, from (r\d+): (.*)\)\s*$", old.get("why") or "", re.S)
                for key in ("why", "paths", "when", "until", "enforce", "topic"):
                    if rule.get(key):
                        old[key] = rule[key]
                if note and rule.get("why") and "(earlier reason" not in rule["why"] \
                        and not _covers(rule["why"], note.group(2)):
                    # A better reason for the change must not drop the reason the rule started with.
                    old["why"] = "%s (earlier reason, from %s: %s)" % (
                        rule["why"].strip().rstrip("."), note.group(1), note.group(2).rstrip("."))
                if replaces:
                    old.setdefault("history", []).append({"on": stamp, "by": rule["source"]["by"],
                                                          "change": "reason or scope updated"})
                else:
                    old.setdefault("confirmations", []).append({"by": rule["source"]["by"], "on": stamp[:10]})
                old["updated"] = stamp
                return old, ("updated" if replaces else "unchanged"), None
            for key in ("why", "paths", "when", "topic", "enforce"):
                if clear_scope and key in ("paths", "when"):
                    continue
                if not rule.get(key) and old.get(key):
                    rule[key] = old[key]
            earlier = _EARLIER.sub("", old.get("why") or "").strip()
            first = re.search(r"\(earlier reason, from (r\d+): (.*)\)\s*$", old.get("why") or "", re.S)
            if first and rule.get("why") and not _covers(rule["why"] + " " + earlier, first.group(2)):
                # The rule changed twice: keep the reason it started with, not only the last change's.
                rule["why"] = "%s (earlier reason, from %s: %s)" % (
                    _EARLIER.sub("", rule["why"]).strip().rstrip("."), first.group(1), first.group(2).rstrip("."))
            elif earlier and rule.get("why") and not _covers(rule["why"], earlier):
                # Keep the reason the rule existed in the first place; the new one explains the change.
                rule["why"] = "%s (earlier reason, from %s: %s)" % (
                    _EARLIER.sub("", rule["why"]).strip().rstrip("."), old["id"], earlier.rstrip("."))
            old["status"] = "retired"
            old["retired"] = {"on": stamp, "reason": "replaced by a newer rule", "by": rule["source"]["by"]}
            rule["id"] = self._new_id()
            old["replaced_by"] = rule["id"]
            rule["replaces"] = old["id"]
            rule["created"] = rule["updated"] = stamp
            rule["status"] = "active"
            self.rules.append(rule)
            return rule, "replaced", old
        rule["id"] = self._new_id()
        rule["created"] = rule["updated"] = stamp
        rule["status"] = "active"
        self.rules.append(rule)
        return rule, "added", None

    def retire(self, rule, reason, by="never-say-it-twice"):
        rule["status"] = "retired"
        rule["retired"] = {"on": now_iso(), "reason": reason, "by": by}
        rule["updated"] = rule["retired"]["on"]

    def log(self, kind, **fields):
        """Short history of what the plugin did (kept to the last 200 events)."""
        ev = {"on": now_iso(), "kind": kind}
        ev.update(fields)
        self.data["events"] = (self.data["events"] + [ev])[-200:]

    def save(self):
        for r in self.rules:
            r["applies"] = applies(r)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".rules.")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:  # same bytes on every OS (shared in git)
            json.dump(self.data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        for attempt in range(10):
            try:
                os.replace(tmp, self.path)
                break
            except PermissionError:  # Windows: another hook has the file open for a moment
                if attempt == 9:
                    raise
                time.sleep(0.05)


_EARLIER = re.compile(r"\s*\(earlier reason, from r\d+:.*\)\s*$", re.S)


def _covers(new_why, old_why):
    """Does the new reason already say what the old one said (most of its words, or nearly the same text)?"""
    words = lambda t: set(re.findall(r"[a-z0-9]{4,}", (t or "").lower()))
    old_w = words(old_why)
    if not old_w:
        return True
    return similarity(new_why, old_why) >= 0.6 or len(old_w & words(new_why)) / float(len(old_w)) >= 0.6


def applies(rule):
    """Where a rule applies, in words (kept in the store so every record states it)."""
    if rule.get("paths"):
        return "files matching " + ", ".join(rule["paths"])
    if rule.get("when"):
        return "when " + rule["when"]
    return "whole project"


def make_rule(text, why=None, by=None, kind="user", quote=None, paths=None, when=None,
              until=None, topic=None, enforce=None, session=None):
    rule = {
        "text": text.strip(),
        "why": (why or "").strip() or None,
        "source": {"kind": kind, "by": by, "on": today()},
        "paths": paths or [],
        "when": (when or "").strip() or None,
        "until": until,
        "topic": (topic or "").strip().lower() or None,
        "enforce": enforce,
    }
    if quote:
        rule["source"]["quote"] = quote.strip()[:240]
    if session:
        rule["source"]["session"] = session
    return rule
