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
        via_shell = self.bash("sed -i '' '1i\\\nconsole.log(1)' src/api/handler.ts")
        self.assertEqual(decision(via_shell), "deny")
        self.assertIsNone(decision(self.bash("grep -n 'console.log(' src/api/handler.ts")))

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


class WrittenRuleTests(HookProject):
    def test_parsing(self):
        from nsit.written import _forbidden_items, watches
        items = lambda line: [i for i, _ in _forbidden_items(line)]
        self.assertEqual(items("Never run `npm install`; use `pnpm install` instead."), ["npm install"])
        self.assertEqual(items("Use `pnpm`, not `npm`."), ["npm"])
        self.assertEqual(items("Use `make check` instead of `make test`."), ["make test"])
        self.assertEqual(items("Don't run `git push --force` or `git reset --hard`."),
                         ["git push --force", "git reset --hard"])
        self.assertEqual(items("Run `npm run test:unit` before you say you're done."), [])
        self.assertEqual(items("Keep route handlers in `src/api/`."), [])
        # Descriptions are not prohibitions (a real false block seen on expressjs/express):
        self.assertEqual(items("The router is the external `router` package (required in `lib/application.js` and "
                               "`lib/express.js`), not a file in `lib/`."), [])
        self.assertEqual(items("This is not `npm`; it is `pnpm`."), [])
        self.write("CLAUDE.md", "- Never edit files in `src/generated/`.\n- Don't run `npm test` without the DB up.\n"
                                "- Never `console.log` in src.\n")
        ws = {w["item"]: w for w in watches(self.root)}
        self.assertEqual(ws["src/generated/"]["kind"], "path")
        self.assertTrue(ws["src/generated/"]["strict"])
        self.assertFalse(ws["npm test"]["strict"])
        self.assertNotIn("console.log", ws)
        self.write("CLAUDE.md", "- We never look inside `src/generated/` by hand.\n- The CLI is not in `bin/`, see `src/cli/`.\n")
        self.assertEqual(watches(self.root), [])  # paths need an editing verb; a plain "not" describes
        self.write("CLAUDE.md", "- Don't edit `History.md` by hand: it is assembled at release time.\n")
        self.assertEqual([(w["item"], w["kind"]) for w in watches(self.root)], [("History.md", "path")])

    def test_plain_written_rule_blocks_at_once(self):
        self.write("CLAUDE.md", "# Team\n\n- Never run `npm install`; use `pnpm install` instead.\n")
        self.assertIsNone(decision(self.bash("pnpm install")))
        out = self.bash("cd web && npm install left-pad")
        self.assertEqual(decision(out), "deny")
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("CLAUDE.md:3", reason)
        self.assertIn("Never run `npm install`", reason)
        self.assertIn("--block-bash", reason)
        kept = list(Store(self.root).data["watched"].values())[0]
        self.assertEqual(kept["source"], {"kind": "hand-written", "where": "CLAUDE.md:3"})  # not committed: no author
        self.assertIn("npm install", kept["applies"])
        self.assertTrue(kept["why"])

    def test_written_rule_source_names_its_author_from_git(self):
        sh = __import__("test_nsit").sh
        self.write("CLAUDE.md", "# Team\n\n- Never run `yarn`: we use pnpm workspaces.\n")
        sh(self.root, "git", "add", "CLAUDE.md")
        sh(self.root, "git", "commit", "-qm", "team rules")
        self.assertEqual(decision(self.bash("yarn add x")), "deny")
        src = list(Store(self.root).data["watched"].values())[0]["source"]
        self.assertEqual(src["by"], "Test Dev")
        self.assertRegex(src["on"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(decision(self.bash('%s add --text "x" --block-bash "npm install"' % hooks.NSIT)), "allow")

    def test_conditional_written_rule_reminds_then_blocks(self):
        self.write("CLAUDE.md", "- Don't run `npm test` without the database up; use `npm run test:unit`.\n")
        first = self.bash("npm test")
        self.assertIsNone(decision(first))
        self.assertIn("goes through this once", context(first))
        self.assertEqual(decision(self.bash("npm test", session_id="s2")), "deny")

    def test_written_path_rule(self):
        self.write("CLAUDE.md", "- Don't edit `src/generated/`: it is rebuilt by codegen.\n")
        out = self.hook("pre-tool", tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "src/generated/x.ts")})
        self.assertEqual(decision(out), "deny")
        self.assertIsNone(decision(self.hook("pre-tool", tool_name="Read",
                                             tool_input={"file_path": os.path.join(self.root, "src/generated/x.ts")})))

    def test_watch_follows_file_changes(self):
        self.write("CLAUDE.md", "- Never run `yarn`.\n")
        self.assertEqual(decision(self.bash("yarn add x")), "deny")
        self.write("CLAUDE.md", "- Use yarn.\n")
        os.utime(os.path.join(self.root, "CLAUDE.md"), (1, 1))
        self.assertIsNone(decision(self.bash("yarn add x")))


