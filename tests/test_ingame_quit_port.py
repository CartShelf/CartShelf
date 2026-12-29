"""Quit for a port (SP 4, 2026-12-28): the launcher's own clean-up runs, and compressed swap a game leaves on goes off afterwards.
The closing is tried on real processes: a stand-in emulatorlauncher, a launcher .sh and a game."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cartshelf.ingame import leftovers, procs, setting, swaps

GAME = '''import signal, sys, time
if "stubborn" in sys.argv: signal.signal(signal.SIGTERM, signal.SIG_IGN)
open(sys.argv[1] + "/up", "w").close()
time.sleep(60)
'''
TEE = 'exec > >(tee "$O/log.txt") 2>&1\n'
FILE = 'exec > "$O/log.txt" 2>&1\n'
TRAP = 'c() { trap - EXIT INT TERM HUP; %s echo "swap at exit"; echo done > "$O/clean"; }\ntrap c EXIT INT TERM HUP\n'
RUN = '"$PY" "$O/game.py" "$O" %s\n'


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("bash"), "real processes: Linux, bash")
class CloseAPort(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        (self.dir / "game.py").write_text(GAME)
        (self.dir / "emulatorlauncher").write_text("import subprocess, sys\nsys.exit(subprocess.Popen(['bash', sys.argv[1]]).wait())\n")

    def quit(self, script, wait_s=8.0, hard_s=4.0):
        """(the launcher cleaned up, seconds the Quit took)"""
        sh = self.dir / "A Port.sh"
        sh.write_text("#!/bin/bash\n" + script)
        p = subprocess.Popen([sys.executable, str(self.dir / "emulatorlauncher"), str(sh)], stderr=subprocess.DEVNULL,
                             env={**os.environ, "O": str(self.dir), "PY": sys.executable})
        self.addCleanup(p.kill)
        end = time.monotonic() + 20
        while not (self.dir / "up").exists() and time.monotonic() < end:
            time.sleep(0.02)
        full = procs.table()
        tree = [p.pid]                           # (this test's own launcher: another test's may run beside it)
        for pid in tree:
            tree += sorted(q for q, v in full.items() if v[0] == pid)
        t = {q: full[q] for q in tree}
        start = time.monotonic()
        procs.close_port(t, tree, wait_s=wait_s, hard_s=hard_s, again=lambda: {q: v for q, v in procs.table().items() if q in t})
        p.wait(timeout=20)
        took = time.monotonic() - start
        end = time.monotonic() + 2                                       # (a kill -9 takes a moment to act)
        while any(procs.runs(q) for q in tree) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertEqual([q for q in tree if procs.runs(q)], [])         # nothing of it is left
        return (self.dir / "clean").exists(), took

    def test_the_lines_after_the_game_run(self):
        ok, took = self.quit(TEE + RUN % "" + 'echo over; echo done > "$O/clean"\n')
        self.assertTrue(ok)
        self.assertLess(took, 2.0)                                       # a quick launcher: a quick Quit
        self.assertIn("over", (self.dir / "log.txt").read_text())

    def test_a_clean_up_that_prints_into_tee(self):
        ok, took = self.quit(TEE + TRAP % "" + RUN % "")
        self.assertTrue(ok)
        self.assertLess(took, 2.0)

    def test_a_clean_up_that_takes_longer_than_the_old_4_seconds(self):
        ok, took = self.quit(FILE + TRAP % "sleep 5;" + RUN % "")
        self.assertTrue(ok)
        self.assertGreater(took, 4.9)

    def test_a_game_that_ignores_term_is_killed_and_the_launcher_still_cleans_up(self):
        ok, took = self.quit(FILE + TRAP % "" + RUN % "stubborn", hard_s=1.0)
        self.assertTrue(ok)
        self.assertLess(took, 3.0)

    def test_a_launcher_that_never_ends_is_closed_the_old_way(self):
        ok, took = self.quit(FILE + RUN % "" + "while :; do sleep 1; done\n", wait_s=1.0, hard_s=0.5)
        self.assertFalse(ok)
        self.assertLess(took, 4.0)

    def test_a_helper_that_outlives_the_launcher_goes_too(self):
        ok, took = self.quit(TEE + "(trap '' TERM; exec sleep 50) &\n" + RUN % "" + 'echo done > "$O/clean"\n', hard_s=1.0)
        self.assertTrue(ok)
        self.assertLess(took, 5.0)


    def start(self, script, mark=None):
        """(the stand-in emulatorlauncher, its start file, the running swapoff's pid)"""
        shutil.copy(shutil.which("sleep"), self.dir / "swapoff")
        sh = self.dir / "A Port.sh"
        sh.write_text("#!/bin/bash\n" + script)
        env = {**os.environ, "O": str(self.dir), "PY": sys.executable, **({leftovers.KEY: mark} if mark else {})}
        p = subprocess.Popen([sys.executable, str(self.dir / "emulatorlauncher"), str(sh)], stderr=subprocess.DEVNULL, env=env)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            t = procs.table()
            off = [q for q in procs.game_tree_of(t, p.pid) if leftovers.is_swapoff(t[q][2])]
            if off:
                return p, t[off[0]][0], off[0]
            time.sleep(0.02)
        self.fail("no swapoff")

    def test_a_slow_swapoff_at_the_quit_is_waited_for(self):
        p, shell, off = self.start(TEE + '"$O/swapoff" 3\necho $? > "$O/clean"\n')
        t = procs.table()
        procs.close_port(t, procs.game_tree_of(t, p.pid), wait_s=0.5, hard_s=0.3, again=procs.table)
        p.wait(timeout=20)
        self.assertEqual((self.dir / "clean").read_text(), "0\n")          # (128 + 15 when a signal had ended it)

    def test_the_sweep_leaves_a_running_swapoff_and_its_start_file_alone(self):
        tok = f"swapoff-{os.getpid()}-{time.monotonic_ns()}"
        p, shell, off = self.start(TEE + '"$PY" -c "import time; time.sleep(60)" &\n"$O/swapoff" 4\necho $? > "$O/clean"\n', tok)
        kept = {}
        done = leftovers.sweep(tok, grace=0.5, late=0.0, kept=kept, spare=(p.pid,))
        self.assertEqual([d[2] for d in done], ["TERM"])                  # (only what doesn't wait for it)
        self.assertTrue({shell, off} <= set(kept))
        self.assertIn("left running, turning the game's swap off: ", leftovers.line(done, kept))
        p.wait(timeout=20)
        self.assertEqual((self.dir / "clean").read_text(), "0\n")
        self.assertIn(p.returncode, (0, None))


class WhichOnesStay(unittest.TestCase):
    def test_the_launcher_and_its_tee(self):
        t = {1: (0, 1, ["python", "/usr/bin/emulatorlauncher"]), 2: (1, 2, ["/bin/bash", "/r/A.sh"]), 3: (2, 3, ["tee", "log.txt"]),
             4: (2, 4, ["bash", "/x/westonwrap.sh"]), 5: (4, 5, ["game"]), 6: (2, 6, ["/bin/bash", "/r/A.sh"])}
        self.assertEqual(procs.launchers(t, [1, 2, 3, 4, 5, 6]), [2, 3])

    def test_the_next_game_is_never_closed(self):
        t = {10: (1, 5, ["python", "/usr/bin/emulatorlauncher"]), 11: (10, 6, ["/bin/bash", "/r/A.sh"]), 12: (11, 7, ["game"])}
        later = {10: t[10], 13: (10, 8, ["helper"]), 20: (1, 9, ["python", "/usr/bin/emulatorlauncher"]), 21: (20, 10, ["next game"])}
        sent = []
        procs.close_port(t, [10, 11, 12], kill=lambda p, s: sent.append(p), alive=lambda p: p in (13, 21), again=lambda: later,
                         sleep=lambda s: None, hard_s=0.0)
        self.assertEqual(sorted(set(sent)), [11, 12, 13])

    def test_no_script_the_old_way(self):
        t, sent = {1: (0, 1, ["emulatorlauncher"]), 2: (1, 2, ["game"])}, []
        procs.close_port(t, [1, 2], kill=lambda p, s: sent.append((p, s)), alive=lambda p: False)
        self.assertEqual(sent, [(2, procs.SIGCONT), (2, procs.SIGTERM)])


HEAD = "Filename\t\t\t\tType\t\tSize\tUsed\tPriority\n"


class Swaps(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.swaps, self.note, self.mem = self.dir / "swaps", self.dir / "note", self.dir / "meminfo"
        self.mem.write_text("MemTotal: 995000 kB\nMemAvailable:   500000 kB\n")
        self.sys = self.dir / "block"
        for d in ("zram0", "zram1"):
            (self.sys / d).mkdir(parents=True)
            (self.sys / d / "reset").write_text("")
        self.t, self.offs = 0.0, []

    def on(self, *rows):
        self.swaps.write_text(HEAD + "".join(f"{n}                              partition\t{s}\t{u}\t100\n" for n, s, u in rows))

    def sleep(self, s):
        self.t += s

    def off(self, name):
        self.offs.append(name)
        self.swaps.write_text("".join(ln for ln in self.swaps.read_text().splitlines(True) if not ln.startswith(name + " ")))
        return ""

    def back(self, **kw):
        kw = {"running": lambda: [], "off": self.off, "busy": lambda n: False, "again": 0, **kw}
        return swaps.back(str(self.note), swaps=str(self.swaps), meminfo=str(self.mem), sys_block=str(self.sys), sleep=lambda s: self.sleep(s),
                          clock=lambda: self.t, **kw)

    def before(self, *rows):
        self.on(*rows)
        swaps.note(str(self.note), str(self.swaps))

    def test_what_the_game_left_on_goes_off(self):
        self.before()
        self.on(("/dev/zram0", 524284, 38912))
        lines = self.back()
        self.assertEqual(self.offs, ["/dev/zram0"])
        self.assertIn("turned off (/dev/zram0, 511 MB, 38 MB of it used)", lines[0])
        self.assertEqual((self.sys / "zram0" / "reset").read_text(), "1")
        self.assertFalse(self.note.exists())

    def test_the_system_s_own_is_never_touched(self):
        self.before(("/dev/zram0", 524284, 100), ("/swapfile", 900000, 5))
        self.on(("/dev/zram0", 524284, 100), ("/swapfile", 900000, 5), ("/dev/zram1", 786428, 0), ("/dev/mmcblk1p3", 900000, 0),
                ("/userdata/swap", 900000, 0))
        self.back()
        self.assertEqual(self.offs, ["/dev/zram1"])                      # not what was there, no file, no partition
        self.assertEqual((self.sys / "zram0" / "reset").read_text(), "")

    def test_the_port_s_own_watcher_does_it_first(self):
        self.before()
        self.on(("/dev/zram0", 524284, 0))

        def sleep(s):
            self.t += s
            if self.t >= 5:
                self.on()
        self.sleep = sleep
        self.assertEqual((self.back(), self.offs), ([], []))
        self.assertFalse(self.note.exists())

    def test_both_at_the_same_moment(self):
        self.before()
        self.on(("/dev/zram0", 524284, 0))

        def refused(name):
            self.sleep = lambda s: (setattr(self, "t", self.t + s), self.on())      # (the other one's swapoff ends)
            return "Invalid argument"
        lines = self.back(off=refused)
        self.assertIn("turned off", lines[0])

    def test_a_game_still_runs_behind_the_scenes(self):
        self.before()
        self.on(("/dev/zram0", 524284, 9000))
        lines = self.back(running=lambda: ["Some Game"])
        self.assertIn("not touched, a game still runs (Some Game)", lines[0])
        self.assertEqual(self.offs, [])
        self.assertGreater(self.t, swaps.GAME_WAIT_S)
        swaps.note(str(self.note), str(self.swaps))                      # the next game: the old note stays, so it can still go
        self.back(now=True)
        self.assertEqual(self.offs, ["/dev/zram0"])

    def test_not_when_it_doesn_t_fit(self):
        self.before()
        self.on(("/dev/zram0", 524284, 450000))
        self.assertIn("only 488 MB of memory free", self.back()[0])
        self.assertEqual(self.offs, [])
        self.assertTrue(self.note.exists())

    def test_the_port_s_own_swapoff_is_waited_for(self):
        self.before()
        self.on(("/dev/zram0", 524284, 300000))

        def sleep(s):
            self.t += s
            if self.t >= 100:
                self.on()
        self.sleep = sleep
        self.assertEqual((self.back(busy=lambda n: self.t < 100), self.offs), ([], []))
        self.assertFalse(self.note.exists())

    def test_one_that_was_cut_off_is_done_over(self):
        self.before()
        self.on(("/dev/zram0", 524284, 300000))
        self.assertIn("turned off", self.back(busy=lambda n: self.t < 40)[0])
        self.assertEqual(self.offs, ["/dev/zram0"])

    def test_too_little_memory_is_asked_again(self):
        self.before()
        self.on(("/dev/zram0", 524284, 450000))

        def sleep(s):
            self.t += s
            if self.t > 100:
                self.mem.write_text("MemAvailable:   700000 kB\n")
        self.sleep, said = sleep, []
        lines = self.back(again=10, say=said.append)
        self.assertEqual((len(lines), self.offs, said[1:]), (2, ["/dev/zram0"], lines))
        self.assertLess(self.t, 200)

    def test_before_the_next_game_it_doesn_t_wait_long(self):
        self.before()
        self.on(("/dev/zram0", 524284, 300000))
        self.back(now=True, again=10, busy=lambda n: True, off=lambda n: "busy")
        self.assertLess(self.t, 20)
        self.assertTrue(self.note.exists())

    def test_the_log_always_says_that_it_looked(self):
        said = []
        self.back(say=said.append)
        self.assertEqual(said, ["swap after the game: there is no note from before it, so nothing is touched"])
        self.before()
        self.back(say=said.append)
        self.assertEqual(said[1:], ["swap after the game: its own still on: none"])
        self.before()
        self.on(("/dev/zram0", 786428, 587776))
        self.mem.write_text("MemAvailable:   800000 kB\n")
        self.back(say=said.append)
        self.assertEqual(said[2], "swap after the game: its own still on: /dev/zram0, 767 MB, 574 MB of it used")
        self.assertIn("swap left on by a game turned off (/dev/zram0, 767 MB", said[3])

    def test_the_note_stays_while_a_game_still_starts(self):
        self.before()
        self.back(running=lambda: ["bash"])                              # CartShelf closed under it, its swap not on yet
        swaps.note(str(self.note), str(self.swaps))
        self.on(("/dev/zram0", 524284, 0))
        self.back()
        self.assertEqual(self.offs, ["/dev/zram0"])

    def test_cartshelf_s_start_takes_over_what_it_was_closed_over(self):
        calls = []
        with mock.patch.object(setting, "here", return_value=True), mock.patch.object(swaps, "NOTE", str(self.note)), \
                mock.patch.object(swaps, "back", lambda **kw: calls.append(kw)):
            self.assertIsNone(setting.swaps_back(None, start=True))      # (no note: nothing starts)
            self.before()
            setting.swaps_back(None, start=True).join(5)
        self.assertEqual(len(calls), 1)

    def test_the_next_game_has_started(self):
        self.before()
        self.on(("/dev/zram0", 524284, 0))

        def running():
            self.note.unlink()
            self.note.write_text(HEAD + " ")
            os.utime(self.note, (1, 1))
            return []
        self.assertEqual((self.back(running=running), self.offs), ([], []))

    def test_no_note_or_a_broken_one_nothing(self):
        self.on(("/dev/zram0", 524284, 0))
        self.assertEqual(self.back(), [])
        self.note.write_text("")
        self.assertEqual((self.back(), self.offs), ([], []))


if __name__ == "__main__":
    unittest.main()
