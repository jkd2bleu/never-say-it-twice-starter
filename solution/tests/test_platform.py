"""Cross-platform behaviour: the launcher, Windows paths, non-UTF-8 locales. Run: python3 -m unittest discover -s solution/tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from nsit import hooks  # noqa: E402

LAUNCH = os.path.join(ROOT, "bin", "launch")


def fake_bin(folder, name, body):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)


@unittest.skipIf(os.name == "nt", "simulates Git Bash with fake Unix tools; on Windows RealLauncherTests runs instead")
class LauncherTests(unittest.TestCase):
    """bin/launch picks a real Python 3.8+ and passes stdin through, on Unix and on (simulated) Git Bash."""

    def run_launch(self, path_dirs, stdin='{"prompt": "x"}'):
        env = dict(os.environ, PATH=os.pathsep.join(path_dirs + ["/usr/bin", "/bin"]))
        return subprocess.run(["sh", LAUNCH, "hooks/run.py", "user-prompt"], input=stdin, env=env,
                              capture_output=True, text=True, timeout=30)

    def test_unix_uses_python3(self):
        out = self.run_launch([os.path.dirname(sys.executable)])
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_windows_skips_store_stub_and_uses_python(self):
        with tempfile.TemporaryDirectory() as d:
            fake_bin(d, "uname", 'echo "MINGW64_NT-10.0-22631"')
            fake_bin(d, "python3", 'echo "Python was not found; run without arguments to install from the Microsoft Store" >&2; exit 9009')
            fake_bin(d, "python", 'echo "$@" > "%s/called"; exec "%s" "$@"' % (d, sys.executable))
            out = self.run_launch([d])
            self.assertEqual(out.returncode, 0, out.stderr)
            with open(os.path.join(d, "called"), encoding="utf-8") as fh:
                self.assertIn("hooks/run.py user-prompt", fh.read())

    def test_windows_py_launcher(self):
        with tempfile.TemporaryDirectory() as d:
            fake_bin(d, "uname", 'echo "MINGW64_NT-10.0"')
            fake_bin(d, "py", '[ "$1" = "-3" ] && shift; echo "$@" > "%s/called"; exec "%s" "$@"' % (d, sys.executable))
            env = dict(os.environ, PATH=d)  # only the fakes: no python3/python anywhere
            out = subprocess.run(["/bin/sh", LAUNCH, "hooks/run.py", "user-prompt"], input="{}", env=env,
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertTrue(os.path.exists(os.path.join(d, "called")))

    def test_no_python_does_not_break_the_session(self):
        with tempfile.TemporaryDirectory() as d:
            fake_bin(d, "uname", 'echo "MINGW64_NT-10.0"')
            env = dict(os.environ, PATH=d)  # only the fake uname: no Python at all
            out = subprocess.run(["/bin/sh", LAUNCH, "hooks/run.py", "stop"], input="{}", env=env,
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(out.returncode, 0)
            self.assertIn("no Python 3.8+ found", out.stderr)


class RealLauncherTests(unittest.TestCase):
    """The launcher in the real environment of this machine (on Windows: Git Bash and the installed Python)."""

    def test_launcher_runs_a_hook(self):
        with tempfile.TemporaryDirectory() as proj:
            subprocess.run(["git", "init", "-q", proj], check=True)
            env = dict(os.environ, CLAUDE_PROJECT_DIR=proj)
            out = subprocess.run(["sh", LAUNCH, "hooks/run.py", "user-prompt"],
                                 input=json.dumps({"prompt": "From now on we never use npm", "cwd": proj}).encode("utf-8"),
                                 env=env, capture_output=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("record it now", out.stdout.decode("utf-8"), out.stderr.decode("utf-8", "replace"))

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_windows_paths_compare_equal(self):
        from nsit import paths
        root = tempfile.mkdtemp()
        native = os.path.join(root, "src", "a.ts")                        # C:\Users\...\src\a.ts
        forward = native.replace("\\", "/")                                # C:/Users/.../src/a.ts
        gitbash = "/%s/%s" % (forward[0].lower(), forward[3:])            # /c/Users/.../src/a.ts
        for p in (native, forward, gitbash):
            self.assertEqual(paths.rel_to(root, p), "src/a.ts", p)
        self.assertTrue(hooks.is_own_command("%s list" % hooks.NSIT.replace("\\", "/")))


class WindowsPathTests(unittest.TestCase):
    def test_git_bash_paths(self):
        self.assertEqual(hooks._native_path("/c/Users/me/x/bin/nsit", windows=True), "C:/Users/me/x/bin/nsit")
        self.assertEqual(hooks._native_path("/c/Users/me", windows=False), "/c/Users/me")
        self.assertEqual(hooks._native_path("C:/Users/me", windows=True), "C:/Users/me")

    def test_git_bash_path_in_command_is_inside_the_project(self):
        from nsit import paths
        self.assertEqual(paths.native_path("/c/proj/src/gen/x.ts", windows=True), "C:/proj/src/gen/x.ts")
        self.assertEqual(paths.native_path("/c/proj/src/gen/x.ts", windows=False), "/c/proj/src/gen/x.ts")

    def test_own_command_through_sh_or_py(self):
        self.assertTrue(hooks.is_own_command("sh %s list" % hooks.NSIT))
        self.assertTrue(hooks.is_own_command("py -3 %s list" % hooks.NSIT))


class LineEndingTests(unittest.TestCase):
    def test_crlf_file_stays_crlf_and_lf_stays_lf(self):
        from nsit import render
        with tempfile.TemporaryDirectory() as d:
            crlf = os.path.join(d, "a.md")
            with open(crlf, "wb") as fh:
                fh.write(b"# Team\r\n\r\nHand line.\r\n")
            render._write_if_changed(crlf, "# Team\n\nHand line.\nNew line.\n")
            with open(crlf, "rb") as fh:
                data = fh.read()
            self.assertIn(b"New line.\r\n", data)
            self.assertNotIn(b"\n\n", data.replace(b"\r\n", b""))
            lf = os.path.join(d, "b.md")
            render._write_if_changed(lf, "x\ny\n")
            with open(lf, "rb") as fh:
                self.assertEqual(fh.read(), b"x\ny\n")


class LocaleTests(unittest.TestCase):
    """The plugin writes and reads UTF-8 even where the locale is not UTF-8 (Windows cp1252, a C locale)."""

    def test_non_utf8_locale(self):
        with tempfile.TemporaryDirectory() as proj:
            subprocess.run(["git", "init", "-q", proj], check=True)
            env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0",
                       PYTHONIOENCODING="", CLAUDE_PROJECT_DIR=proj)
            env.pop("PYTHONIOENCODING")
            probe = subprocess.run([sys.executable, "-c", "import locale;print(locale.getpreferredencoding(False))"],
                                   env=env, capture_output=True, text=True)
            nsit = os.path.join(ROOT, "bin", "nsit")
            out = subprocess.run(["sh", nsit, "add", "--text", "Prix en centimes — jamais de flottants", "--why",
                                  "les arrondis faussent les factures (café ☕)", "--quote", "on garde « les centimes »"],
                                 env=env, capture_output=True)
            self.assertEqual(out.returncode, 0, out.stderr.decode("utf-8", "replace") + " locale=" + probe.stdout)
            with open(os.path.join(proj, "CLAUDE.md"), encoding="utf-8") as fh:
                md = fh.read()
            self.assertIn("café ☕", md)
            self.assertIn("·", md)
            hook = subprocess.run(["sh", os.path.join(ROOT, "bin", "launch"), "hooks/run.py", "user-prompt"],
                                  input=json.dumps({"prompt": "From now on we never use npm — always pnpm (café ☕, « déjà vu »)",
                                                    "cwd": proj, "session_id": "é"}, ensure_ascii=False).encode("utf-8"),
                                  env=env, capture_output=True)
            self.assertEqual(hook.returncode, 0)
            self.assertIn("record it now", hook.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
