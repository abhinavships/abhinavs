"""python3 -m unittest: every gate, with fake models. Uses no plan."""
import contextlib, importlib.machinery, importlib.util, io, os, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("abhinavs", str(Path(__file__).resolve().parent / "abhinavs"))
ab = importlib.util.module_from_spec(importlib.util.spec_from_loader("abhinavs", loader))
loader.exec_module(ab)

TEST = "import unittest\nfrom app import f\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(f(1), 2)\n    def test_b(self):\n        self.assertEqual(f(2), 3)\n"
GOOD = "def f(x):\n    return x + 1\n"
BROKEN = "def f(x):\n    return x\n"


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        ab.HOME, self.root = base / "home", base / "my project"
        self.root.mkdir()
        self.put({"app.py": BROKEN, "test_app.py": TEST, ".gitignore": "secret\n", ".abhinavs": "python3 -m unittest\n"})

    def put(self, files, folder=None):
        for name, text in files.items():
            (folder or self.root).joinpath(name).write_text(text)

    def commit(self):
        for cmd in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", self.root, *cmd], check=True)

    def go(self, writes, reviews=("VERDICT: PASS",), land=True):
        """Each entry of `writes` is one attempt: a dict of files, or a function given the clone."""
        writes, reviews, self.prompts = list(writes), list(reviews), []

        def engine(name, role, prompt, folder, note=None):
            self.prompts.append((role, prompt))
            self.assertNotEqual(Path(folder), self.root)
            if role == "review":
                return reviews.pop(0)
            act = writes.pop(0)
            act(folder) if callable(act) else self.put(act, folder)
            return "done"
        real, ab.run_engine = ab.run_engine, engine
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                r = ab.work(self.root, "fix f", ("claude", "codex"), land=land)
        finally:
            ab.run_engine, self.out = real, out.getvalue()
        self.assertEqual(list((ab.HOME / "boxes").iterdir()), [])
        return r

    def app(self):
        return (self.root / "app.py").read_text()

    def test_good_change_lands_and_undoes(self):
        for git in (False, True):
            with self.subTest(git=git):
                if git:
                    self.commit()
                r = self.go([{"app.py": GOOD, "new.txt": "n\n"}])
                self.assertTrue(r["proven"] and r["landed"] and r["failed_before"], self.out)
                self.assertEqual(self.app(), GOOD)
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    ab.proof(self.root)
                    ab.undo(self.root)
                self.assertIn("receipt: PROVEN", out.getvalue())
                self.assertEqual(self.app(), BROKEN)
                self.assertFalse((self.root / "new.txt").exists())

    def test_uncommitted_work_is_kept(self):
        self.commit()
        self.put({"mine.txt": "unsaved\n", "app.py": "# mine\n" + BROKEN})
        self.assertTrue(self.go([{"app.py": "# mine\n" + GOOD}])["landed"], self.out)
        self.assertEqual(self.app(), "# mine\n" + GOOD)
        self.assertEqual((self.root / "mine.txt").read_text(), "unsaved\n")

    def test_gutted_test_is_sent_back(self):
        r = self.go([{"test_app.py": "import unittest\n"}, {"test_app.py": TEST, "app.py": GOOD}])
        self.assertTrue(r["proven"] and r["rounds"] == 2, self.out)
        self.assertIn("2 fewer assertion(s)", self.prompts[1][1])
        self.assertEqual((self.root / "test_app.py").read_text(), TEST)

    def test_red_checks_never_land(self):
        r = self.go([{"app.py": f"def f(x):\n    return {i}\n"} for i in range(3)])
        self.assertFalse(r["proven"] or r["landed"], self.out)
        self.assertEqual(self.app(), BROKEN)
        self.assertNotIn("review", [role for role, _ in self.prompts])

    def test_reviewer_can_block(self):
        r = self.go([{"app.py": GOOD}, {"app.py": GOOD + "# v2\n"}], ["app.py:1 wrong\nVERDICT: FAIL", "VERDICT: PASS"])
        self.assertTrue(r["proven"] and r["rounds"] == 2, self.out)
        self.assertIn("app.py:1 wrong", self.prompts[2][1])

    def test_standing_by_a_rejected_change_stops(self):
        r = self.go([{"app.py": GOOD}, {"app.py": GOOD}], ["bad\nVERDICT: FAIL"])
        self.assertFalse(r["proven"] or r["landed"], self.out)

    def test_writer_cannot_swap_the_check(self):
        r = self.go([{".abhinavs": "true\n", "app.py": f"x = {i}\n"} for i in range(3)])
        self.assertFalse(r["proven"], self.out)

    def test_no_checks_is_not_proven(self):
        (self.root / ".abhinavs").write_text("")
        r = self.go([{"app.py": GOOD}])
        self.assertFalse(r["proven"] or r["landed"], self.out)

    def test_question_changes_nothing(self):
        self.assertNotIn("patch_sha256", self.go([{}]))

    def test_your_edit_meanwhile_wins(self):
        def act(folder):
            self.put({"app.py": GOOD}, folder)
            self.put({"app.py": "mine\n"})
        with self.assertRaises(ab.Stop):
            self.go([act])
        self.assertEqual(self.app(), "mine\n")

    def test_taken_back_out_when_the_real_folder_disagrees(self):
        self.put({".abhinavs": "python3 -m unittest && test ! -e ../real\n"})
        real = ab.apply
        try:  # something about the real folder that the clone did not have
            ab.apply = lambda root, patch, back=False: (real(root, patch, back), (root.parent / "real").touch())
            r = self.go([{"app.py": GOOD}])
        finally:
            ab.apply = real
        self.assertFalse(r["landed"] or r["proven"], self.out)
        self.assertEqual(self.app(), BROKEN)

    def test_clone_has_history_but_nowhere_to_push(self):
        self.commit()
        subprocess.run(["git", "-C", self.root, "remote", "add", "origin", "https://example.invalid/x"], check=True)

        def act(folder):
            run = lambda *a: subprocess.run(["git", "-C", folder, *a], capture_output=True, text=True, check=True).stdout
            self.assertEqual(run("remote"), "")
            self.assertEqual(run("status", "--short"), "")
            self.put({"app.py": GOOD}, folder)
            run("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qam", "sneaky")
        self.assertTrue(self.go([act])["landed"], self.out)  # a commit in the clone does not hide the change
        count = subprocess.run(["git", "-C", self.root, "rev-list", "--count", "HEAD"], capture_output=True, text=True).stdout
        self.assertEqual(count.strip(), "1")

    @unittest.skipUnless(sys.platform == "darwin", "fence is macOS only")
    def test_checks_cannot_write_outside(self):
        target = Path.home() / f".abhinavs-fence-{os.getpid()}"
        inside, outside = ab.run_checks(["touch ok", f"touch {target}"], self.root)
        self.assertTrue(inside[1])
        self.assertFalse(outside[1] or target.exists())


