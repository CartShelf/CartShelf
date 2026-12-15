"""A muted SP started at volume 80 (owner, 2026-12-02: "Yes, fix it"), then at a stale 85 (2026-12-04). Knulli's S27audioconfig stop
saves `knulli-audio getSystemVolume` into knulli.conf at shutdown, and when that prints nothing audio.volume is saved blank; a blank one
starts at 80. device/knulli/custom.sh now reads the live volume itself at shutdown ("stop") into <data>/volume.shutdown and, only
when the stored value is blank, puts that back at the next boot, stored and live; with no reading it starts quiet (0), never louder.
(The first fix used <data>/volume.last, written only when CartShelf changed the volume: Knulli's own keys and menu left it behind.)
On a fake handheld: a folder as /userdata, fake Knulli tools, a fake python3; never a real device."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "device" / "knulli"
BASH = shutil.which("bash")


def posix(p) -> str:
    p = str(p)
    if os.name == "nt" and len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:].replace("\\", "/")
    return p


TOOLS = {
    # knulli.conf as a folder of files, one per key: missing / empty file = blank
    "knulli-settings-get": 'cat "$FAKE/conf/$1" 2>/dev/null\n',
    "knulli-settings-set": 'printf "%s" "$2" > "$FAKE/conf/$1"; echo "$1 $2" >> "$FAKE/sets"\n',
    # getSystemVolume: $FAKE/live.N for the Nth read if there is one, else $FAKE/live (missing = prints nothing)
    "knulli-audio": ('case "$1" in getSystemVolume)\n'
                     '  n=$(cat "$FAKE/reads" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$FAKE/reads"\n'
                     '  f="$FAKE/live.$n"; [ -f "$f" ] || f="$FAKE/live"; cat "$f" 2>/dev/null ;;\n'
                     '*) echo "$*" >> "$FAKE/audio" ;; esac\n'),
    "emulationstation-standalone": 'echo es >> "$FAKE/es"\n',
    "python3": 'case "$1" in -c) exit 0 ;; esac; echo started >> "$FAKE/es"; exit 0\n',
}


@unittest.skipUnless(BASH, "needs bash")
class BootRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.u, self.fake, self.bin = self.tmp / "userdata", self.tmp / "fake", self.tmp / "bin"
        self.data = self.u / "system" / "cartshelf"
        for d in (self.data / "app", self.fake / "conf", self.bin, self.tmp / "t"):
            d.mkdir(parents=True)
        (self.data / "app" / "main.py").write_text("print()\n")
        for name, body in TOOLS.items():
            f = self.bin / name
            f.write_bytes(("#!/bin/bash\n" + body).encode())
            f.chmod(0o755)
        self.conf("system.es.atstartup", "0")

    def conf(self, key, value):
        (self.fake / "conf" / key).write_bytes(value.encode())

    def saved_at_shutdown(self, value):
        (self.data / "volume.shutdown").write_bytes(value.encode())

    def env(self):
        return {**os.environ, "CARTSHELF_USERDATA": posix(self.u), "FAKE": posix(self.fake),
                "PATH": posix(self.bin) + ":" + os.environ.get("PATH", ""), "CARTSHELF_KNULLI_BIN": posix(self.bin),
                "CARTSHELF_KNULLI_AUDIO": posix(self.bin / "knulli-audio"), "CARTSHELF_TMP": posix(self.tmp / "t")}

    def log(self):
        return (self.data / "boot.log").read_text() if (self.data / "boot.log").exists() else ""

    def boot(self):
        subprocess.run([BASH, posix(K / "custom.sh"), "start"], env=self.env(), capture_output=True, text=True, timeout=60)
        for _ in range(300):                                     # CartShelf's start runs in the background
            if (self.fake / "es").exists():
                break
            time.sleep(0.1)
        stored = (self.fake / "conf" / "audio.volume")
        audio = (self.fake / "audio").read_text() if (self.fake / "audio").exists() else ""
        return (stored.read_text() if stored.exists() else None), audio, self.log()

    def shut_down(self):
        subprocess.run([BASH, posix(K / "custom.sh"), "stop"], env=self.env(), capture_output=True, text=True, timeout=60)
        f = self.data / "volume.shutdown"
        return f.read_bytes() if f.exists() else None

    # -- at boot --
    def test_blank_with_0_at_shutdown_comes_back_0(self):
        self.conf("audio.volume", "")                            # what Knulli's shutdown save wrote
        self.saved_at_shutdown("0\n")
        stored, audio, log = self.boot()
        self.assertEqual(stored, "0")                            # stored ...
        self.assertIn("setSystemVolume 0", audio)                # ... and live (Knulli had started it at 80)
        self.assertIn("set to 0, as it was at shutdown", log)
        self.assertFalse((self.data / "volume.shutdown").exists())   # used up: one boot only

    def test_blank_with_another_level_at_shutdown(self):
        self.saved_at_shutdown("45\n")                          # the SP's sighting of 2026-12-02: 45 saved blank too
        stored, audio, log = self.boot()
        self.assertEqual(stored, "45")
        self.assertIn("setSystemVolume 45", audio)

    def test_blank_with_no_reading_starts_quiet(self):
        self.conf("audio.volume", "")
        stored, audio, log = self.boot()
        self.assertEqual(stored, "0")
        self.assertIn("setSystemVolume 0", audio)
        self.assertIn("not read at shutdown, so quiet", log)

    def test_a_stale_volume_last_is_never_used(self):
        """2026-12-04: the SP was at 0 (Knulli's keys), volume.last still said 85, and it started at 85 for ~33 s."""
        (self.data / "volume.last").write_bytes(b"85\n")
        stored, audio, log = self.boot()
        self.assertEqual(stored, "0")
        self.assertNotIn("85", audio)

    def test_a_stored_value_is_never_changed_and_the_reading_is_used_up(self):
        self.conf("audio.volume", "30")
        self.saved_at_shutdown("0\n")
        stored, audio, log = self.boot()
        self.assertEqual((stored, audio), ("30", ""))
        self.assertFalse((self.data / "volume.shutdown").exists())   # never taken at a later boot

    def test_a_damaged_reading_starts_quiet(self):
        for bad in ("", "loud\n", "250\n", "-5\n"):
            with self.subTest(bad=bad):
                for f in ("es", "audio", "sets"):
                    (self.fake / f).unlink(missing_ok=True)
                self.conf("audio.volume", "")
                self.saved_at_shutdown(bad)
                stored, audio, log = self.boot()
                self.assertEqual((stored, audio.strip()), ("0", "setSystemVolume 0"))

    def test_also_when_cartshelf_is_turned_off_at_power_on(self):
        (self.data / "disable").write_text("")                  # EmulationStation at boot: still the user's volume
        self.saved_at_shutdown("0\n")
        stored, audio, log = self.boot()
        self.assertEqual(stored, "0")

    # -- at shutdown --
    def test_shutdown_saves_the_live_volume(self):
        for live, want in (("0\n", b"0\n"), ("85\n", b"85\n"), ("150\n", b"100\n")):
            with self.subTest(live=live):
                (self.fake / "live").write_text(live)
                self.assertEqual(self.shut_down(), want)
        self.assertIn("shutdown: the volume is 0", self.log())
        self.assertFalse((self.fake / "es").exists())            # stop starts nothing
        self.assertFalse((self.data / "volume.shutdown.tmp").exists())

    def test_shutdown_tries_again_when_it_answers_nothing(self):
        (self.fake / "live.1").write_text("")
        (self.fake / "live.2").write_text("")
        (self.fake / "live.3").write_text("35\n")
        self.assertEqual(self.shut_down(), b"35\n")

    def test_unreadable_at_shutdown_leaves_no_reading(self):
        self.saved_at_shutdown("85\n")                          # (an older one: gone, so the next boot is quiet, not 85)
        self.assertIsNone(self.shut_down())
        self.assertIn("couldn't be read", self.log())
        self.assertEqual((self.fake / "reads").read_text().strip(), "3")

    def test_the_whole_night(self):
        """Muted by Knulli's own keys (CartShelf never saw it), Knulli saves blank at shutdown: the next boot is still 0."""
        (self.fake / "live").write_text("0\n")
        self.shut_down()
        self.conf("audio.volume", "")
        stored, audio, log = self.boot()
        self.assertEqual(stored, "0")
        self.assertIn("setSystemVolume 0", audio)


class NotFromCartShelf(unittest.TestCase):
    """The volume isn't kept by CartShelf's own changes any more (System > Display & Sound > Volume, the in-game menu): the
    shutdown reading covers every way it can change."""

    def test_the_slider_writes_no_file(self):
        from cartshelf import device
        with tempfile.TemporaryDirectory() as tmp:
            d = device.Device(Path(tmp), live=False)
            d.live = True                                        # (a handheld's device, without running anything)
            d.run = mock.Mock(return_value="")
            d.conf = SimpleNamespace(set=mock.Mock(), get=lambda k, default=None: default)
            d.set_volume(0)
            self.assertEqual(list(Path(tmp).iterdir()), [])
            d.run.assert_called_once()

    def test_the_backup_leaves_it_out(self):
        from cartshelf import backup
        self.assertNotIn("volume.shutdown", getattr(backup, "FILES", ()))


if __name__ == "__main__":
    unittest.main()
