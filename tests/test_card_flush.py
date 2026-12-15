"""custom.sh stop flushes the games card (owner, 2026-12-05: "Yes, check + harden"): Knulli's halt ends with `umount -a -r -f` on
the exFAT-through-FUSE card, so after the volume reading, stop syncs and fsyncs a CartShelf file on the card (fuse-exfat then writes
the card's metadata). When CartShelf asked for the shutdown itself, it waits (5 s at most) until CartShelf's lock is free.
On a fake handheld: a folder as /userdata, a fake knulli-audio, this Python as python3; never a real device. Made-up data only."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "device" / "knulli"
BASH = shutil.which("bash")
try:
    import fcntl
except ImportError:
    fcntl = None


def posix(p) -> str:
    p = str(p)
    if os.name == "nt" and len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:].replace("\\", "/")
    return p


@unittest.skipUnless(BASH, "needs bash")
class StopFlushesTheCard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.u, self.bin, self.t = self.tmp / "userdata", self.tmp / "bin", self.tmp / "t"
        self.data = self.u / "system" / "cartshelf"
        for d in (self.data / "app", self.bin, self.t):
            d.mkdir(parents=True)
        (self.data / "app" / "main.py").write_text("print()\n")
        self.tool("knulli-audio", 'case "$1" in getSystemVolume) echo 35 ;; esac\n')
        self.tool("python3", f'exec "{posix(sys.executable)}" "$@"\n')

    def tool(self, name, body):
        f = self.bin / name
        f.write_bytes(("#!/bin/bash\n" + body).encode())
        f.chmod(0o755)

    def stop(self, **env):
        e = {**os.environ, "CARTSHELF_USERDATA": posix(self.u), "PATH": posix(self.bin) + ":/usr/bin:/bin",
             "CARTSHELF_KNULLI_BIN": posix(self.bin), "CARTSHELF_KNULLI_AUDIO": posix(self.bin / "knulli-audio"),
             "CARTSHELF_TMP": posix(self.t), **env}
        began = time.monotonic()
        r = subprocess.run([BASH, posix(K / "custom.sh"), "stop"], env=e, capture_output=True, text=True, timeout=60)
        log = (self.data / "boot.log").read_text() if (self.data / "boot.log").exists() else ""
        return r.returncode, log, time.monotonic() - began

    def test_volume_first_then_the_flush(self):
        (self.data / "state.json").write_text('{"made": "up"}')
        code, log, _ = self.stop()
        self.assertEqual(code, 0)
        self.assertEqual((self.data / "volume.shutdown").read_text(), "35\n")    # the volume logic as it was
        self.assertLess(log.index("the volume is 35"), log.index("flushing the card"))
        # the fsync ran (Linux, like the handheld); Windows can't fsync a file opened read-only: there it says so, and syncs
        self.assertEqual("didn't work" in log, os.name == "nt")
        self.assertEqual((self.data / "state.json").read_text(), '{"made": "up"}')   # read-only: never changed

    def test_without_python_a_plain_sync_and_a_log_line(self):
        (self.bin / "python3").unlink()
        code, log, _ = self.stop()
        self.assertEqual(code, 0)
        self.assertIn("the card flush didn't work (plain sync only)", log)

    def test_no_flag_no_wait(self):
        (self.data / "cartshelf.lock").write_text("")
        if fcntl is not None:                          # a lock someone holds: it would be waited for, with a flag
            held = open(self.data / "cartshelf.lock", "w")
            self.addCleanup(held.close)
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code, log, took = self.stop(CARTSHELF_EXIT_WAIT="30")
        self.assertLess(took, 20)                      # a shutdown CartShelf didn't ask for (Knulli's menu, SSH) never waits

    @unittest.skipUnless(fcntl, "the lock needs fcntl (the handheld has it)")
    def test_waits_for_cartshelf_to_close_when_it_asked(self):
        (self.data / "state.json").write_text("{}")
        (self.t / "shutdown.please").write_text("")
        lock = open(self.data / "cartshelf.lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)            # CartShelf still running...
        import threading
        threading.Timer(1.0, lock.close).start()                     # ...and closing after a second
        code, log, took = self.stop(CARTSHELF_EXIT_WAIT="5")
        self.assertGreaterEqual(took, 0.9)
        self.assertLess(took, 4.5)
        self.assertNotIn("didn't work", log)

    @unittest.skipUnless(fcntl, "the lock needs fcntl (the handheld has it)")
    def test_a_cartshelf_that_never_closes_is_waited_for_at_most_the_limit(self):
        (self.data / "state.json").write_text("{}")
        (self.t / "restart.please").write_text("")
        lock = open(self.data / "cartshelf.lock", "w")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code, log, took = self.stop(CARTSHELF_EXIT_WAIT="1")
        self.assertEqual(code, 0)
        self.assertLess(took, 4)
        self.assertNotIn("didn't work", log)                         # flushed anyway


if __name__ == "__main__":
    unittest.main()
