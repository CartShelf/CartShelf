"""A port whose start file was killed (SP 4, 2026-12-28): emulatorlauncher waits for the pipe its helpers still hold. Real processes."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from cartshelf.ingame import leftovers, procs, stranded

LAUNCHER = ("import subprocess, sys\np = subprocess.Popen(['bash', sys.argv[1]], stdout=subprocess.PIPE, stderr=subprocess.PIPE)\n"
            "p.communicate()\nsys.exit(p.returncode & 255)\n")
SCRIPT = ('#!/bin/bash\nexec > >(tee "$O/log.txt") 2>&1\n"$O/gptokeyb2" 60 &\n"$O/mygame" 60 &\necho $! > "$O/game.pid"\n'
          'touch "$O/up"\nwait $!\n')


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bash"), "real processes: Linux, bash")
class AKilledStartFile(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        (self.dir / "emulatorlauncher").write_text(LAUNCHER)
        (self.dir / "A Port.sh").write_text(SCRIPT)
        for n in ("gptokeyb2", "mygame"):
            shutil.copy(shutil.which("sleep"), self.dir / n)
        self.tok = f"test-{os.getpid()}-{time.monotonic_ns()}"
        self.root = self.start(self.tok)
        self.game = int((self.dir / "game.pid").read_text())

    def start(self, tok):
        (self.dir / "up").unlink(missing_ok=True)
        p = subprocess.Popen([sys.executable, str(self.dir / "emulatorlauncher"), str(self.dir / "A Port.sh")],
                             env={**os.environ, "O": str(self.dir), leftovers.KEY: tok}, stdout=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(lambda: leftovers.sweep(tok, grace=0.3, late=0.0))
        self.until(lambda: (self.dir / "up").exists() and (self.dir / "game.pid").read_text().strip())
        return p

    def until(self, ok, s=10):
        end = time.monotonic() + s
        while not ok() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(ok())

    def tree(self):
        t, order = procs.table(), [self.root.pid]
        for pid in order:
            order += sorted(q for q, v in t.items() if v[0] == pid)
        return t, order

    def kill_start_file(self, game=True):
        t, tree = self.tree()
        shell = [p for p in tree[1:] if t[p][0] == tree[0]][0]
        os.kill(shell, signal.SIGKILL)
        if game:
            os.kill(self.game, signal.SIGKILL)
        self.until(lambda: procs.in_state([shell], "Z"))
        if game:
            self.until(lambda: not procs.runs(self.game))

    def test_without_help_it_waits_for_ever_and_with_it_it_ends(self):
        self.kill_start_file()
        time.sleep(1.0)
        self.assertIsNone(self.root.poll())                    # the fault
        procs.close(*self.tree(), wait_s=0.3)
        self.assertIsNone(self.root.poll())                    # (the old Quit didn't help either)
        self.assertTrue(stranded.waits(*self.tree()))
        self.assertIn("gptokeyb2", [d[1] for d in stranded.end(self.root.pid)])
        self.assertEqual(self.root.wait(timeout=5), -9 & 255)  # it ended by itself, with the start file's own code

    def test_a_game_still_played_is_left_alone(self):
        self.kill_start_file(game=False)
        self.assertEqual(stranded.end(self.root.pid), [])
        self.assertTrue(procs.runs(self.game))
        stranded.end(self.root.pid, everything=True)           # (until a Quit)
        self.root.wait(timeout=5)
        self.assertFalse(procs.runs(self.game))

    def test_another_game_s_helpers_stay(self):
        other = self.start(self.tok + "-other")
        self.kill_start_file()
        stranded.end(self.root.pid)
        self.root.wait(timeout=5)
        self.assertIsNone(other.poll())
        self.assertIn("gptokeyb2", [n for _, n in leftovers.find(self.tok + "-other")])

    def test_a_running_game_doesn_t_count_as_waiting(self):
        self.assertFalse(stranded.waits(*self.tree()))

    def test_the_watcher_s_own_look_finds_it(self):
        look = stranded.Look()
        root, kids = stranded._launcher("/proc")
        if root[0] != self.root.pid:
            self.skipTest("another test's emulatorlauncher runs")
        self.assertIsNone(look._stuck())
        self.kill_start_file()
        found = look._stuck()
        if stranded._launcher("/proc")[0] != root:
            self.skipTest("another test's emulatorlauncher runs")
        self.assertEqual(found, root)
        self.assertEqual(look.start_file, kids[0])


class WhenItLooks(unittest.TestCase):
    def setUp(self):
        self.now, self.ended = 0.0, []
        self.look = stranded.Look("/nowhere", clock=lambda: self.now, end=lambda *a: self.ended.append(a))
        self.stuck = (5, 1)
        self.looks = 0

        def stuck():
            self.looks += 1
            return self.stuck
        self.look._stuck = stuck

    def at(self, t):
        self.now = t
        self.look.woke()

    def test_twice_dead_then_ended(self):
        self.at(5)
        self.assertEqual(self.looks, 0)                        # the first seconds
        for t in (20, 20.1, 21.9):
            self.at(t)
        self.assertEqual((self.looks, self.ended), (1, []))
        self.at(22)
        self.assertEqual(self.ended, [(5, "/nowhere")])

    def test_a_normal_end_is_nothing(self):
        self.at(20)
        self.stuck = None
        self.at(22)
        self.stuck = (9, 9)                                    # (another game's launcher starts anew)
        self.at(30)
        self.assertEqual(self.ended, [])

    def test_few_looks_while_a_game_plays(self):
        self.stuck = None
        for t in range(20, 30):
            self.at(t)
        self.assertEqual(self.looks, 2)


if __name__ == "__main__":
    unittest.main()
