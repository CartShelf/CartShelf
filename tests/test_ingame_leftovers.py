"""leftovers.py: a game's processes still running after the game ended (G3 2026-12-04: SlayTheSpire2 left with ppid 1 after the
in-game menu's Quit) are found by the game's own mark in their environment and ended (TERM, then kill -9), never anything else."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame import leftovers  # noqa: E402

TOK = "4242-1234-777"
ME = 300


class FakeProc:
    def __init__(self):
        self.root = tempfile.mkdtemp()
        self.cwd = {}

    def add(self, pid, argv, env=(), ppid=1, cwd="", start=0, session=0):
        d = os.path.join(self.root, str(pid))
        os.makedirs(d, exist_ok=True)
        rest = ["0"] * 20
        rest[1] = str(session)                                 # (field 6: the session)
        rest[17] = str(start)                                  # (field 22: the start time, in clock ticks since boot)
        with open(os.path.join(d, "stat"), "w") as f:
            f.write(f"{pid} (x) S {ppid} " + " ".join(rest))
        with open(os.path.join(d, "cmdline"), "wb") as f:
            f.write(b"\0".join(a.encode() for a in argv) + (b"\0" if argv else b""))
        with open(os.path.join(d, "environ"), "wb") as f:
            f.write(b"\0".join(e.encode() for e in env) + b"\0")
        self.cwd[os.path.join(d, "cwd")] = cwd

    def gone(self, pid):
        shutil.rmtree(os.path.join(self.root, str(pid)), True)

    def readlink(self, path):
        if path in self.cwd and self.cwd[path]:
            return self.cwd[path]
        raise OSError(path)


class Leftovers(unittest.TestCase):
    def setUp(self):
        self.p = FakeProc()
        self.addCleanup(shutil.rmtree, self.p.root, True)
        self.app = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.app, True)
        os.makedirs(os.path.join(self.app, "cartshelf", "ingame"))
        Path(self.app, "cartshelf", "ingame", "leftovers.py").write_text("")
        mark = f"{leftovers.KEY}={TOK}"
        p = self.p
        p.add(1, ["/sbin/init"], [mark])
        p.add(ME - 1, ["/bin/bash", "/userdata/system/cartshelf/cartshelf-loop.sh"], ppid=1)      # the loop (a parent of ME)
        p.add(ME, ["python3", "-S", "-m", "cartshelf.ingame.leftovers", TOK], [mark], ppid=ME - 1)
        p.add(500, ["./SlayTheSpire2"], ["HOME=/userdata/system", mark])                     # the orphan
        p.add(501, ["/usr/bin/Xwayland", ":0"], [mark], ppid=502)
        p.add(502, ["weston", "--backend=fbdev"], [mark])
        p.add(503, ["/usr/bin/python3", "main.py"], ["X=1", mark], cwd="/roms/ports/somegame")       # a game's own main.py
        p.add(600, ["/usr/bin/python3", "main.py"], [mark], cwd=self.app)                      # CartShelf (never)
        p.add(601, ["python3", "-S", "-m", "cartshelf.ingame.watcher", "--data", "/d"], [mark])  # the watcher (never)
        p.add(602, ["/usr/sbin/dropbear", "-R"], [mark])                                       # SSH (never)
        p.add(603, ["/usr/bin/pipewire"], [mark])                                              # sound (never)
        p.add(604, ["/bin/bash", "/userdata/system/cartshelf-loop.sh"], [mark])                # a loop (never)
        p.add(700, ["./OtherGame"], [f"{leftovers.KEY}=4242-1234-778"])                        # another game's mark
        p.add(701, ["./NoMark"], ["HOME=/"])
        p.add(702, [], [mark])                                                                 # a zombie / kernel thread
        self.patch = mock.patch.object(leftovers.os, "readlink", p.readlink)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.run_dir = tempfile.mkdtemp()                      # (never the machine's own /run: its pidfiles name real pids)
        self.addCleanup(shutil.rmtree, self.run_dir, True)
        runs = mock.patch.object(leftovers, "RUN_DIRS", (self.run_dir,))
        runs.start()
        self.addCleanup(runs.stop)

    def test_system_daemons_a_game_hands_back_are_never_ended(self):
        """G3c 2026-12-04: StS2's port pauses Knulli's Bluetooth agent and its clean-up starts it again at the Quit
        (`setsid sh bt_agent.sh start` -> start-stop-daemon -m -p /var/run/bluetooth-agent.pid -> python
        /usr/bin/knulli-bluetooth-agent), all with the game's mark: the sweep ended the agent. Now a marked process in another
        session than the game's, one named in a pidfile, or one of Knulli's daemons by name is left running (and said so)."""
        mark = f"{leftovers.KEY}={TOK}"
        p = self.p
        for pid in (500, 501, 502, 503):
            p.gone(pid)
        p.add(500, ["./SlayTheSpire2"], [mark])                                            # the game's own orphan: ended
        p.add(8205, ["sh", "/roms/ports/sts2/bt_agent.sh", "start"], [mark], session=8205)       # setsid'd: its own session
        p.add(8450, ["sleep", "2"], [mark], session=8205)                                  # (its child: that session too)
        p.add(8449, ["/usr/bin/python", "/usr/bin/knulli-bluetooth-agent"], [mark], session=8205)
        p.add(8460, ["/usr/sbin/somed", "--daemon"], [mark])                               # in a pidfile, the game's session
        p.add(8470, ["/usr/bin/python", "/usr/bin/knulli-bluetooth-agent"], [mark])        # by name, the game's session
        with open(os.path.join(self.run_dir, "somed.pid"), "w") as f:
            f.write("8460\n")
        with open(os.path.join(self.run_dir, "broken.pid"), "w") as f:
            f.write("not a pid\n")
        kept = {}
        self.assertEqual(leftovers.find(TOK, p.root, me=ME, kept=kept), [(500, "SlayTheSpire2")])
        self.assertEqual(kept, {602: ("dropbear", "a system daemon"), 603: ("pipewire", "a system daemon"),   # (setUp's)
                                8205: ("sh", "its own session"), 8449: ("python", "a system daemon"),
                                8450: ("sleep", "its own session"), 8460: ("somed", "in a pidfile"),
                                8470: ("python", "a system daemon")})
        sent, kept = [], {}
        done = leftovers.sweep(TOK, p.root, kill=lambda pid, s: sent.append(pid), me=ME, grace=0.0, sleep=lambda s: None,
                               kept=kept)
        self.assertEqual([d[:3] for d in done], [(500, "SlayTheSpire2", "kill -9")])
        self.assertEqual(set(sent), {500})                                                 # nothing else signalled
        self.assertIn("; left running as system daemons: 602 dropbear (a system daemon), 603 pipewire (a system daemon), "
                      "8205 sh (its own session), 8449 python (a system daemon), 8450 sleep (its own session), "
                      "8460 somed (in a pidfile), 8470 python (a system daemon)",
                      leftovers.line(done, kept))

    def test_an_orphaned_game_binary_in_the_game_s_session_is_still_ended(self):
        """ppid 1 (re-parented to init) but in the game's session, not in a pidfile, not a daemon's name: it is the game's."""
        mark = f"{leftovers.KEY}={TOK}"
        with open(os.path.join(self.run_dir, "other.pid"), "w") as f:
            f.write("4242\n")
        self.p.gone(500)
        self.p.add(500, ["./SlayTheSpire2"], [mark], ppid=1, session=0)
        self.assertIn((500, "SlayTheSpire2"), leftovers.find(TOK, self.p.root, me=ME))

    def test_daemon_names(self):
        for argv, spared in ((["/usr/bin/python", "/usr/bin/knulli-bluetooth-agent"], True), (["bluetoothctl"], True),
                             (["/usr/bin/batocera-bluetooth-agent"], True), (["bluealsa-aplay"], True),
                             (["python3", "main.py"], False), (["./SlayTheSpire2"], False), (["sh", "-c", "x"], False),
                             (["/usr/bin/python", "/roms/ports/game/game.py"], False)):
            with self.subTest(argv=argv):
                self.assertEqual(leftovers._named_daemon(argv), spared)

    def test_finds_only_the_game_s_own_processes(self):
        self.assertEqual(leftovers.find(TOK, self.p.root, me=ME), [(500, "SlayTheSpire2"), (501, "Xwayland"), (502, "weston"),
                                                                    (503, "python3")])
        self.assertEqual(leftovers.find("", self.p.root, me=ME), [])
        self.assertEqual(leftovers.find(TOK, os.path.join(self.p.root, "nothing"), me=ME), [])
        self.assertEqual(leftovers.find("4242-1234", self.p.root, me=ME), [])                 # (the whole mark, not a prefix)

    def test_term_first_then_kill_9_to_what_is_left(self):
        sent = []

        def kill(pid, sig):
            sent.append((pid, sig))
            if sig == 15 and pid != 500:
                self.p.gone(pid)                       # weston, Xwayland, the game's python end on TERM; StS2 ignores it

        done = leftovers.sweep(TOK, self.p.root, kill=kill, me=ME, grace=0.3, sleep=lambda s: None)
        self.assertEqual(done, [(500, "SlayTheSpire2", "kill -9", "./SlayTheSpire2"), (501, "Xwayland", "TERM", "/usr/bin/Xwayland :0"),
                                (502, "weston", "TERM", "weston --backend=fbdev"), (503, "python3", "TERM", "/usr/bin/python3 main.py")])
        self.assertEqual([s for p, s in sent if p == 500], [18, 15, 9])
        self.assertEqual({p for p, _ in sent}, {500, 501, 502, 503})
        self.assertEqual(leftovers.sweep(TOK, self.p.root, kill=kill, me=ME, grace=0.3, sleep=lambda s: None),
                         [(500, "SlayTheSpire2", "kill -9", "./SlayTheSpire2")])   # (the fake doesn't end on kill -9: still found)

    def late_world(self):
        """/proc/uptime 1000 s; the game's long-running StS2 (started at 100 s) and a port's exit clean-up started 3 s ago."""
        with open(os.path.join(self.p.root, "uptime"), "w") as f:
            f.write("1000.00 3000.00\n")
        hz = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        for pid in list(os.listdir(self.p.root)):
            if pid.isdigit() and int(pid) in (500, 501, 502, 503):
                self.p.gone(int(pid))
        mark = f"{leftovers.KEY}={TOK}"
        self.p.add(500, ["./SlayTheSpire2"], [mark], start=100 * hz)
        self.p.add(8449, ["python3", "/roms/ports/sts2/pm_finish_helper.py", "--url=https://example.invalid/x?k=1", "--quiet"],
                   [mark], start=997 * hz)
        self.p.add(8205, ["sh", "-c", "sleep 1; true"], [mark], start=998 * hz)

    def test_one_started_in_the_game_s_exit_gets_time_to_end_by_itself(self):
        """Manager 2026-12-04 (G3c: 8203 sleep, 8205 sh, 8449 python got TERM at once at StS2's Quit): one started in the last
        few seconds first gets LATE_S to end on its own (a port's pm_finish clean-up can finish); the old one gets TERM at once;
        kill -9 at most LATE_S + GRACE_S after the start."""
        self.late_world()
        now = [0.0]
        sent = []

        def sleep(s):
            now[0] = round(now[0] + s, 6)
            if now[0] >= 0.5:
                self.p.gone(8205)                             # the clean-up's sh ends by itself after 0.5 s

        def kill(pid, sig):
            sent.append((round(now[0], 1), pid, sig))
            if sig == 15 and pid == 8449:
                self.p.gone(8449)
        done = leftovers.sweep(TOK, self.p.root, kill=kill, me=ME, sleep=sleep, clock=lambda: now[0])
        self.assertEqual([d[:3] for d in done], [(500, "SlayTheSpire2", "kill -9"), (8205, "sh", "ended by itself"),
                                                 (8449, "python3", "TERM")])
        self.assertEqual([(t, s) for t, p, s in sent if p == 500], [(0.0, 18), (0.0, 15), (4.0, 9)])     # TERM at once, kill -9
        self.assertEqual([(t, s) for t, p, s in sent if p == 8449], [(2.0, 18), (2.0, 15)])     # its TERM after LATE_S
        self.assertNotIn(8205, [p for _, p, _ in sent])                                   # never signalled
        self.assertLessEqual(max(t for t, _, _ in sent), leftovers.LATE_S + leftovers.GRACE_S)
        self.assertEqual(done[2][3], "python3 /roms/ports/sts2/pm_finish_helper.py <...> --quiet")    # (no web address)

    def test_without_late_ones_nothing_waits_longer(self):
        self.late_world()
        self.p.gone(8449)
        self.p.gone(8205)
        now = [0.0]
        done = leftovers.sweep(TOK, self.p.root, kill=lambda p, s: None, me=ME, sleep=lambda s: now.__setitem__(0, now[0] + s),
                               clock=lambda: now[0])
        self.assertEqual(done, [(500, "SlayTheSpire2", "kill -9", "./SlayTheSpire2")])
        self.assertAlmostEqual(now[0], leftovers.GRACE_S, delta=0.15)

    def test_the_log_line(self):
        long = ["python3", "/roms/ports/a-very-long-folder-name/and-a-long-script-name-too.py", "--with", "options"]
        self.assertEqual(len(leftovers._shown(long)), leftovers.CMD_CHARS)
        self.assertTrue(leftovers._shown(long).endswith("..."))
        self.assertEqual(leftovers._shown(["curl", "-H", "Authorization: x", "http://h/?a=b"]), "curl -H <...> <...>")
        self.assertEqual(leftovers.line([(1, "a", "TERM", "a -x"), (2, "b", "kill -9", ""), (3, "c", "TERM")]),
                         "the old game's processes still running after it ended: 1 a (TERM) [a -x], 2 b (kill -9), 3 c (TERM)")

    def test_nothing_left_sends_nothing(self):
        sent = []
        self.assertEqual(leftovers.sweep("no-such-game", self.p.root, kill=lambda p, s: sent.append(p), me=ME), [])
        self.assertEqual(sent, [])

    def test_the_mark_is_added_to_a_game_s_environment_only(self):
        self.assertEqual(leftovers.env_for({"A": "1"}, "t1"), {"A": "1", leftovers.KEY: "t1"})
        self.assertEqual(leftovers.env_for({"A": "1"}, None), {"A": "1"})
        a, b = leftovers.token(), leftovers.token()
        self.assertTrue(a.startswith(f"{os.getpid()}-"))
        self.assertNotIn("\0", a + b)

    def test_main(self):
        with mock.patch.object(leftovers, "sweep", return_value=[(500, "SlayTheSpire2", "kill -9")]), \
                mock.patch("builtins.print") as out:
            self.assertEqual(leftovers.main([TOK]), 0)
        self.assertIn("500 SlayTheSpire2 (kill -9)", out.call_args[0][0])
        with mock.patch.object(leftovers, "sweep", return_value=[]), mock.patch("builtins.print") as out:
            self.assertEqual(leftovers.main([TOK]), 0)
        out.assert_not_called()
        with mock.patch("sys.stderr"):
            self.assertEqual(leftovers.main([]), 2)
        with mock.patch.object(leftovers, "sweep", return_value=[]) as sw:
            self.assertEqual(leftovers.main(["--any"]), 0)
        sw.assert_called_once_with(leftovers.ANY, kept={})

    def test_any_mark_finds_an_old_game_left_by_a_crash(self):
        """Gift SP 3, 2026-12-14 (reproduced on SP 4): CartShelf crashed during Super Mario World; RetroArch kept running with
        ppid 1 in CartShelf's old session and EmulationStation drew into the same screen. --any ends every marked process,
        whichever game's mark and whichever session, never the spared ones, unmarked ones or an empty mark."""
        p = self.p
        p.add(800, ["/usr/bin/retroarch", "-L", "snes9x_libretro.so"], [f"{leftovers.KEY}=old-game-1"], session=4774)
        p.add(801, ["/usr/bin/python", "/usr/bin/emulatorlauncher", "-system", "snes"], [f"{leftovers.KEY}=old-game-1"],
              session=4774)
        p.add(802, ["/usr/bin/emulationstation"], ["HOME=/userdata"], session=4214)        # ES: no mark, never
        p.add(803, ["./Blank"], [f"{leftovers.KEY}="])                                     # an empty mark: not a game's
        got = leftovers.find(leftovers.ANY, p.root, me=ME)
        self.assertEqual(got, [(500, "SlayTheSpire2"), (501, "Xwayland"), (502, "weston"), (503, "python3"),
                               (700, "OtherGame"), (800, "retroarch"), (801, "python")])
        sent = []
        done = leftovers.sweep(leftovers.ANY, p.root, kill=lambda pid, s: sent.append((pid, s)), me=ME, grace=0.0,
                               sleep=lambda s: None, late=0)
        self.assertEqual({d[0] for d in done}, {500, 501, 502, 503, 700, 800, 801})
        import signal
        cont = getattr(signal, "SIGCONT", 18)
        self.assertIn((800, cont), sent)                                # (one the in-game menu froze gets CONT before TERM)
        self.assertFalse({pid for pid, _ in sent} & {1, ME, ME - 1, 600, 601, 602, 603, 604, 701, 702, 802, 803})
        self.assertEqual(leftovers.find("", p.root, me=ME), [])                  # (no token at all: nothing, as before)