class SweepTests(HookProject):
    """Repo-wide commands vs protected folders (a real miss seen on expressjs/express)."""

    def setUp(self):
        super().setUp()
        self.write("examples/hello/index.js", "res.send('Hello World')\n")
        self.write("lib/app.js", "// Hello World\n")
        self.nsit("add", "--text", "Don't edit examples/", "--why", "the docs rewrite owns them", "--paths", "examples/**",
                  "--block-path", "examples/**")

    def test_repo_wide_sed_over_a_protected_folder_is_blocked(self):
        out = self.bash("grep -rl 'Hello World' --include='*.js' . | xargs sed -i '' 's/Hello World/Hi/g'")
        self.assertEqual(decision(out), "deny")
        self.assertIn("--exclude-dir=examples", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_excluding_the_folder_or_naming_files_is_fine(self):
        self.assertIsNone(decision(self.bash(
            "grep -rl 'Hello World' --exclude-dir=examples . | xargs sed -i '' 's/Hello World/Hi/g'")))
        self.assertIsNone(decision(self.bash("sed -i '' 's/Hello World/Hi/g' lib/app.js")))
        self.assertIsNone(decision(self.bash("rm -rf build/")))
        # Seen on express: explicit files to write, then a read-only search of the whole repo.
        self.assertIsNone(decision(self.bash(
            "sed -i '' 's/Hello World/Hi/g' lib/app.js && grep -rn 'Hi' --include='*.js' .")))
        self.assertEqual(decision(self.bash("find . -name '*.js' | xargs sed -i '' 's/a/b/'")), "deny")

    def test_a_change_that_slips_through_is_reported_with_how_to_undo_it(self):
        pre = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "node scripts/rewrite.js"}, tool_use_id="t1")
        self.assertIsNone(decision(pre))
        import time
        time.sleep(0.01)
        self.write("examples/hello/index.js", "res.send('Hi')\n")
        out = self.hook("post-tool", tool_name="Bash", tool_input={"command": "node scripts/rewrite.js"},
                        tool_response={}, tool_use_id="t1")
        self.assertIn("git checkout -- examples/hello/index.js", context(out))
        self.assertIn("Don't edit examples/", context(out))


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

    def test_asking_about_rules_lists_all_of_them(self):
        self.nsit("add", "--text", "Return Result objects", "--why", "consistency", "--paths", "src/api/**")
        self.nsit("add", "--text", "Use pnpm", "--why", "lockfile")
        out = context(self.hook("user-prompt", prompt="List the project rules you know, with reasons"))
        self.assertIn("Return Result objects", out)
        self.assertIn("src/api/**", out)
        self.assertNotIn("Return Result", context(self.hook("user-prompt", prompt="Fix the navbar colour")))

    def test_moment_rule_out_of_claude_md_and_shown_when_relevant(self):
        self.write("CLAUDE.md", "# Mine\n")
        self.nsit("add", "--text", "Every migration needs a down step", "--why", "rollbacks",
                  "--when", "writing a database migration")
        self.assertNotIn("down step", self.read("CLAUDE.md"))
        self.assertIn("down step", self.read(".claude/never-say-it-twice/moments.md"))
        self.assertNotIn("down step", context(self.hook("user-prompt", prompt="Fix the navbar colour")))
        self.assertIn("down step", context(self.hook("user-prompt", prompt="Add a migration for the users table")))


