"""The SP's volume keys (owner, 2026-11-28: "when I hit the volume key in game it keeps going after I let go"): a tap is one step and a hold
repeats until let go, whichever of the press and release handlers triggerhappy runs first. device/knulli/volume-key.sh under sh with made-up
volume-button / volume-button-release (as Knulli's: the held file, the first step, repeats while the held file is there); nothing real runs."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "device" / "knulli" / "volume-key.sh"
SH = shutil.which("sh")
BUTTON = """#!/bin/sh
# made-up Knulli volume-button: makes its held file, one step, then a step every 0.1 s after 0.4 s while the held file is there
sleep "${START_DELAY:-0}"
echo $$ > "$CARTSHELF_HELD"
echo "$1" >> "$STEPS"
sleep 0.4
while [ -f "$CARTSHELF_HELD" ]; do echo "$1" >> "$STEPS"; sleep 0.1; done
"""
RELEASE = """#!/bin/sh
rm -f "$CARTSHELF_HELD"
"""


@unittest.skipUnless(SH, "no sh")
class VolumeKeys(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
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
                        CARTSHELF_VOLUME_BUTTON=str(bin_ / "volume-button"), CARTSHELF_VOLUME_BUTTON_RELEASE=str(bin_ / "volume-button-release"))
        self.addCleanup(self.held.unlink, missing_ok=True)       # (stops a made-up volume-button left running, if a test failed)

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
        self.key("release").wait(10)                             # let go while the press still waits its tenth of a second
        p.wait(10)
        self.assertEqual(self.settle(), 1)
        self.assertFalse(self.held.exists())

    def test_a_tap_whose_release_ran_first_is_one_step(self):
        """The reported bug: the release handler ran before the press's own, and volume-button repeated on and on."""
        self.key("release").wait(10)
        p = self.key("voldown")
        p.wait(10)
        self.assertEqual(self.settle(), 1)
        self.assertFalse(self.held.exists())
        self.assertEqual(self.settle(0.6), 1)                    # and stays one

    def test_held_it_repeats_until_let_go(self):
        p = self.key("volup")
        time.sleep(1.3)
        held = self.count()
        self.assertGreaterEqual(held, 3)                         # Knulli's own repeat while held
        self.key("release").wait(10)
        p.wait(10)
        stopped = self.settle(0.3)
        self.assertEqual(self.settle(0.8), stopped)              # no step after the release (one may have been on its way)
        self.assertLessEqual(stopped - held, 1)

    def test_a_tap_long_after_the_last_release(self):
        self.key("release").wait(10)
        time.sleep(0.5)                                          # an old release: not this tap's
        p = self.key("volup")
        time.sleep(0.9)
        self.assertGreaterEqual(self.count(), 2)                 # so it is held, and repeats
        self.key("release").wait(10)
        p.wait(10)

    def test_a_stale_held_file_doesnt_end_the_wait(self):
        """SP operator, 2026-11-28: a held file left over (the old bug, or the brightness branch's) ended the wait at once; the release then
        removed it before volume-button made its own, which it then repeated on. volume-button slow to start makes that sure here."""
        self.env["START_DELAY"] = "0.3"
        self.held.write_text("stale")
        p = self.key("volup")
        time.sleep(0.2)                                          # still down at the press's 0.1 s check; let go while volume-button starts
        self.key("release").wait(10)
        p.wait(10)
        self.assertEqual(self.settle(1.2), 1)
        self.assertFalse(self.held.exists())

    def test_the_release_rule_is_knullis_too(self):
        self.held.write_text("1")
        self.key("release").wait(10)
        self.assertFalse(self.held.exists())                      # Knulli's volume-button-release ran
        self.assertFalse(Path(self.env["CARTSHELF_KEY_DOWN"]).exists())
        self.assertTrue(Path(self.env["CARTSHELF_KEY_UP"]).exists())


if __name__ == "__main__":
    unittest.main()