class StayOpen(unittest.TestCase):
    """CartShelf's side ("Stay open"): the game it runs carries the mark; after the game, what still carries it is ended."""

    def test_the_game_s_environment_carries_the_mark_only_while_set(self):
        from cartshelf import launcher
        seen = []
        with mock.patch.object(launcher.subprocess, "call", lambda cmd, env=None, **k: (seen.append(env), 0)[1]):
            launcher.MARK[0] = "g1"
            try:
                self.assertEqual(launcher.run(["emulatorlauncher"]), (True, ""))
            finally:
                launcher.MARK[0] = None
            launcher.run(["emulatorlauncher"])
        self.assertEqual(seen[0].get(leftovers.KEY), "g1")
        self.assertNotIn(leftovers.KEY, seen[1])

    def test_end_leftovers(self):
        from cartshelf.ingame import setting
        calls = []
        self.assertEqual(setting.end_leftovers(None, sweep=lambda t: calls.append(t)), [])
        self.assertEqual(calls, [])                                         # no mark (a PC): nothing looked at
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            got = setting.end_leftovers("g1", sweep=lambda t: [(500, "SlayTheSpire2", "kill -9")])
        self.assertEqual(got, [(500, "SlayTheSpire2", "kill -9")])
        self.assertIn("500 SlayTheSpire2 (kill -9)", logs.output[0])
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            self.assertEqual(setting.end_leftovers("g1", sweep=lambda t: 1 / 0), [])      # CartShelf comes back anyway
        self.assertIn("weren't checked", logs.output[0])
        with mock.patch.object(setting, "here", return_value=False):        # end_old_games: a PC / dry run looks at nothing
            self.assertEqual(setting.end_old_games(object(), sweep=lambda t: calls.append(t)), [])
        self.assertEqual(calls, [])
        with mock.patch.object(setting, "here", return_value=True):
            with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
                got = setting.end_old_games(object(), sweep=lambda t: calls.append(t) or [(800, "retroarch", "TERM")])
            self.assertEqual(got, [(800, "retroarch", "TERM")])
            self.assertEqual(calls, [leftovers.ANY])
            self.assertIn("before the launch", logs.output[0])
            with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
                self.assertEqual(setting.end_old_games(object(), sweep=lambda t: 1 / 0), [])   # the launch goes on
            self.assertIn("weren't checked", logs.output[0])
        with mock.patch.object(setting, "here", return_value=False):
            self.assertIsNone(setting.game_mark(object()))
        with mock.patch.object(setting, "here", return_value=True):
            self.assertTrue(setting.game_mark(object()))

    def test_stop_waits_out_the_quit_s_close_sweep(self):
        """The watcher finishes a Quit's close sweep (TERM, 4 s, kill -9) before it ends on TERM: stop() waits longer than that."""
        from cartshelf.ingame import procs, setting
        import inspect
        sweep_s = procs.PORT_WAIT_S + procs.CLOSE_WAIT_S                 # (a port: its launcher's time first)
        self.assertEqual(inspect.signature(procs.close).parameters["wait_s"].default, procs.CLOSE_WAIT_S)
        self.assertGreater(setting.STOP_WAIT_S, sweep_s + 1)
        waits = []

        class Proc:
            returncode = 0

            def terminate(self):
                pass

            def wait(self, timeout=None):
                waits.append(timeout)
        setting.stop(Proc(), clear=lambda: self.fail("cleared after a clean end"))
        self.assertEqual(waits, [setting.STOP_WAIT_S])


if __name__ == "__main__":
    unittest.main()
