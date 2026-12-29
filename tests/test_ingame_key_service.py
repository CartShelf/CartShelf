"""Knulli's key service has each button device open once, however many games were played (SP 4, 2026-12-29: 143 times after 15 hours; one
press of a volume key started 143 key handlers). A made-up `thd` (a real process, real open files, /proc read as on the handheld) opens
the pad's node once more after every round, as Knulli's udev rule makes the real one do; nothing real is touched."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf.ingame import key_service as K
from cartshelf.ingame import setting

THD = """
import os, sys
files = {}
for line in sys.stdin:
    what, path = line.split()
    if what == "add":
        files.setdefault(path, []).append(os.open(path, os.O_RDONLY))
    elif what == "remove" and files.get(path):
        os.close(files[path].pop(0))
    print("ok", flush=True)
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "needs /proc")
class KeyService(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(os.path.realpath(tmp.name))
        self.dev = self.dir / "input"
        self.dev.mkdir()
        self.lines, self.taken, self.is_down, self.presses, self.grabbed, self.is_free = [], [], False, [], [], True
        K._asked.clear()
        self.thd = subprocess.Popen(["thd", "-c", THD, "--socket", "/made/up.socket"], executable=sys.executable,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)
        self.pidfile = self.dir / "thd.pid"
        self.pidfile.write_text(f"{self.thd.pid}\n")
        for name in ("event0", "event1"):
            (self.dev / name).touch()
            self.ask("add", self.dev / name)

    def stop(self):
        self.thd.stdin.close()
        self.thd.wait(20)
        self.thd.stdout.close()

    def ask(self, what, path):
        self.thd.stdin.write(f"{what} {path}\n")
        self.thd.stdin.flush()
        self.assertEqual(self.thd.stdout.readline().strip(), "ok")

    def game(self):
        """The button layer takes the pad's node away and makes it again; udev hands it to thd once more."""
        pad = self.dev / "event1"
        pad.unlink()
        pad.touch()
        self.ask("add", pad)

    def take(self, socket, path, times):
        self.assertTrue(self.grabbed[-1])                                             # nobody hears a press that comes just now
        self.taken.append((socket, os.path.basename(path), times))
        for _ in range(times):
            self.ask("remove", path)

    def tidy(self, **kw):
        args = dict(down=lambda path: self.is_down, take=self.take, pidfile=str(self.pidfile), dev=str(self.dev), ear=lambda path: self, sleep=self.nap)
        return K.tidy(self.lines.append, **{**args, **kw})

    def pressed(self):
        """(the test is its own Ear)"""
        return bool(self.presses and self.presses.pop(0))

    def alone(self, on):
        self.grabbed.append(on)
        return self.is_free

    def close(self):
        self.grabbed.append(False)

    def nap(self, s):
        pass

    def times(self):
        """How many handlers one key press of each device would start."""
        found = K.listening(self.thd.pid, dev=str(self.dev))
        return {os.path.basename(p): n for p, n in found.items()}

    def test_many_short_games_leave_one(self):
        for _ in range(60):
            self.game()
            self.assertEqual(self.times()["event1"], 2)
            self.assertTrue(self.tidy())
            self.assertEqual(self.times(), {"event0": 1, "event1": 1})

    def test_a_handheld_that_has_many_already(self):
        for _ in range(142):
            self.game()
        self.assertEqual(self.times(), {"event0": 1, "event1": 143})
        self.assertTrue(self.tidy())
        self.assertEqual(self.times(), {"event0": 1, "event1": 1})
        self.assertEqual(sum(n for _s, _d, n in self.taken), 142)
        self.assertLessEqual(max(n for _s, _d, n in self.taken), K.BATCH)             # never many at once: each takes the kernel 50 ms
        self.assertEqual(self.lines, ["key service: listened to event1 143 times, now 1"])
        self.assertFalse(self.grabbed[-1])
        self.assertFalse(any(os.readlink(f"/proc/{self.thd.pid}/fd/{n}").endswith(K.GONE)
                             for n in os.listdir(f"/proc/{self.thd.pid}/fd")))         # the one left is today's node

    def test_somebody_pressing_buttons_is_waited_for(self):
        for _ in range(40):
            self.game()
        self.presses = [False, False, False, True]                                     # quiet once, then a press
        self.assertIs(self.tidy(), False)
        self.assertEqual(self.times()["event1"], 41 - K.BATCH)
        self.assertTrue(self.tidy())
        self.assertEqual(self.times()["event1"], 1)

    def test_a_slow_service_is_never_asked_for_too_many(self):
        """The command ends (or is given up) before thd has let go: what was asked for still counts, whenever it goes."""
        for _ in range(12):
            self.game()
        late = []

        def slow(socket, path, times):
            late.append((path, times))
            raise subprocess.TimeoutExpired("th-cmd", 5)
        for _ in range(6):
            self.assertIs(self.tidy(take=slow), False)
        self.assertEqual(sum(n for _p, n in late), 12)                                # of 13: one always stays
        self.assertEqual(self.times()["event1"], 13)
        self.assertFalse(self.grabbed[-1])
        self.grabbed.append(True)
        for path, n in late:
            self.take("", path, n)
        self.assertTrue(self.tidy())
        self.assertEqual(self.times()["event1"], 1)

    def test_after_goes_on_until_one_is_left(self):
        answers, naps = [False] * 40 + [True], []
        K.after(self.lines.append, sleep=naps.append, one=lambda say: answers.pop(0))
        self.assertEqual((answers, len(naps)), ([], 41))

    def test_the_same_trouble_is_said_once(self):
        def one(say):
            say("key service: x couldn't be asked")
            return False
        K.after(self.lines.append, sleep=lambda s: None, one=one)
        self.assertEqual(len(self.lines), 1)

    def test_only_keys_count_as_a_press(self):
        r, w = os.pipe()
        os.set_blocking(r, False)
        ear = K.Ear(str(self.dir / "none"))
        self.assertFalse(ear.pressed())
        ear.fd = r
        os.write(w, K.EVENT.pack(0, 0, 3, 2, 17) + K.EVENT.pack(0, 0, 0, 0, 0))       # a stick that drifts
        self.assertFalse(ear.pressed())
        os.write(w, K.EVENT.pack(0, 0, 1, 304, 1))
        self.assertTrue(ear.pressed())
        self.assertFalse(ear.pressed())
        ear.close()
        os.close(w)

    def test_nothing_to_do_does_nothing(self):
        self.assertTrue(self.tidy())
        self.assertEqual((self.taken, self.lines), ([], []))

    def test_a_key_that_is_down_is_waited_for(self):
        self.game()
        self.is_down = True
        naps = []

        def nap(s):
            naps.append(s)
            self.is_down = len(naps) < 3
        K.after(self.lines.append, sleep=nap, one=lambda say: self.tidy())
        self.assertEqual(naps, [K.WAIT_S, K.AGAIN_S, K.AGAIN_S])
        self.assertEqual(self.times()["event1"], 1)

    def test_a_hidden_pad_is_left_alone(self):
        """The next game has begun: whether a key is down can't be asked."""
        self.game()
        self.assertIsNone(self.tidy(down=lambda path: None))
        self.assertEqual(self.times()["event1"], 2)
        naps = []
        K.after(self.lines.append, sleep=naps.append, one=lambda say: None)
        self.assertEqual(len(naps), K.AWAY_N)                                    # and it doesn't ask for ever

    def test_a_pad_another_program_holds_is_left_alone(self):
        self.game()
        self.is_free = False
        self.assertIsNone(self.tidy())
        self.assertEqual(self.taken, [])

    def test_a_service_that_does_not_answer(self):
        self.game()

        def broken(*a):
            raise FileNotFoundError("th-cmd")
        self.assertTrue(self.tidy(take=broken))
        self.assertIn("couldn't be asked", self.lines[0])
        self.assertEqual(self.times()["event1"], 2)

    def test_no_service_or_another_program_with_its_number(self):
        self.pidfile.write_text(f"{os.getpid()}\n")
        self.assertIsNone(K.service(pidfile=str(self.pidfile)))
        self.assertTrue(self.tidy())
        self.assertIsNone(K.service(pidfile=str(self.dir / "none")))
        self.assertEqual(self.taken, [])

    def test_held_when_it_cannot_be_asked(self):
        self.assertIsNone(K.held(str(self.dev / "event9")))
        self.assertIsNone(K.held(str(self.dev / "event1")))                           # (a plain file: no keys to ask for)

    def test_the_command(self):
        with mock.patch.object(K.subprocess, "run") as run:
            K.remove("/s", "/dev/input/event1", 3)
        self.assertEqual(run.call_args[0][0], [K.TH_CMD, "--socket", "/s", "--remove"] + ["/dev/input/event1"] * 3)

    def test_only_on_the_handheld_and_on_its_own_thread(self):
        with mock.patch.object(setting, "here", return_value=False):
            self.assertIsNone(setting.one_listener(object()))
        with mock.patch.object(setting, "here", return_value=True), mock.patch.object(K, "after") as after:
            th = setting.one_listener(object())
            th.join(20)
        self.assertEqual(after.call_count, 1)


if __name__ == "__main__":
    unittest.main()