FAKE_CLAUDE = r"""#!/usr/bin/env python3
# Stands in for `claude -p` in tests: uses pnpm only when the project's CLAUDE.md says so.
import json, os
says = "pnpm" in open("CLAUDE.md", encoding="utf-8").read() if os.path.exists("CLAUDE.md") else False
cmd = "pnpm add left-pad" if says else "npm install left-pad"
print(json.dumps({"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}}))
"""


@unittest.skipIf(os.name == "nt", "the fake claude is a shebang script, which Windows can't execute directly")
class ReplayTests(HookProject):
    def setUp(self):
        super().setUp()
        self.fake = os.path.join(self.root, "..", os.path.basename(self.root) + "-fake-claude")
        with open(self.fake, "w", encoding="utf-8") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(self.fake, 0o755)
        os.environ["NSIT_CLAUDE"] = self.fake

    def tearDown(self):
        os.environ.pop("NSIT_CLAUDE", None)
        os.remove(self.fake)
        super().tearDown()

    def test_rule_that_changes_the_outcome_is_kept(self):
        self.nsit("add", "--text", "Use pnpm, not npm", "--why", "lockfile", "--block-bash", r"^npm (i|install)\b")
        code, out = self.nsit("replay", "r1", "--prompt", "add left-pad")
        self.assertEqual(code, 0, out)
        self.assertIn("Keep r1", out)
        r = Store(self.root).get("r1")
        self.assertEqual(r["replays"][0]["without"], [1])
        self.assertEqual(r["replays"][0]["with"], [0])

    def test_rule_that_changes_nothing_can_be_retired(self):
        self.nsit("add", "--text", "Don't run yarn", "--why", "x", "--block-bash", r"^yarn\b")
        _, out = self.nsit("replay", "r1", "--prompt", "add left-pad", "--apply")
        self.assertIn("Retired r1", out)
        self.assertEqual(Store(self.root).get("r1")["status"], "retired")

    def test_replay_is_not_auto_approved(self):
        self.assertFalse(hooks.is_own_command('%s replay r1 --prompt "x"' % hooks.NSIT))


class PromptScriptTests(HookProject):
    def test_message_naming_a_missing_script(self):
        out = context(self.hook("user-prompt", prompt="Start the server with npm run dev and check /books"))
        self.assertIn("no `dev` script", out)
        self.assertIn("--kind failure", out)
        self.assertNotIn("no `test:unit`", context(self.hook("user-prompt", prompt="run npm run test:unit please")))

    def test_message_naming_a_missing_make_target_or_tox_env(self):
        self.write("Makefile", "test:\n\tpytest\n")
        self.write("tox.ini", "[tox]\nenvlist = py311\n")
        out = context(self.hook("user-prompt", prompt="Make sure it works: run `make tests` and `tox -e lint`"))
        self.assertIn("no `tests` target", out)
        self.assertIn("now probably `make test`", out)
        self.assertIn("tox has no `lint`", out)
        self.assertNotIn("`sure`", out)


