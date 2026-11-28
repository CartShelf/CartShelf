"""tools/dev/stack.py on throwaway repos: picks, fetching from a clone, conflicts, dropped commits, never the shared checkout."""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DEV = Path(__file__).resolve().parent.parent / "tools" / "dev"
spec = importlib.util.spec_from_file_location("dev_stack", DEV / "stack.py")
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        *args], cwd=cwd, capture_output=True, text=True)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def commit(cwd, name, text, msg):
    (Path(cwd) / name).write_text(text, encoding="utf-8")
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", msg)
    return git(cwd, "rev-parse", "HEAD")


class StackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.main = self.tmp / "main"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            git(self.main, "config", k, v)
        self.base = commit(self.main, "a.txt", "one\n", "base")
        git(self.main, "branch", "-q", "work")
        git(self.main, "checkout", "-q", "work")
        self.c1 = commit(self.main, "b.txt", "b\n", "add b")
        self.c2 = commit(self.main, "a.txt", "one\ntwo\n", "a gets two")
        git(self.main, "checkout", "-q", "main")
        self.clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.main), str(self.clone))
        for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            git(self.clone, "config", k, v)
        git(self.clone, "checkout", "-q", "-b", "x", self.base)
        self.c3 = commit(self.clone, "c.txt", "c\n", "add c (only in the clone)")
        (self.main / "dirty.txt").write_text("someone's work\n", encoding="utf-8")      # the shared checkout's own state
        git(self.main, "add", "dirty.txt")
        self.patches = [mock.patch.object(stack, "REPO", self.main),
                        mock.patch.object(stack, "push_check", return_value=("PASS: 2 commits", 0))]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def run_stack(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = stack.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def shared_state(self):
        return (git(self.main, "rev-parse", "HEAD"), git(self.main, "branch", "--show-current"),
                git(self.main, "status", "--porcelain"), git(self.main, "branch", "--list"))

    def test_picks_in_order_fetching_from_a_clone(self):
        before = self.shared_state()
        wt = self.tmp / "wt"
        code, out, _ = self.run_stack(self.base[:7], self.c1[:7], self.c3[:8], self.c2, "--worktree", str(wt),
                                      "--from", str(self.clone))
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith(f"ok       {self.c1[:7]} -> "), out)
        self.assertIn("add c (only in the clone) (fetched from", lines[1])
        self.assertIn("a gets two", lines[2])
        self.assertIn("push_check PASS", out)
        self.assertEqual(git(wt, "log", "--format=%s", f"{self.base}..HEAD").splitlines(),
                         ["a gets two", "add c (only in the clone)", "add b"])
        self.assertEqual(self.shared_state(), before)          # branch, HEAD, index and files of the shared checkout
        stack.push_check.assert_called_once()
        self.assertEqual(stack.push_check.call_args[0][0], self.base)

    def test_missing_without_from(self):
        code, out, _ = self.run_stack(self.base, self.c3, "--worktree", str(self.tmp / "wt"))
        self.assertEqual(code, 1)
        self.assertIn(f"MISSING  {self.c3}", out)
        self.assertIn("add --from CLONE", out)
        stack.push_check.assert_not_called()

    def test_conflict_stops_names_files_and_keeps_the_last_good(self):
        clash = commit(self.clone, "a.txt", "one\nother\n", "a gets other")
        wt = self.tmp / "wt"
        code, out, _ = self.run_stack(self.base, self.c2, clash, self.c1, "--worktree", str(wt), "--from",
                                      str(self.clone))
        self.assertEqual(code, 1)
        self.assertIn(f"CONFLICT {clash[:7]}", out)
        self.assertIn("files: a.txt", out)
        self.assertIn(f"({self.c1} not tried)", out)
        self.assertEqual(git(wt, "log", "-1", "--format=%s"), "a gets two")
        self.assertEqual(git(wt, "status", "--porcelain"), "")            # the pick was aborted
        stack.push_check.assert_not_called()

    def test_already_in_base_is_dropped(self):
        wt = self.tmp / "wt"
        code, out, _ = self.run_stack(self.c1, self.c1, "--worktree", str(wt))
        self.assertEqual(code, 0)
        self.assertIn("dropped  ", out)
        self.assertIn("nothing stacked, nothing to check", out)

    def test_merge_commits_are_refused(self):
        git(self.main, "stash", "-q")                                 # the test's own "someone's work", put back below
        commit(self.main, "m.txt", "m\n", "on main")
        git(self.main, "checkout", "-q", "work")
        git(self.main, "merge", "-q", "--no-ff", "-m", "merge main", "main")
        merge = git(self.main, "rev-parse", "HEAD")
        git(self.main, "checkout", "-q", "main")
        git(self.main, "stash", "pop", "-q")
        self.assertEqual(len(git(self.main, "rev-list", "--parents", "-n", "1", merge).split()), 3)
        code, out, _ = self.run_stack(self.base, merge, "--worktree", str(self.tmp / "wt"))
        self.assertEqual(code, 1)
        self.assertIn("a merge commit", out)

    def test_bad_usage(self):
        self.assertEqual(self.run_stack("nope", self.c1)[0], 2)
        self.assertEqual(self.run_stack(self.base, self.c1, "--from", str(self.tmp / "none"))[0], 2)
        full = self.tmp / "full"
        full.mkdir()
        (full / "x").write_text("x")
        code, _, err = self.run_stack(self.base, self.c1, "--worktree", str(full))
        self.assertEqual(code, 2)
        self.assertIn("isn't empty", err)

    def test_push_check_fail_is_exit_1(self):
        with mock.patch.object(stack, "push_check", return_value=("FAIL: author", 1)):
            code, out, _ = self.run_stack(self.base, self.c1, "--worktree", str(self.tmp / "wt"))
        self.assertEqual(code, 1)
        self.assertIn("push_check FAIL: author", out)

    def test_push_check_runs_twice_and_either_fail_counts(self):
        stack.push_check = self.patches[1].temp_original          # the real one, with subprocess faked
        ran = []

        def fake(cmd, cwd=None, **kw):
            ran.append((Path(cwd), cmd[2:]))
            return mock.Mock(stdout="FAIL: key" if "--no-art" in cmd else "PASS", stderr="",
                             returncode=1 if "--no-art" in cmd else 0)
        with mock.patch.object(stack.subprocess, "run", side_effect=fake):
            text, code = stack.push_check("aaa", "bbb", self.tmp / "wt")
        self.assertEqual(code, 1)
        self.assertEqual([r[1] for r in ran], [["aaa..bbb"], ["aaa..bbb", "--no-art"]])
        self.assertEqual(ran[1][0], self.main)                      # the checkout that has ../steamgrid/.sgdb_key
        self.assertIn("(this checkout, keys) FAIL: key", text)

    def test_never_pushes(self):
        text = (DEV / "stack.py").read_text(encoding="utf-8")
        code = text.split('"""', 2)[2]
        self.assertNotRegex(code, r'"push"')
        self.assertNotIn("update-ref", code)
        self.assertNotIn('"checkout"', code)
        self.assertNotIn('"reset"', code)


if __name__ == "__main__":
    unittest.main()
