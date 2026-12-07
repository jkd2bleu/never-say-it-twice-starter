"""Tests for the nsit core. Run: python3 -m unittest discover -s solution/tests"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nsit import cli, conditions, hooks, render, stale  # noqa: E402
from nsit.redact import Redactor  # noqa: E402
from nsit.store import Store, make_rule  # noqa: E402


# Fake test values, built from pieces so secret scanners don't flag this file.
FAKE_STRIPE = "sk_" + "live_" + "abcdefghijklmnop1234"


def sh(root, *args):
    subprocess.run(list(args), cwd=root, check=True, capture_output=True)


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        os.environ["CLAUDE_PROJECT_DIR"] = self.root
        sh(self.root, "git", "init", "-q", "-b", "main")
        sh(self.root, "git", "config", "user.name", "Test Dev")
        sh(self.root, "git", "config", "user.email", "t@example.invalid")
        self.write("package.json", json.dumps({"version": "1.2.0", "scripts": {"test:unit": "x", "build": "y"}}))
        self.write("src/api/handler.ts", "")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "init")

    def tearDown(self):
        os.environ.pop("CLAUDE_PROJECT_DIR", None)
        self.tmp.cleanup()

    def write(self, rel, content):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)

    def read(self, rel):
        with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
            return fh.read()

    def nsit(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(list(args))
        return code, buf.getvalue()


class StoreTests(Project):
    def test_add_writes_claude_md_with_provenance(self):
        self.write("CLAUDE.md", "# Mine\n\nHand-written line.\n")
        code, out = self.nsit("add", "--text", "Use pnpm, not npm", "--why", "pnpm lockfile", "--quote", "we use pnpm")
        self.assertEqual(code, 0)
        md = self.read("CLAUDE.md")
        self.assertIn("Hand-written line.", md)
        self.assertIn("**Use pnpm, not npm.**", md)
        self.assertIn("Why: pnpm lockfile", md)
        self.assertIn("said by Test Dev", md)
        self.assertIn("Applies to: whole project", md)

    def test_same_rule_twice_is_one_line(self):
        self.nsit("add", "--text", "Use pnpm, not npm", "--why", "x")
        _, out = self.nsit("add", "--text", "use pnpm, not npm.", "--why", "x")
        self.assertIn("Already kept", out)
        self.assertEqual(self.read("CLAUDE.md").count("pnpm, not npm"), 1)

    def test_same_topic_replaces(self):
        self.nsit("add", "--text", "Use dayjs for dates", "--topic", "dates", "--why", "small")
        self.nsit("add", "--text", "Use date-fns for dates", "--topic", "dates", "--why", "tree-shakes")
        md = self.read("CLAUDE.md")
        self.assertNotIn("dayjs", md)
        self.assertIn("date-fns", md)
        store = Store(self.root)
        self.assertEqual(store.get("r1")["replaced_by"], "r2")

    def test_replacement_keeps_the_earlier_reason_and_every_record_states_scope(self):
        self.nsit("add", "--text", "Prices in integer cents", "--why", "floats caused rounding bugs", "--topic", "money")
        self.nsit("add", "--text", "Prices in integer cents; percentages may be decimals", "--why",
                  "percentages are rates, not money", "--topic", "money")
        r = Store(self.root).get("r2")
        self.assertIn("percentages are rates", r["why"])
        self.assertIn("earlier reason, from r1: floats caused rounding bugs", r["why"])
        self.assertEqual(Store(self.root).get("r1")["applies"], "whole project")

    def test_reason_check(self):
        from nsit.cli import reason_problems
        weak = [("Log with debug(), never console.log", "Project logging convention"),
                ("Log with debug(), never console.log", "Project logging convention; console.log was left in a.js twice"),
                ("Use pnpm, not npm", "consistency"), ("Use pnpm, not npm", "we use pnpm, not npm"),
                ("Keep handlers thin", "the user asked for it"), ("Use debug", "")]
        good = [("Prices in integer cents", "Floats caused rounding bugs on invoices last year"),
                ("Log with debug()", "console.log output leaks into users' terminals"),
                ("Use 2-space indentation", "matches the rest of the codebase so diffs stay small"),
                ("Don't edit examples/", "Priya is rewriting them on docs-v5; edits here would conflict (inferred)"),
                ("Run npm install before npm test", "node_modules is not present in a fresh checkout")]
        for text, why in weak:
            self.assertTrue(reason_problems({"text": text, "why": why}), why)
        for text, why in good:
            self.assertEqual(reason_problems({"text": text, "why": why}), [], why)

    def test_reason_check_on_add_and_on_a_change_without_a_new_reason(self):
        _, out = self.nsit("add", "--text", "Use pnpm, not npm", "--why", "consistency", "--topic", "pm")
        self.assertIn("Reason check (r1)", out)
        self.assertIn("nsit replace r1 --why", out)
        _, out = self.nsit("replace", "r1", "--text", "Use pnpm, not npm", "--why", "npm writes a second lockfile")
        self.assertIn("Updated r1 in place", out)  # only the reason changed: same rule, same id
        _, out = self.nsit("replace", "r1", "--text", "Use pnpm or bun, not npm")
        self.assertIn("the rule changed but its reason is the old one", out)
        self.assertEqual(Store(self.root).get("r2")["status"], "active")  # the rule is kept either way

    def test_fixing_only_the_reason_keeps_one_rule_and_no_echo(self):
        self.nsit("add", "--text", "Prices in integer cents", "--why", "floats caused rounding bugs on invoices",
                  "--topic", "money")
        self.nsit("replace", "r1", "--text", "Prices in integer cents; percentages may be decimals")
        _, out = self.nsit("replace", "r2", "--text", "Prices in integer cents; percentages may be decimals", "--why",
                           "float prices caused invoice rounding bugs; percentages are rates, so decimals are fine")
        self.assertIn("Updated r2 in place", out)
        store = Store(self.root)
        self.assertEqual([r["id"] for r in store.active()], ["r2"])
        self.assertNotIn("earlier reason", store.get("r2")["why"])  # the new reason already covers it
        self.assertEqual(self.read("CLAUDE.md").count("earlier reason"), 0)

    def test_original_reason_survives_two_changes(self):
        self.nsit("add", "--text", "No new runtime deps without an RFC", "--why",
                  "every dependency is a supply-chain risk for millions of apps", "--topic", "deps")
        self.nsit("replace", "r1", "--text", "Runtime deps need an RFC; dev-only ones don't", "--why",
                  "dev tools never ship to users")
        self.nsit("replace", "r2", "--text", "Runtime deps need an approved RFC; small dev-only ones don't", "--why",
                  "waiting on an RFC for a linter slows everyone down")
        self.assertIn("supply-chain", Store(self.root).get("r3")["why"])

    def test_fixing_the_reason_in_place_keeps_the_original_reason(self):
        self.nsit("add", "--text", "No new runtime deps without an RFC", "--why",
                  "every dependency is a supply-chain risk for millions of apps", "--topic", "deps")
        self.nsit("replace", "r1", "--text", "Runtime deps need an RFC; dev-only ones don't", "--why", "dev tools never ship")
        self.nsit("replace", "r2", "--text", "Runtime deps need an RFC; dev-only ones don't", "--why",
                  "an RFC for each linter would be needless overhead (inferred)")
        why = Store(self.root).get("r2")["why"]
        self.assertIn("needless overhead", why)
        self.assertIn("supply-chain", why)

    def test_replace_keeps_unspecified_fields(self):
        self.nsit("add", "--text", "Keep handlers thin", "--paths", "src/api/**", "--why", "testability")
        self.nsit("replace", "r1", "--text", "Keep handlers under 50 lines")
        r = Store(self.root).get("r2")
        self.assertEqual(r["paths"], ["src/api/**"])
        self.assertEqual(r["why"], "testability")

    def test_scoped_rule_goes_to_rules_dir_not_claude_md(self):
        self.nsit("add", "--text", "Return Result objects", "--paths", "src/api/**", "--why", "consistency")
        self.assertFalse(os.path.exists(os.path.join(self.root, "CLAUDE.md")))
        f = self.read(".claude/rules/nsit-src-api.md")
        self.assertIn('paths:\n  - "src/api/**"', f)
        self.nsit("retire", "r1", "--reason", "done")
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude/rules/nsit-src-api.md")))

    def test_retire_removes_section_and_keeps_history(self):
        self.write("CLAUDE.md", "# Mine\n")
        self.nsit("add", "--text", "Freeze the API", "--why", "release")
        self.nsit("retire", "r1", "--reason", "release shipped")
        self.assertEqual(self.read("CLAUDE.md"), "# Mine\n")
        self.assertEqual(Store(self.root).get("r1")["retired"]["reason"], "release shipped")


class RedactTests(Project):
    def test_masks_env_values_and_known_tokens(self):
        self.write(".env", "DB_PASSWORD=hunter2hunter2\n")
        red = Redactor(self.root)
        self.assertNotIn("hunter2hunter2", red("the db password is hunter2hunter2"))
        self.assertNotIn("ghp_", red("token ghp_" + "a" * 36))
        self.assertIn("[redacted]", red("API_KEY=abcd1234efgh"))
        self.assertIn("[redacted]", red("postgres://" + "user:" + "pa55word" + "@localhost/db"))
        self.assertIn("abc1234", red("commit abc1234 broke it"))  # git hashes stay

    def test_secret_never_reaches_store(self):
        self.write(".env", "STRIPE_KEY=" + FAKE_STRIPE + "\n")
        self.nsit("add", "--text", "Use the test Stripe key", "--quote", "not " + FAKE_STRIPE + " ok")
        with open(os.path.join(self.root, ".claude/never-say-it-twice/rules.json"), encoding="utf-8") as fh:
            self.assertNotIn(FAKE_STRIPE, fh.read())


class ConditionTests(Project):
    def test_date(self):
        self.assertTrue(conditions.check(conditions.parse("date:2000-01-01"), self.root)[0])
        self.assertFalse(conditions.check(conditions.parse("date:2999-01-01"), self.root)[0])

    def test_merged_branch(self):
        sh(self.root, "git", "checkout", "-qb", "redesign")
        self.write("src/x.ts", "x")
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "x")
        sh(self.root, "git", "checkout", "-q", "main")
        cond = conditions.parse("merged:redesign", self.root)
        self.assertFalse(conditions.check(cond, self.root)[0])
        sh(self.root, "git", "merge", "-q", "--no-edit", "redesign")
        sh(self.root, "git", "branch", "-q", "-d", "redesign")  # deleted after merge: still detected
        self.assertTrue(conditions.check(cond, self.root)[0])

    def test_release_by_version_and_tag(self):
        self.assertTrue(conditions.check(conditions.parse("release:1.2.0"), self.root)[0])
        cond = conditions.parse("release:2.0")
        self.assertFalse(conditions.check(cond, self.root)[0])
        sh(self.root, "git", "tag", "v2.0")
        self.assertTrue(conditions.check(cond, self.root)[0])

    def test_session_start_retires_expired(self):
        self.nsit("add", "--text", "Don't touch billing", "--until", "date:2000-01-01", "--why", "x")
        buf = io.StringIO()
        sys.stdin = io.StringIO(json.dumps({"cwd": self.root}))
        try:
            with redirect_stdout(buf):
                hooks.main(["session-start"])
        finally:
            sys.stdin = sys.__stdin__
        out = json.loads(buf.getvalue())
        self.assertIn("ended by themselves", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(Store(self.root).get("r1")["status"], "retired")


class StaleTests(Project):
    def test_finds_moved_file_and_renamed_script(self):
        self.write("CLAUDE.md", "Run `npm run test` first. Handlers: `src/handlers/handler.ts`. Use `and/or`.\n")
        problems = stale.check_all(Store(self.root))
        text = json.dumps(problems)
        self.assertIn("test:unit", text)
        self.assertIn("src/api/handler.ts", text)
        self.assertEqual(len(problems), 2)

    def test_duplicate_handwritten_lines(self):
        self.write("CLAUDE.md", "- Use 2-space indentation in all files.\n- Use 2 space indentation in all files\n- Write tests first.\n")
        dup = [p for p in stale.check_all(Store(self.root)) if "says the same" in p["problem"]]
        self.assertEqual(len(dup), 1)
        _, out = self.nsit("add", "--text", "Write tests first", "--why", "tdd")
        self.assertIn("CLAUDE.md:3", out)

    def test_python_project_tools(self):
        self.write("tox.ini", "[tox]\nenvlist = py{310,311}-{default, use_chardet}\n\n[testenv]\n\n[testenv:lint]\n")
        self.write("justfile", "test:\n    pytest\nfmt *ARGS:\n    ruff format\n")
        self.write("noxfile.py", "import nox\n\n@nox.session(python=['3.11'])\ndef tests(session):\n    pass\n")
        self.write("src/pkg/__init__.py", "")
        self.write("src/pkg/helpers.py", "")
        self.write("tests/test_api.py", "")
        self.write("CLAUDE.md", "\n".join([
            "- Lint with `tox -e lint` and test with `tox -e py311-default` or `tox -e py312`.",   # fine
            "- Old: `tox -e typecheck`.",                                                       # missing env
            "- `just test`, `just fmt src`, and `just docs`.",                                  # docs missing
            "- `nox -s tests` or `nox -s lint`.",                                                # lint missing
            "- Debug with `python -m pkg.helpers` or `python -m pkg.helper`; `python -m venv .venv` is fine.",
            "- Run `pytest tests/test_api.py::test_get` and `pytest tests/test_auth.py`.",       # test_auth missing
            "- Work on branch `feature/login`, see `psf/requests`. Make sure tests pass.",       # not paths
        ]) + "\n")
        found = " | ".join(p["problem"] for p in stale.check_all(Store(self.root)))
        for missing in ("tox has no `typecheck`", "no `docs` recipe", "no `lint` session", "module `pkg.helper` does not",
                        "`tests/test_auth.py` does not"):
            self.assertIn(missing, found)
        for fine in ("py311-default", "py312", "`lint` environment", "`test` recipe", "`fmt`", "pkg.helpers`", "venv",
                     "test_api", "feature/login", "psf/requests", "sure"):
            self.assertNotIn(fine, found)

    def test_scope_that_matches_nothing(self):
        self.nsit("add", "--text", "x", "--paths", "src/old/**", "--why", "y")
        self.assertTrue(any("scope" in p["problem"] for p in stale.check_all(Store(self.root))))


class HookTests(unittest.TestCase):
    def test_own_command_is_allowed_only_alone(self):
        n = hooks.NSIT
        self.assertTrue(hooks.is_own_command('%s add --text "a | b; c"' % n))
        self.assertTrue(hooks.is_own_command('python3 %s list' % n))
        self.assertFalse(hooks.is_own_command('%s list; rm -rf /' % n))
        self.assertFalse(hooks.is_own_command('%s list | sh' % n))
        self.assertFalse(hooks.is_own_command('%s add --text "$(whoami)"' % n))
        self.assertFalse(hooks.is_own_command('rm -rf /'))
        # What Claude really types: chained nsit commands, stderr folded in, output trimmed by a read-only filter.
        self.assertTrue(hooks.is_own_command('%s --help 2>&1 | head -60; %s list 2>&1 | head -30' % (n, n)))
        self.assertTrue(hooks.is_own_command('%s list | grep -i brand && %s check' % (n, n)))
        self.assertTrue(hooks.is_own_command('%s list 2>/dev/null | tail -5' % n))
        self.assertFalse(hooks.is_own_command('%s list | head -5 > out.txt' % n))
        self.assertFalse(hooks.is_own_command('%s list | grep x secrets.txt' % n))
        self.assertFalse(hooks.is_own_command('%s list | sort -o out.txt' % n))
        self.assertFalse(hooks.is_own_command('%s list | tee out.txt' % n))
        self.assertFalse(hooks.is_own_command('%s list && curl example.com' % n))
        self.assertFalse(hooks.is_own_command('%s list &' % n))

    def test_prompt_cue(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        buf = io.StringIO()
        sys.stdin = io.StringIO(json.dumps({"prompt": "From now on we use pnpm, not npm", "cwd": tmp.name}))
        try:
            with redirect_stdout(buf):
                hooks.main(["user-prompt"])
        finally:
            sys.stdin = sys.__stdin__
        self.assertIn("record it now", buf.getvalue())


if __name__ == "__main__":
    unittest.main()


class SourceTests(Project):
    def said(self, prompt):
        from nsit.session import Session
        s = Session(self.root, "s1")
        s.data["last_prompt"] = prompt
        s.save()

    def source(self, rid="r1"):
        return Store(self.root).get(rid)["source"]

    def test_by_needs_the_message_to_say_they_decided(self):
        self.said("Leave src/pages/checkout/ alone until the redesign is merged: Maria is rewriting it.")
        code, out = self.nsit("add", "--text", "Don't edit src/pages/checkout/", "--why", "edits would conflict",
                              "--by", "Maria")
        self.assertIn("was ignored", out)
        self.assertEqual(self.source()["by"], "Test Dev")
        self.assertNotIn("reported_by", self.source())

    def test_by_kept_when_they_decided(self):
        for said in ["Priya decided we freeze the API.", "We agreed with Priya to freeze the API.",
                     "Priya and I decided to freeze the API.", "On a décidé avec Priya de geler l'API."]:
            self.said(said)
            code, out = self.nsit("add", "--text", "Freeze the API %d" % len(said), "--why", "clients would break",
                                  "--by", "Priya")
            self.assertNotIn("was ignored", out, said)
            rid = Store(self.root).active()[-1]["id"]
            self.assertEqual((self.source(rid)["by"], self.source(rid)["reported_by"]), ("Priya", "Test Dev"), said)

    def test_replace_corrects_the_source_in_place(self):
        self.said("Priya decided we freeze the API.")
        self.nsit("add", "--text", "Freeze the API", "--why", "clients would break", "--by", "Priya")
        self.nsit("replace", "r1", "--text", "Freeze the API", "--by", "Test Dev")
        self.assertEqual(self.source()["by"], "Test Dev")
        self.assertNotIn("reported_by", self.source())
        self.assertEqual([r["id"] for r in Store(self.root).active()], ["r1"])

    def test_replace_without_by_keeps_the_source(self):
        self.said("Priya decided we freeze the API.")
        self.nsit("add", "--text", "Freeze the API", "--why", "clients would break", "--by", "Priya")
        self.said("Also: the reason is the mobile app can't update quickly.")
        self.nsit("replace", "r1", "--text", "Freeze the API", "--why", "the mobile app can't update quickly")
        self.assertEqual((self.source()["by"], self.source()["reported_by"]), ("Priya", "Test Dev"))
