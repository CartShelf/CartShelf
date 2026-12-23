"""The SP's volume keys (owner, 2026-11-28: "when I hit the volume key in game it keeps going after I let go"): a tap is one step and a hold
repeats until let go, whichever of the press and release handlers triggerhappy runs first. device/knulli/volume-key.sh under sh with made-up
volume-button / volume-button-release (as Knulli's: the held file, the first step, repeats while the held file is there); nothing real runs."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "volume-key.sh"
SH = shutil.which("sh")
LONG = 30.0          # s: a wait that ends as soon as its answer is there; this long only on a loaded PC (full suites)
BUTTON = """#!/bin/sh
# made-up Knulli volume-button: makes its held file, one step, then a step every 0.1 s after 0.4 s while the held file is there;
# STEPS.end once it has stopped (the test reads that, not a guess of how long a loaded PC takes)
sleep "${START_DELAY:-0}"
echo $$ > "$CARTSHELF_HELD"
echo "$1" >> "$STEPS"
sleep 0.4
while [ -f "$CARTSHELF_HELD" ]; do echo "$1" >> "$STEPS"; sleep 0.1; done
{ : > "$STEPS.end"; } 2> /dev/null
"""
RELEASE = """#!/bin/sh
rm -f "$CARTSHELF_HELD"
"""


@unittest.skipUnless(SH, "no sh")
class VolumeKeys(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.remove_when_done, tmp)
        d = Path(tmp.name)
        bin_ = d / "bin"
        bin_.mkdir()
        for name, body in (("volume-button", BUTTON), ("volume-button-release", RELEASE)):
            (bin_ / name).write_bytes(body.encode())
            os.chmod(bin_ / name, 0o755)
        self.steps, self.held = d / "steps", d / "held"
        self.env = dict(os.environ, STEPS=str(self.steps), CARTSHELF_HELD=str(self.held), CARTSHELF_BRI_MARK=str(d / "mark"),
                        CARTSHELF_BRI_OLD_MARK=str(d / "old-mark"), CARTSHELF_BRI_LOOP=str(d / "loop"),
                        CARTSHELF_KEY_DOWN=str(d / "down"), CARTSHELF_KEY_UP=str(d / "up"),
                        CARTSHELF_VOLUME_BUTTON=str(bin_ / "volume-button"), CARTSHELF_VOLUME_BUTTON_RELEASE=str(bin_ / "volume-button-release"),
                        CARTSHELF_CLOCK=str(d / "clock"), CARTSHELF_LEVEL_BAR=str(d / "level-bar"),
                        CARTSHELF_PROC=str(d / "proc"), CARTSHELF_LEVEL_NOTE=str(d / "level-note"),
                        CARTSHELF_INPUTS=str(d / "no-inputs"))           # (never this PC's own keyboard)
        # The handlers' clock is a file here (CARTSHELF_CLOCK): which handler ran first decides, never how long this PC takes to start
        # a shell (33-72 ms idle, past the script's 0.3 s TAP window under load: the "6 != 1" flake of 2026-12-02). On the SP
        # triggerhappy starts both handlers at the same moment and dash starts in a few ms.
        self.clock = d / "clock"
        self.clock.write_bytes(b"100000\n")

    def tick(self, cs):
        """The handlers' clock moves on by cs hundredths of a second."""
        self.clock.write_bytes(f"{int(self.clock.read_text()) + cs}\n".encode())

    @staticmethod
    def remove_when_done(tmp):
        """The folder goes once the scripts' own background jobs are done with it: the release's job (the RetroArch note) may still
        be running as a test ends, and a made-up volume-button repeats while its held file is
        there (full suite 2026-12-03: "The directory is not empty"). The held file goes first, so a repeat left running stops."""
        held = Path(tmp.name) / "held"
        end = time.monotonic() + 10
        while True:
            held.unlink(missing_ok=True)
            try:
                tmp.cleanup()
                return
            except OSError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.1)

    def until(self, check, wait=LONG):
        end = time.monotonic() + wait
        while time.monotonic() < end and not check():
            time.sleep(0.05)
        return check()

    def key(self, what):
        return subprocess.Popen([SH, str(SCRIPT), what], env=self.env)

    def count(self) -> int:
        return len(self.steps.read_text().split()) if self.steps.exists() else 0

    def settle(self, seconds=1.0):
        time.sleep(seconds)
        return self.count()

    def test_a_tap_is_one_step(self):
        p = self.key("volup")
        time.sleep(0.05)
        self.key("release").wait(LONG)                           # let go while the press still waits its tenth of a second
        p.wait(LONG)
        self.assertEqual(self.settle(), 1)
        self.assertFalse(self.held.exists())

    def test_a_tap_whose_release_ran_first_is_one_step(self):
        """The reported bug: the release handler ran before the press's own, and volume-button repeated on and on."""
        self.key("release").wait(LONG)
        p = self.key("voldown")
        p.wait(LONG)
        self.assertEqual(self.settle(), 1)
        self.assertFalse(self.held.exists())
        self.assertEqual(self.settle(0.6), 1)                    # and stays one

    def test_held_it_repeats_until_let_go(self):
        p = self.key("volup")
        self.assertTrue(self.until(lambda: self.count() >= 3))   # Knulli's own repeat while held
        self.key("release").wait(LONG)
        # counted when the release has finished (its held file is gone), not when it was asked for: under load the release's own
        # start takes a while, and the key counts as held until then (that flaked ~1 in 4 runs, 2026-12-01)
        self.assertFalse(self.held.exists())
        let_go = self.count()
        p.wait(LONG)
        # counted once the made-up volume-button has seen its held file gone and stopped (its end mark), not after a fixed 0.3 s:
        # on a loaded PC a step already on its way could land later than that. (Full suite 2026-12-04, 3357 s: the 10 s wait for
        # the third step above ran out; each step there is a new sh / sleep process, slow to start under that load: waits are LONG.)
        self.assertTrue(self.until((self.steps.parent / "steps.end").exists))
        stopped = self.count()
        self.assertEqual(self.settle(0.8), stopped)              # no step after the release ...
        self.assertLessEqual(stopped - let_go, 1)                # ... but the one that may already have been on its way

    def test_a_lost_release_ends_by_itself(self):
        """SP 1, 2026-12-22: the release never came and volume-button repeated for two hours."""
        self.env["CARTSHELF_HOLD_MAX"] = "1.5"
        p = self.key("voldown")
        p.wait(LONG)
        self.assertTrue(self.until(lambda: self.count() >= 3))           # it repeats ...
        self.assertTrue(self.until((self.steps.parent / "steps.end").exists))      # ... and is let go
        self.assertFalse(self.held.exists())
        self.assertFalse(Path(self.env["CARTSHELF_KEY_DOWN"]).exists())

    def test_the_kernel_says_no_key_is_down(self):
        """Ended as soon as the look at the input devices says so, long before the limit; a newer press is left alone."""
        look = self.steps.parent / "look"
        look.write_bytes(b"#!/bin/sh\nexit 0\n")
        os.chmod(look, 0o755)
        self.env["CARTSHELF_PYTHON"] = str(look)
        t = time.monotonic()
        self.key("voldown").wait(LONG)
        self.assertTrue(self.until((self.steps.parent / "steps.end").exists))
        self.assertLess(time.monotonic() - t, 14)
        self.assertFalse(self.held.exists())

    def test_the_look_itself(self):
        """KEYS_UP with made-up devices: ends 0 soon after the key is up, waits while it is down, 3 when nothing answers."""
        code = SCRIPT.read_text(encoding="utf-8").split("KEYS_UP='", 1)[1].split("'\n", 1)[0]
        fake = ("import fcntl, sys, time\nt0 = time.monotonic()\nup = float(sys.argv.pop())\n"
                "def ioctl(fd, c, b):\n    assert c == 0x80604518\n"
                "    if time.monotonic() - t0 < up: b[14] = 4\nfcntl.ioctl = ioctl\n")
        d = self.steps.parent / "inputs"
        d.mkdir()

        def run(up, limit="6"):
            t = time.monotonic()
            rc = subprocess.run([sys.executable, "-I", "-S", "-c", fake + code, str(d), limit, str(up)]).returncode
            return rc, time.monotonic() - t
        self.assertEqual(run(0)[0], 3)
        (d / "event0").write_bytes(b"")
        rc, took = run(0)
        self.assertEqual(rc, 0)
        self.assertLess(took, 5)
        self.assertGreater(run(1.5)[1], 1.5)
        self.assertGreater(run(99, "2")[1], 2.0)

    def test_ordinary_presses_never_start_python(self):
        look, asked = self.steps.parent / "look", self.steps.parent / "asked"
        look.write_bytes(f"#!/bin/sh\n: > '{asked}'\n".encode())
        os.chmod(look, 0o755)
        self.env["CARTSHELF_PYTHON"] = str(look)
        for _ in range(3):
            self.key("volup").wait(LONG)                         # still down at its check: it would repeat
            self.key("release").wait(LONG)
            self.tick(100)
        time.sleep(1.5)
        self.assertFalse(asked.exists())

    def test_the_limit_of_an_older_press_doesnt_end_a_newer_one(self):
        self.env["CARTSHELF_HOLD_MAX"] = "1.5"
        self.key("volup").wait(LONG)
        self.key("release").wait(LONG)
        self.assertTrue(self.until((self.steps.parent / "steps.end").exists))
        self.tick(100)
        self.env["CARTSHELF_HOLD_MAX"] = "30"
        self.key("volup").wait(LONG)
        time.sleep(1.8)                                                  # past the first press's limit
        self.assertTrue(self.held.exists())
        self.key("release").wait(LONG)

    def test_a_tap_long_after_the_last_release(self):
        self.key("release").wait(LONG)
        self.tick(50)                                            # an old release (0.5 s before): not this press's
        p = self.key("volup")
        self.assertTrue(self.until(lambda: self.count() >= 2))   # so it is held, and repeats
        self.key("release").wait(LONG)
        p.wait(LONG)

    def test_a_stale_held_file_doesnt_end_the_wait(self):
        """SP operator, 2026-11-28: a held file left over (the old bug, or the brightness branch's) ended the wait at once; the release then
        removed it before volume-button made its own, which it then repeated on. volume-button slow to start makes that sure here."""
        self.env["START_DELAY"] = "0.3"
        self.held.write_text("stale")
        p = self.key("volup")
        time.sleep(0.2)                                          # still down at the press's 0.1 s check; let go while volume-button starts
        self.key("release").wait(LONG)
        p.wait(LONG)
        self.assertEqual(self.settle(1.2), 1)
        self.assertFalse(self.held.exists())

    def test_the_release_rule_is_knullis_too(self):
        self.held.write_text("1")
        self.key("release").wait(LONG)
        self.assertFalse(self.held.exists())                      # Knulli's volume-button-release ran
        self.assertFalse(Path(self.env["CARTSHELF_KEY_DOWN"]).exists())
        self.assertTrue(Path(self.env["CARTSHELF_KEY_UP"]).exists())


