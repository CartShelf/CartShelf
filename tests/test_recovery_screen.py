"""CartShelf never falls back to EmulationStation by itself (owner 2026-12-15: "if it falls out of CartShelf, it'll just reboot
CartShelf instead of going back to EmulationStation"; his pick on the card: a recovery screen). custom.sh: crashes start CartShelf
again; still failing, the recovery screen CartShelf drew ahead (fail-recover / fail-badstart .bgrx) and the buttons read from
/dev/input: any button or a minute = CartShelf again, a held button = EmulationStation this time only (not at the next power-on).
On a fake handheld (tests/test_es_behind.py's): the fake python3 answers the button reader from $FAKE/keys. The reader itself runs
for real against FIFOs standing in for /dev/input/event*."""
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_es_behind as eb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CUSTOM = ROOT / "device" / "knulli" / "custom.sh"

# The fake CartShelf of test_es_behind, plus "-I": the button reader (next line of $FAKE/keys; "fail" = no answer, exit 1)
FAKE_PY = eb.FAKE_PY.replace(
    'case "$1" in -c) exit 0 ;;',
    'case "$1" in -I) echo reader >> "$FAKE/readers"; k=$(head -n 1 "$FAKE/keys"); sed -i \'1d\' "$FAKE/keys"\n'
    '\t[ "$k" = fail ] && exit 1; echo "$k"; exit 0 ;;\n-c) exit 0 ;;')


@unittest.skipUnless(eb.BASH and os.name != "nt", "needs bash")
class Recovery(eb.Boot):
    def setUp(self):
        super().setUp()
        (self.bin / "python3").write_bytes(FAKE_PY.encode())
        self.fb_sys = self.tmp / "fb0"
        self.fb_sys.mkdir()
        (self.fb_sys / "virtual_size").write_text("4,2\n")
        (self.fb_sys / "bits_per_pixel").write_text("32\n")
        self.fb = self.tmp / "fb"
        for kind in ("recover", "badstart", "update"):
            (self.data / f"fail-{kind}.bgrx").write_bytes(kind[:1].encode() * 32)
        (self.fake / "keys").write_text("")

    def env(self, **extra):
        return super().env(CARTSHELF_FB_SYS=eb.posix(self.fb_sys), CARTSHELF_FB=eb.posix(self.fb), CARTSHELF_CRASH_PAUSE="0",
                           CARTSHELF_FAIL_WAIT="0", CARTSHELF_RECOVER_WAIT="1", **extra)

    def keys(self, *answers):
        (self.fake / "keys").write_text("".join(f"{a}\n" for a in answers))

    def readers(self):
        f = self.fake / "readers"
        return len(f.read_text().split()) if f.exists() else 0

    def test_crashes_end_on_the_recovery_screen_then_cartshelf_again(self):
        self.plan("ok 139", "ok 139", "ok 139", "ok 139", "ok 0")
        self.keys("again", "timeout")
        self.boot(CARTSHELF_CRASH_MAX="2")
        self.assertEqual(self.starts(), 5)
        self.assertEqual(self.readers(), 2)                    # after 3 crashes; once tried again, the next crash goes straight back
        self.assertEqual(self.fb.read_bytes(), b"r" * 32)      # the recovery screen was on the framebuffer
        log = self.log()
        self.assertIn("recovery screen, again: starting it again", log)
        self.assertIn("recovery screen, timeout: starting it again", log)
        self.assertIn("CartShelf closed (exit 0): starting EmulationStation", log)   # Exit to EmulationStation: on purpose only
        self.assertEqual((self.fake / "conf" / "system.es.atstartup").read_text(), "0")

    def test_a_held_button_is_emulationstation_this_time_only(self):
        self.plan("ok 139", "ok 139")
        self.keys("es")
        self.boot(CARTSHELF_CRASH_MAX="1")
        self.assertEqual(self.starts(), 2)
        self.assertIn("a held button: EmulationStation this time", self.log())
        self.assertEqual((self.fake / "conf" / "system.es.atstartup").read_text(), "0")   # CartShelf again at the next power-on

    def test_never_started_is_the_badstart_screen(self):
        self.plan("die 1", "ok 0")
        self.keys("again")
        self.boot()
        self.assertEqual(self.starts(), 2)
        self.assertEqual(self.fb.read_bytes(), b"b" * 32)

    def test_no_reader_waits_the_minute_then_cartshelf_again(self):
        self.plan("ok 139", "ok 0")
        self.keys("fail")
        t0 = time.monotonic()
        self.boot(CARTSHELF_CRASH_MAX="0")
        self.assertEqual(self.starts(), 2)
        self.assertGreaterEqual(time.monotonic() - t0, 0.9)
        self.assertIn("recovery screen, timeout", self.log())

    def test_no_screen_is_as_before(self):
        (self.data / "fail-recover.bgrx").unlink()             # a CartShelf from before the recovery screens
        self.plan("ok 139")
        self.boot(CARTSHELF_CRASH_MAX="0")
        self.assertEqual(self.readers(), 0)
        self.assertIn("closed (exit 139): starting EmulationStation", self.log())

    def test_a_power_off_that_never_came_is_cartshelf_again(self):
        (self.tmp / "t" / "shutdown.please").write_text("")
        self.plan("ok 0", "ok 0")
        self.boot(until=lambda s: s.starts() >= 2 and (s.fake / "es").exists(), CARTSHELF_FLAG_WAIT="0")
        self.assertEqual(self.starts(), 2)
        self.assertIn("still on a minute after power off / restart: starting CartShelf again", self.log())