class Parts(unittest.TestCase):
    def test_verdict_needs_an_explicit_pass(self):
        self.assertTrue(ab.verdict("fine\n**VERDICT: PASS**\n"))
        for text in ("", "looks good", "VERDICT: PASS\nbut wait", "VERDICT: FAIL"):
            self.assertFalse(ab.verdict(text), text)

    def test_guard(self):
        diff = lambda path, *lines: f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n" + "\n".join(lines) + "\n"
        one = "assert f(1) == 1"
        for text, bad in ((diff("tests/a.py", "-" + one), True), (diff("tests/a.py", "+@pytest.mark.skip"), True),
                          (diff("package.json", '-  "test": "jest"', '+  "test": "true"'), True),
                          (diff("tests/a.py", "+" + one), False), (diff("app.py", "-" + one), False),
                          (diff("tests/a.py", "-" + one) + diff("tests/b.py", "+" + one), False)):
            self.assertEqual(bool(ab.weakened(text)), bad, text)

    def test_model_text_cannot_drive_the_terminal(self):
        self.assertEqual(ab.clean("a\x1b[2J\x1b]0;evil\x07b\rc\n"), "abc\n")

    def test_prose(self):
        self.assertEqual(ab.prose("**a** `b`\n* c\x1b[2J"), "  a b\n  * c")
        self.assertTrue(all(len(x) <= 100 for x in ab.prose("- " + "word " * 60).splitlines()))
        self.assertEqual(ab.prose("```\n" + "x " * 80 + "\n```").count("\n"), 2)  # code is left alone
        for pad in range(60, 100):
            self.assertIn("f(1, 2, 3)", ab.prose("x" * pad + " `f(1, 2, 3)` **b c**"))

    def test_streams(self):
        self.assertEqual(ab.read_event("claude", {"type": "result", "result": "hi"}), (None, "hi", None))
        self.assertEqual(ab.read_event("claude", {"type": "result", "result": "limit", "is_error": True})[2], "limit")
        self.assertEqual(ab.read_event("codex", {"type": "item.completed", "item": {"type": "agent_message", "text": "hi"}})[1], "hi")
        self.assertEqual(ab.read_event("codex", {"type": "turn.failed", "error": {"message": "no"}})[2], "no")

    def test_home_folder_is_refused(self):
        with self.assertRaises(ab.Stop):
            ab.project_root(Path.home())


if __name__ == "__main__":
    unittest.main()