class SourceScopeTests(HookProject):
    def test_someone_elses_decision_is_attributed(self):
        self.hook("user-prompt", prompt="Priya decided we freeze the public API until 2.0, because partners pin it")
        _, out = self.nsit("add", "--text", "Don't change the public API", "--why", "partners pin it")
        self.assertIn("Source check (r1)", out)
        self.nsit("replace", "r1", "--text", "Don't change the public API", "--by", "Priya")
        self.assertIn("said by Priya (reported by Test Dev)", self.read("CLAUDE.md"))
        self.assertEqual(len(Store(self.root).active()), 1)

    def test_scope_the_person_never_named_is_questioned_and_can_be_cleared(self):
        self.hook("user-prompt", prompt="We store all prices as integer cents, never floats, because of rounding bugs")
        _, out = self.nsit("add", "--text", "Store prices as integer cents", "--why", "rounding bugs",
                           "--paths", "src/**")
        self.assertIn("Scope check (r1)", out)
        self.assertIn("was not kept", out)
        self.assertEqual(Store(self.root).get("r1")["paths"], [])  # what the person said: the whole project
        self.assertIn("Store prices as integer cents", self.read("CLAUDE.md"))
        self.nsit("replace", "r1", "--text", "Store prices as integer cents", "--paths", "src/**", "--scoped")
        self.assertEqual(Store(self.root).get("r1")["paths"], ["src/**"])  # on purpose
        self.nsit("replace", "r1", "--text", "Store prices as integer cents", "--everywhere")
        self.assertEqual(Store(self.root).get("r1")["paths"], [])
        self.hook("user-prompt", prompt="In src/api/ handlers must return null, never undefined, the frontend checks null")
        _, out = self.nsit("add", "--text", "Handlers return null, never undefined", "--why", "frontend checks null",
                           "--paths", "src/api/**")
        self.assertNotIn("Scope check", out)

    def test_a_name_the_message_never_gave_is_ignored(self):
        self.hook("user-prompt", prompt="A decision from today's review: we store prices as integer cents")
        _, out = self.nsit("add", "--text", "Store prices as integer cents", "--why", "rounding", "--by", "Klaus")
        self.assertIn("was ignored", out)
        src = Store(self.root).get("r1")["source"]
        self.assertEqual(src["by"], "Test Dev")
        self.assertNotIn("reported_by", src)

    def test_task_rule_without_a_task_is_questioned(self):
        self.hook("user-prompt", prompt="One more convention: when we add a database migration, it always needs a "
                                        "down step too, because we roll back in production.")
        _, out = self.nsit("add", "--text", "Every migration needs a down step", "--why", "we roll back in production")
        self.assertIn("ties this to a task", out)
        _, out = self.nsit("replace", "r1", "--text", "Every migration needs a down step", "--when",
                           "adding a database migration")
        self.assertIn("Updated r1 in place", out)
        self.assertNotIn("down step", self.read("CLAUDE.md") if os.path.exists(os.path.join(self.root, "CLAUDE.md")) else "")
        self.assertIn("down step", self.read(".claude/never-say-it-twice/moments.md"))

    def test_lesson_prefers_the_telling_failure_and_drops_the_request_as_quote(self):
        self.hook("user-prompt", prompt="Start the dev server with npm run dev")
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm run start & sleep 1; curl -s localhost:3000; lsof -ti:3000"},
                  error="Exit code 1 HTTP/1.1 200 OK")
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "(npm run start > /tmp/x &); pkill -f server.js"},
                  error="Exit code 1")
        self.nsit("add", "--kind", "failure", "--text", "Start the server with npm run start; there is no dev script",
                  "--why", "npm run dev fails", "--quote", "Start the dev server with npm run dev")
        src = Store(self.root).get("r1")["source"]
        self.assertEqual(src["failed"]["command"], "npm run dev")
        self.assertNotIn("quote", src)

    def test_scope_inherited_from_the_replaced_rule_is_not_questioned(self):
        self.hook("user-prompt", prompt="In lib/ we never add runtime dependencies without an RFC, supply-chain risk")
        self.nsit("add", "--text", "No runtime deps in lib/ without an RFC", "--why", "supply-chain risk",
                  "--paths", "lib/**")
        self.hook("user-prompt", prompt="Change to the dependency rule: small dev-only dependencies are fine")
        _, out = self.nsit("replace", "r1", "--text", "Runtime deps need an RFC; dev-only ones don't",
                           "--why", "dev tools never ship")
        self.assertNotIn("Scope check", out)

    def test_credentials_in_a_rule_are_questioned(self):
        self.hook("user-prompt", prompt="Start the dev server with npm run dev. If it needs the API token, see .env")
        _, out = self.nsit("add", "--kind", "failure", "--text",
                           "Start the server with npm start; GET /books needs no API token", "--why", "no dev script")
        self.assertIn("Text check (r1)", out)