def reader_source() -> str:
    s = CUSTOM.read_text(encoding="utf-8")
    a = s.index("RECOVER_KEYS='") + len("RECOVER_KEYS='")
    return s[a:s.index("'", a)]


EV = struct.Struct("llHHi")


def ev(typ, code, val):
    return EV.pack(0, 0, typ, code, val)


@unittest.skipUnless(hasattr(os, "mkfifo"), "needs FIFOs")
class Reader(unittest.TestCase):
    """The real button reader (python3 -I -S), FIFOs as /dev/input/event0 and event1."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        for n in ("event0", "event1"):
            os.mkfifo(self.dir / n)
        (self.dir / "mice").write_text("")                    # not an event node

    def run_reader(self, feed=None, wait="1.5", hold="0.4"):
        p = subprocess.Popen([sys.executable, "-I", "-S", "-c", reader_source(), wait, hold, str(self.dir)],
                             stdout=subprocess.PIPE, text=True)
        writers = []
        if feed:
            def go():
                fds = {}
                for _ in range(100):                       # the reader opens the FIFOs; then a writer can open without blocking
                    try:
                        fds = {n: os.open(self.dir / n, os.O_WRONLY | os.O_NONBLOCK) for n in ("event0", "event1")}
                        break
                    except OSError:
                        time.sleep(0.02)
                writers.extend(fds.values())
                for node, data, pause in feed:
                    time.sleep(pause)
                    os.write(fds[node], data)
            t = threading.Thread(target=go)
            t.start()
        out, _ = p.communicate(timeout=20)
        if feed:
            t.join()
            for fd in writers:
                os.close(fd)
        return out.strip()

    def test_nothing_pressed(self):
        self.assertEqual(self.run_reader(wait="0.3"), "timeout")

    def test_a_press(self):
        self.assertEqual(self.run_reader([("event1", ev(1, 305, 1) + ev(0, 0, 0), 0.1), ("event1", ev(1, 305, 0), 0.1)]), "again")

    def test_a_held_button(self):
        self.assertEqual(self.run_reader([("event0", ev(1, 304, 1), 0.1)], wait="5"), "es")

    def test_volume_power_and_menu_dont_count(self):
        feed = [("event0", ev(1, c, v), 0.02) for c in (114, 115, 116, 312) for v in (1, 0)]
        feed.append(("event0", ev(3, 17, -1), 0.02))         # a stick / hat move isn't a press either
        self.assertEqual(self.run_reader(feed, wait="0.6"), "timeout")

    def test_no_input_nodes(self):
        for n in ("event0", "event1"):
            (self.dir / n).unlink()
        p = subprocess.run([sys.executable, "-I", "-S", "-c", reader_source(), "1", "1", str(self.dir)], capture_output=True)
        self.assertEqual((p.returncode, p.stdout), (3, b""))


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for cls in (Recovery, Reader):   # Recovery's own tests only (Boot's run in test_es_behind, without recovery screens)
        suite.addTests(cls(n) for n in sorted(vars(cls)) if n.startswith("test_"))
    return suite


if __name__ == "__main__":
    unittest.main()
