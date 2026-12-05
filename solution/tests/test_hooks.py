"""Tests for blocking, failure learning and scoped rules. Run: python3 -m unittest discover -s solution/tests"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nsit import hooks, paths  # noqa: E402
from nsit.store import Store  # noqa: E402
from test_nsit import Project  # noqa: E402


class HookProject(Project):
    sid = "s1"

    def hook(self, name, **data):
        data.setdefault("cwd", self.root)
        data.setdefault("session_id", self.sid)
        buf = io.StringIO()
        sys.stdin = io.StringIO(json.dumps(data))
        try:
            with redirect_stdout(buf):
                os.environ["NSIT_DEBUG"] = "1"
                hooks.main([name])
        finally:
            sys.stdin = sys.__stdin__
            os.environ.pop("NSIT_DEBUG", None)
        out = buf.getvalue()
        return json.loads(out) if out.strip() else {}

    def bash(self, command, **kw):
        return self.hook("pre-tool", tool_name="Bash", tool_input={"command": command}, **kw)


def decision(out):
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision")


def context(out):
    return (out.get("hookSpecificOutput") or {}).get("additionalContext") or ""


class PathTests(unittest.TestCase):
    def test_globs(self):
        self.assertTrue(paths.matches("src/api/**", "src/api/v1/users.ts"))
        self.assertTrue(paths.matches("src/api/", "src/api/x.ts"))
        self.assertTrue(paths.matches("*.sql", "db/migrations/001.sql"))
        self.assertTrue(paths.matches("src/{api,web}/**", "src/web/a.ts"))
        self.assertFalse(paths.matches("src/api/**", "src/apiary/x.ts"))
        self.assertFalse(paths.matches("src/*.ts", "src/a/b.ts"))


class BlockTests(HookProject):
    def test_pattern_blocks_from_the_first_break(self):
        self.nsit("add", "--text", "Use pnpm, not npm", "--why", "pnpm lockfile", "--watch-bash", r"^\s*npm (i|install|ci)\b",
                  "--instead", "pnpm install")
        self.assertIsNone(decision(self.bash("pnpm install")))
        second = self.bash("npm install")
        self.assertEqual(decision(second), "deny")
        self.assertIn("pnpm install", second["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIn("Blocked by a hook", self.read("CLAUDE.md"))

    def test_block_from_start_and_block_command(self):
        self.nsit("add", "--text", "Never edit generated code", "--why", "it is overwritten", "--block-path", "src/gen/**")
        out = self.hook("pre-tool", tool_name="Write", tool_input={"file_path": os.path.join(self.root, "src/gen/a.ts")})
        self.assertEqual(decision(out), "deny")
        self.nsit("add", "--text", "Don't push to main directly", "--why", "reviews")
        self.assertIsNone(decision(self.bash("git push origin main")))
        self.nsit("block", "r2", "--bash", r"git push\b.*\bmain\b", "--instead", "open a pull request")
        self.assertEqual(decision(self.bash("git push origin main")), "deny")

    def test_content_rule_blocks_added_code_in_scope_only(self):
        self.nsit("add", "--text", "Use debug() from src/lib/log.js, not console.log, in src/", "--why", "noisy logs",
                  "--paths", "src/**", "--block-content", r"console\.log\(")
        f = os.path.join(self.root, "src/api/handler.ts")
        add = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": f, "old_string": "a", "new_string": "console.log(a)"})
        self.assertEqual(decision(add), "deny")
        keep = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": f, "old_string": "console.log(a); x",
                                                                   "new_string": "console.log(a); y"})
        self.assertIsNone(decision(keep))
        outside = self.hook("pre-tool", tool_name="Write", tool_input={"file_path": os.path.join(self.root, "scripts/x.js"),
                                                                       "content": "console.log(1)"})
        self.assertIsNone(decision(outside))
        self.assertIn("adding code matching", self.read(".claude/rules/nsit-src.md"))

    def test_own_command_never_blocked(self):
        self.nsit("add", "--text", "No npm", "--why", "x", "--block-bash", "npm install")
        out = self.bash('%s add --text "x" --block-bash "npm install"' % hooks.NSIT)
        self.assertEqual(decision(out), "allow")

    def test_expired_rule_stops_blocking(self):
        self.nsit("add", "--text", "Don't touch checkout", "--why", "redesign", "--block-path", "src/checkout/**",
                  "--until", "date:2000-01-01")
        self.hook("session-start")
        out = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "src/checkout/a.ts")})
        self.assertIsNone(decision(out))

    def test_again_prompt_asks_for_block(self):
        out = self.hook("user-prompt", prompt="You used npm again, I told you we use pnpm")
        self.assertIn("block", context(out))


class ScopeTests(HookProject):
    def test_scoped_rule_shown_once_for_matching_files_only(self):
        self.nsit("add", "--text", "Return Result objects", "--why", "consistency", "--paths", "src/api/**")
        other = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "src/web/a.ts")})
        self.assertNotIn("Result objects", context(other))
        hit = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "src/api/handler.ts")})
        self.assertIn("Result objects", context(hit))
        again = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "src/api/handler.ts")})
        self.assertNotIn("Result objects", context(again))
        by_bash = self.bash("sed -n 1p src/api/handler.ts", session_id="s2")
        self.assertIn("Result objects", context(by_bash))

    def test_moment_rule_out_of_claude_md_and_shown_when_relevant(self):
        self.write("CLAUDE.md", "# Mine\n")
        self.nsit("add", "--text", "Every migration needs a down step", "--why", "rollbacks",
                  "--when", "writing a database migration")
        self.assertNotIn("down step", self.read("CLAUDE.md"))
        self.assertIn("down step", self.read(".claude/never-say-it-twice/moments.md"))
        self.assertNotIn("down step", context(self.hook("user-prompt", prompt="Fix the navbar colour")))
        self.assertIn("down step", context(self.hook("user-prompt", prompt="Add a migration for the users table")))


class FailureTests(HookProject):
    def test_failure_then_fix_asks_for_lesson_and_stop_nudges_once(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm test"},
                  error="Exit code 1\nError: connect ECONNREFUSED 127.0.0.1:5432")
        out = self.hook("post-tool", tool_name="Bash", tool_input={"command": "pnpm test:unit"}, tool_response={})
        self.assertIn("--kind failure", context(out))
        stop = self.hook("stop", stop_hook_active=False)
        self.assertEqual(stop.get("decision"), "block")
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_no_nudge_when_lesson_kept_or_same_command(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "pytest"}, error="1 failed")
        self.assertEqual(self.hook("post-tool", tool_name="Bash", tool_input={"command": "pytest"}, tool_response={}), {})
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "make test"}, error="No rule to make target")
        self.hook("post-tool", tool_name="Bash", tool_input={"command": "make check"}, tool_response={})
        self.bash('%s add --kind failure --text "Use make check" --why "make test does not exist"' % hooks.NSIT)
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_telling_failure_nudges_right_away_and_at_stop(self):
        out = self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm test"},
                        error='npm error Missing script: "test"')
        self.assertIn("--kind failure", context(out))
        self.assertEqual(self.hook("stop", stop_hook_active=False).get("decision"), "block")

    def test_code_failure_is_quiet(self):
        out = self.hook("post-failure", tool_name="Bash", tool_input={"command": "pnpm test:unit"},
                        error="AssertionError: expected 2 to equal 3")
        self.assertEqual(out, {})
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_failure_state_masks_secrets_and_is_git_ignored(self):
        self.write(".env", "DB_PASSWORD=hunter2hunter2\n")
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "psql postgres://" + "u:" + "hunter2hunter2" + "@db"},
                  error="password hunter2hunter2 rejected")
        state_dir = os.path.join(self.root, ".claude/never-say-it-twice/state")
        for name in os.listdir(state_dir):
            with open(os.path.join(state_dir, name)) as fh:
                self.assertNotIn("hunter2hunter2", fh.read())
        self.assertIn("state/", self.read(".claude/never-say-it-twice/.gitignore"))


if __name__ == "__main__":
    unittest.main()