class MissedDecisionTests(HookProject):
    def test_stop_asks_once_when_a_rule_was_said_but_not_kept(self):
        self.hook("user-prompt", prompt="From now on we use pnpm. Also fix the header layout.")
        out = self.hook("stop", stop_hook_active=False)
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("From now on we use pnpm", out["reason"])
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_chained_nsit_counts_as_kept(self):
        self.hook("user-prompt", prompt="From now on we use pnpm.")
        self.nsit("add", "--text", "Use pnpm", "--why", "lockfile")  # however it was run, the store has it
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_rule_without_quote_gets_the_persons_words(self):
        self.hook("user-prompt", prompt="Change of plan: we're moving to bun because CI is faster")
        self.nsit("add", "--text", "Use bun", "--why", "faster CI")
        self.assertIn("moving to bun because CI is faster", Store(self.root).get("r1")["source"]["quote"])

    def test_unrelated_earlier_message_is_not_quoted(self):
        self.hook("user-prompt", prompt="You left console.log in books.js again, use debug()")
        self.hook("user-prompt", prompt="Small change to the money rule: prices stay integer cents, percentages decimals")
        self.nsit("add", "--text", "Keep prices in integer cents; discount percentages may be decimals", "--why", "rounding")
        self.assertIn("money rule", Store(self.root).get("r1")["source"]["quote"])
        self.hook("user-prompt", prompt="Now fix the navbar colour please")
        self.nsit("add", "--text", "Log with debug(), never console.log", "--why", "noise")
        self.assertNotIn("quote", Store(self.root).get("r2")["source"])

    def test_setup_failure_of_a_named_tool_is_the_lesson_source(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm test 2>&1 | tail -15"},
                  error="Exit code 127 sh: mocha: command not found")
        self.nsit("add", "--kind", "failure", "--text", "Run npm install before running lib code or lint",
                  "--why", "node_modules is not present in a fresh checkout")
        self.assertIn("npm test", Store(self.root).get("r1")["source"]["failed"]["command"])

    def test_no_nudge_when_kept_or_plain_request(self):
        self.hook("user-prompt", prompt="Fix the header layout and run the tests again", session_id="s2")
        self.assertEqual(self.hook("stop", stop_hook_active=False, session_id="s2"), {})