NC = """#!/bin/sh
# made-up GNU netcat: what it was asked and what it was given
{ echo "$*"; cat; echo; } >> "$SENT"
"""
AUDIO = """#!/bin/sh
[ "$1" = getSystemVolume ] && echo "${VOLUME_SAYS:-65}"
"""
LIGHT = """#!/bin/sh
case "$1" in
	get) cat "$LIGHT_FILE" ;;
	set) echo "$2" > "$LIGHT_FILE" ;;
esac
"""


class LevelInARetroArchGame(VolumeKeys):
    """Owner, 2026-12-01: "Build N1": in a RetroArch game, the level once as RetroArch's own message after the key is let go (SHOW_MSG over
    its UDP commands, through GNU netcat: the SP's sh is dash, no /dev/udp). Made-up nc / knulli-audio / brightness; nothing is sent."""

    def setUp(self):
        super().setUp()
        d = Path(self.env["STEPS"]).parent
        bin_ = d / "bin"
        for name, body in (("nc", NC), ("knulli-audio", AUDIO), ("brightness", LIGHT)):
            (bin_ / name).write_bytes(body.encode())
            os.chmod(bin_ / name, 0o755)
        self.sent, light = d / "sent", d / "light"
        light.write_text("127\n")                                # 50 %
        self.env.update(SENT=str(self.sent), LIGHT_FILE=str(light), CARTSHELF_NC=str(bin_ / "nc"),
                        CARTSHELF_AUDIO=str(bin_ / "knulli-audio"), CARTSHELF_RA_CHECK="true", CARTSHELF_NOTE_SETTLE="0",
                        PATH=str(bin_) + os.pathsep + os.environ.get("PATH", ""))

    def messages(self, wait=3.0) -> list:
        end = time.monotonic() + wait
        while time.monotonic() < end and not self.sent.exists():
            time.sleep(0.05)
        time.sleep(0.3)                                          # (a second one, if there were one, would be here by now)
        if not self.sent.exists():
            return []
        lines = [ln for ln in self.sent.read_text().splitlines() if ln]
        return [(lines[i], lines[i + 1]) for i in range(0, len(lines) - 1, 2)]

    def test_a_volume_tap_shows_the_volume_once(self):
        p = self.key("volup")
        p.wait(LONG)
        self.key("release").wait(LONG)
        self.assertEqual(self.messages(), [("-u -n -c -w 1 127.0.0.1 55355", "SHOW_MSG Volume 65%")])

    def test_a_held_key_shows_only_its_last_level(self):
        p = self.key("voldown")
        time.sleep(0.9)                                          # Knulli's repeat runs; nothing is sent while held
        self.assertFalse(self.sent.exists())
        self.key("release").wait(LONG)
        p.wait(LONG)
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 65%"])

    def test_menu_and_volume_shows_the_brightness(self):
        self.env["VOLUME_SAYS"] = "Volume: 30 %"                 # (not this one: brightness)
        b, v = self.key("briup"), self.key("volup")              # triggerhappy runs both for MENU + Vol+
        time.sleep(0.15)                                         # a tap: let go before the brightness repeats (0.4 s)
        self.key("release").wait(LONG)
        b.wait(LONG)
        v.wait(LONG)
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Brightness 55%"])   # 50 % -> one step up

    def test_the_volume_answer_is_read_like_cartshelf_reads_it(self):
        self.env["VOLUME_SAYS"] = "Volume: 30 %"
        self.key("volup").wait(LONG)
        self.key("release").wait(LONG)
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 30%"])

    def process(self, pid, argv):
        """A made-up /proc entry: pid's cmdline, NUL-separated as the kernel gives it."""
        d = Path(self.env["CARTSHELF_PROC"]) / str(pid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")

    def tap(self, what="volup"):
        self.key(what).wait(LONG)
        self.key("release").wait(LONG)

    def mark(self, text):
        """The watcher's mark as the SP's watcher writes it (LF; write_text would add a CR on Windows)."""
        Path(self.env["CARTSHELF_LEVEL_BAR"]).write_bytes(text.encode())

    def note(self, want, wait=3.0):
        """The release's count line ("skipped N sent M"), once it says `want` (or what it says after `wait`)."""
        path = Path(self.env["CARTSHELF_LEVEL_NOTE"])
        end = time.monotonic() + wait
        while True:
            got = path.read_text().strip() if path.exists() else None
            if got == want or time.monotonic() > end:
                return got

    def test_cartshelfs_level_card_replaces_the_message(self):
        """Manager, 2026-12-04: while the in-game watcher can show its card (its pid in the mark), RetroArch's message is left out."""
        self.process(4242, ["python3", "-S", "-m", "cartshelf.ingame.watcher", "--data", "/userdata/system/x"])
        self.mark("4242\n")
        self.tap()
        self.assertEqual(self.messages(wait=1.0), [])
        self.assertEqual(self.count(), 1)                        # the volume itself still changed (Knulli's volume-button)
        self.assertEqual(self.note("skipped 1 sent 0"), "skipped 1 sent 0")      # (the SP test's check: machine-readable)
        self.tap("voldown")
        self.assertEqual(self.note("skipped 2 sent 0"), "skipped 2 sent 0")

    def test_the_count_line_counts_what_was_sent_too(self):
        self.tap()
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 65%"])
        self.assertEqual(self.note("skipped 0 sent 1"), "skipped 0 sent 1")
        Path(self.env["CARTSHELF_LEVEL_NOTE"]).write_bytes(b"garbled\n")
        self.sent.unlink()
        self.tap()
        self.messages()
        self.assertEqual(self.note("skipped 0 sent 1"), "skipped 0 sent 1")      # (a damaged line starts again from 0)

    def test_a_mark_left_by_a_watcher_that_is_gone_silences_nothing(self):
        self.mark("4243\n")                                      # (killed with -9: no /proc entry)
        self.tap()
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 65%"])
        self.assertEqual(self.note("skipped 0 sent 1"), "skipped 0 sent 1")

    def test_a_mark_whose_pid_is_another_process_now_silences_nothing(self):
        self.process(4244, ["sleep", "1"])                       # (the pid reused)
        self.mark("4244\n")
        self.tap()
        self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 65%"])

    def test_a_garbled_mark_silences_nothing(self):
        for text in ("", "abc\n", "../4242\n"):
            with self.subTest(text=text):
                self.process(4242, ["python3", "-m", "cartshelf.ingame.watcher"])
                self.mark(text)
                self.sent.unlink(missing_ok=True)
                self.tap()
                self.assertEqual([m for _, m in self.messages()], ["SHOW_MSG Volume 65%"])

    def test_the_mark_also_covers_the_brightness_message(self):
        self.process(4242, ["python3", "-S", "-m", "cartshelf.ingame.watcher"])
        self.mark("4242\n")
        b, v = self.key("briup"), self.key("volup")
        time.sleep(0.15)
        self.key("release").wait(LONG)
        b.wait(LONG)
        v.wait(LONG)
        self.assertEqual(self.messages(wait=1.0), [])
        self.assertEqual(self.note("skipped 1 sent 0"), "skipped 1 sent 0")

    def test_the_mark_is_the_watchers_own_path(self):
        text = SCRIPT.read_text(encoding="utf-8")
        from cartshelf.ingame import watcher
        self.assertIn("CARD=${CARTSHELF_LEVEL_BAR:-%s}" % watcher.LEVEL_BAR_MARK, text)

    def test_nothing_outside_a_retroarch_game(self):
        self.env["CARTSHELF_RA_CHECK"] = "false"                 # a port, a standalone emulator, CartShelf itself
        self.key("volup").wait(LONG)
        self.key("release").wait(LONG)
        self.assertEqual(self.messages(wait=1.0), [])
        self.assertTrue(Path(self.env["CARTSHELF_KEY_UP"]).exists())   # the release itself did its work
        self.assertFalse(Path(self.env["CARTSHELF_LEVEL_NOTE"]).exists())   # (no count without a RetroArch game)

    def test_the_count_line_is_where_the_sp_test_reads_it(self):
        text = SCRIPT.read_text()
        self.assertIn("NOTE=${CARTSHELF_LEVEL_NOTE:-/var/run/cartshelf-level-note}", text)


if __name__ == "__main__":
    unittest.main()