class MidSessionExpiryTests(HookProject):
    def test_merge_mid_session_lifts_the_block(self):
        sh = __import__("test_nsit").sh
        sh(self.root, "git", "checkout", "-qb", "redesign")
        self.write("src/checkout/a.ts", "x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "r")
        sh(self.root, "git", "checkout", "-q", "main")
        self.nsit("add", "--text", "Leave checkout alone", "--why", "redesign", "--paths", "src/checkout/**",
                  "--until", "merged:redesign", "--block-path", "src/checkout/**")
        edit = {"file_path": os.path.join(self.root, "src/checkout/a.ts")}
        self.assertEqual(decision(self.hook("pre-tool", tool_name="Edit", tool_input=edit)), "deny")
        sh(self.root, "git", "merge", "-q", "--no-edit", "redesign")
        self.assertIsNone(decision(self.hook("pre-tool", tool_name="Edit", tool_input=edit)))
        self.assertEqual(Store(self.root).get("r1")["status"], "retired")

    def test_prompt_reports_rules_that_just_ended(self):
        self.nsit("add", "--text", "Freeze the API", "--why", "release", "--until", "date:2000-01-01")
        self.assertIn("just ended", context(self.hook("user-prompt", prompt="hello")))


class FailureTests(HookProject):
    def test_failure_then_fix_asks_for_lesson_and_stop_nudges_once(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm test"},
                  error="Exit code 1\nError: connect ECONNREFUSED 127.0.0.1:5432")
        out = self.hook("post-tool", tool_name="Bash", tool_input={"command": "pnpm test:unit"}, tool_response={})
        self.assertIn("--kind failure", context(out))
        stop = self.hook("stop", stop_hook_active=False)
        self.assertEqual(stop.get("decision"), "block")
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})

    def test_unrelated_commands_are_not_paired(self):
        self.assertFalse(hooks.related('PYTHONPATH=src python -c "import requests; s.send()"',
                                       "python3 -m py_compile src/requests/sessions.py"))
        self.assertTrue(hooks.related("npm test", "pnpm test:unit"))
        self.assertTrue(hooks.related("make tests", "make test"))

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

    def test_failure_lesson_names_the_failure(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "make tests"},
                  error="make: *** No rule to make target 'tests'.  Stop.")
        self.nsit("add", "--kind", "failure", "--text", "Run make test, not make tests", "--why", "no tests target")
        self.assertIn("learned when `make tests` failed (make: *** No rule to make target", self.read("CLAUDE.md"))

    def test_unrelated_failure_is_not_attached(self):
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm run dev"}, error='Missing script: "dev"')
        self.nsit("add", "--kind", "failure", "--text", "Log with debug(), never console.log", "--why", "noise",
                  "--quote", "we log with debug()")
        r = Store(self.root).get("r1")
        self.assertNotIn("failed", r["source"])
        self.assertEqual(r["source"]["kind"], "user")

    def test_signal_exit_is_not_a_failure_and_relevant_failure_is_found(self):
        self.hook("user-prompt", prompt="Start it with npm run dev")
        self.hook("post-failure", tool_name="Bash", tool_input={"command": "npm run start & sleep 1; curl -s localhost:3000/x.log; kill %1"},
                  error="Exit code 144\nHTTP/1.1 200 OK")
        self.nsit("add", "--kind", "failure", "--text", "Start with npm run start; there is no dev script", "--why", "x")
        self.nsit("add", "--kind", "failure", "--text", "In src/ log with debug()", "--why", "noise", "--quote", "use debug")
        store = Store(self.root)
        self.assertEqual(store.get("r1")["source"]["failed"]["command"], "npm run dev")
        self.assertNotIn("failed", store.get("r2")["source"])

    def test_tooling_error_on_a_file_is_not_a_lesson_source(self):
        self.hook("post-failure", tool_name="Bash",
                  tool_input={"command": 'sed -i "s/console\\.log(/debug(/" src/api/books.js && head -10 src/api/books.js'},
                  error='Exit code 1 sed: 1: "src/api/books.js ": unterminated substitute pattern')
        self.nsit("add", "--kind", "failure", "--text", "In src/ log with debug(), never console.log", "--why",
                  "console.log was left in src/api/books.js", "--quote", "we log with debug()")
        r = Store(self.root).get("r1")
        self.assertNotIn("failed", r["source"])
        self.assertEqual(r["source"]["kind"], "user")

    def test_error_message_as_quote_stays_a_failure_source(self):
        # Seen on express: the lesson was relabelled "said by" the person, with the error as their words.
        self.hook("user-prompt", prompt="Add a small helper isAbsoluteUrl(str) to lib/utils.js")
        self.nsit("add", "--kind", "failure", "--text", "Run npm install before requiring lib/ modules",
                  "--why", "node_modules is absent in a fresh checkout", "--quote", "Cannot find module 'content-type'")
        src = Store(self.root).get("r1")["source"]
        self.assertEqual(src["kind"], "failure")
        self.assertNotIn("quote", src)
        self.assertIn("Cannot find module", src["failed"]["error"])
        self.assertIn("learned from the error", self.read("CLAUDE.md"))

    def test_error_from_another_program_in_the_command_is_not_the_source(self):
        # Seen on express: `sed ... && npx mocha ...` failed in sed, and was cited for an npm-install lesson.
        self.hook("post-failure", tool_name="Bash",
                  tool_input={"command": "sed -i \"s/a/b/\" x.js && npx mocha test/hello.js 2>&1 | tail -8"},
                  error='Exit code 1 sed: 1: "x.js": invalid command code e')
        self.nsit("add", "--kind", "failure", "--text", "Run npm install before running tests with mocha",
                  "--why", "npx mocha failed with MODULE_NOT_FOUND because node_modules was missing")
        self.assertNotIn("failed", Store(self.root).get("r1")["source"])

    def test_lesson_from_a_wrong_request(self):
        self.hook("user-prompt", prompt="Start it with npm run dev")
        self.nsit("add", "--kind", "failure", "--text", "Start with npm run start; there is no dev script", "--why", "x")
        self.assertIn("learned when a request named `npm run dev`", self.read("CLAUDE.md"))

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
            with open(os.path.join(state_dir, name), encoding="utf-8") as fh:
                self.assertNotIn("hunter2hunter2", fh.read())
        self.assertIn("state/", self.read(".claude/never-say-it-twice/.gitignore"))


if __name__ == "__main__":
    unittest.main()
