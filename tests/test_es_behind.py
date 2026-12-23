"""EmulationStation never behind CartShelf (owner 2026-12-10: "emu station should not run ever behind cartshelf"). SP 1 that day:
CartShelf segfaulted (exit 139), custom.sh started EmulationStation as its fall-back, and CartShelf was then started from ES's Ports
menu, so ES (~73 MB) and the emulatorlauncher running CartShelf.sh (~24 MB) stayed resident under CartShelf and a big port.
Now: a crash after the start-up screen starts CartShelf again (CRASH_MAX in CRASH_S, then ES as before: never a black screen); a
stop on purpose (kill) starts it again once no game runs; a second copy waits for the first; CartShelf.sh started from ES hands over
to custom.sh (takeover), which stops ES. On a fake handheld only: a folder as /userdata, fake python3 / Knulli tools / pidof."""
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

# The fake CartShelf: each start takes the next line of $FAKE/plan ("ok N": its start-up screen, then exit N; "die N": exit N
# before it) and adds a line to $FAKE/starts. "-c": the pygame check. "-S": custom.sh's lock look ($FAKE/held = another holds it).
FAKE_PY = r'''#!/bin/bash
case "$1" in -c) exit 0 ;; -S) [ -f "$FAKE/held" ] && exit 0; exit 1 ;; esac
echo start >> "$FAKE/starts"
line=$(head -n 1 "$FAKE/plan"); sed -i '1d' "$FAKE/plan"
set -- $line
case "$1" in
ok) mkdir -p "$DATA_DIR/update"; cp "$DATA_DIR/update/.start" "$DATA_DIR/update/ok-0.9.4"; exit "$2" ;;
die) exit "$2" ;;
esac
exit 0
'''
TOOLS = {
    "knulli-settings-get": 'cat "$FAKE/conf/$1" 2>/dev/null\n',
    "knulli-settings-set": 'printf "%s" "$2" > "$FAKE/conf/$1"\n',
    "knulli-audio": 'exit 0\n',
    "emulationstation-standalone": 'echo es >> "$FAKE/es"\n',
    "pidof": '[ "$1" = emulationstation ] && [ -f "$FAKE/es_running" ] && { echo 1; exit 0; }; exit 1\n',
    "setsid": '"$@"\n',
}


def posix(p) -> str:
    p = str(p)
    if os.name == "nt" and len(p) > 1 and p[1] == ":":
        p = "/" + p[0].lower() + p[2:].replace("\\", "/")
    return p


@unittest.skipUnless(BASH and os.name != "nt", "needs bash")
class Boot(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.u, self.fake, self.bin = self.tmp / "userdata", self.tmp / "fake", self.tmp / "bin"
        self.data = self.u / "system" / "cartshelf"
        self.proc = self.tmp / "proc"
        for d in (self.data / "app" / "cartshelf", self.fake / "conf", self.bin, self.tmp / "t", self.proc):
            d.mkdir(parents=True)
        (self.data / "app" / "main.py").write_text("print()\n")
        (self.data / "app" / "cartshelf" / "__init__.py").write_text('__version__ = "0.9.4"\n')
        for name, body in {**TOOLS, "python3": FAKE_PY[len("#!/bin/bash\n"):]}.items():
            f = self.bin / name
            f.write_bytes(("#!/bin/bash\n" + body).encode())
            f.chmod(0o755)
        (self.fake / "conf" / "system.es.atstartup").write_text("0")
        (self.fake / "starts").write_text("")

    def plan(self, *lines):
        (self.fake / "plan").write_text("".join(f"{x}\n" for x in lines))

    def env(self, **extra):
        return {**os.environ, "CARTSHELF_USERDATA": posix(self.u), "FAKE": posix(self.fake), "DATA_DIR": posix(self.data),
                "PATH": posix(self.bin) + ":" + os.environ.get("PATH", ""), "CARTSHELF_KNULLI_BIN": posix(self.bin),
                "CARTSHELF_KNULLI_AUDIO": posix(self.bin / "knulli-audio"), "CARTSHELF_TMP": posix(self.tmp / "t"),
                "CARTSHELF_PROC": posix(self.proc), "CARTSHELF_FREE_POLL": "1", **extra}

    def log(self):
        f = self.data / "boot.log"
        return f.read_text() if f.exists() else ""

    def starts(self):
        return len((self.fake / "starts").read_text().split())

    def boot(self, until=lambda s: (s.fake / "es").exists(), **extra):
        subprocess.run([BASH, posix(K / "custom.sh"), "start"], env=self.env(**extra), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        for _ in range(300):                                   # the start loop runs in the background
            if until(self):
                break
            time.sleep(0.1)

    def game(self, pid, *argv):
        d = self.proc / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        return d

    def test_a_crash_after_its_screen_starts_it_again_then_es(self):
        self.plan("ok 139", "ok 139", "ok 0")
        self.boot()
        self.assertEqual(self.starts(), 3)
        self.assertIn("ended with an error (exit 139): starting it again (1 of 3)", self.log())
        self.assertIn("CartShelf closed (exit 0): starting EmulationStation", self.log())   # Exit to EmulationStation: as before

    def test_crashes_again_and_again_still_end_in_es(self):
        self.plan("ok 139", "ok 139", "ok 139")
        self.boot(CARTSHELF_CRASH_MAX="2")
        self.assertEqual(self.starts(), 3)
        self.assertIn("closed (exit 139): starting EmulationStation", self.log())
        self.assertEqual((self.fake / "conf" / "system.es.atstartup").read_text(), "1")     # and at the next power-on

    def test_a_crash_before_its_screen_is_es_at_once(self):
        self.plan("die 139")
        self.boot()
        self.assertEqual(self.starts(), 1)
        self.assertIn("starting EmulationStation", self.log())

    def test_a_kill_starts_it_again_once_no_game_runs(self):
        g = self.game(300, "bash", "/userdata/roms/ports/Game.sh")
        self.game(301, "python3", "-I", "/userdata/system/cartshelf-operator/seq.py", "/userdata/roms/ports/Game.sh")
        self.game(302, "ffmpeg", "-i", "/userdata/roms/ports/videos/Game.mp4")
        self.plan("ok 143", "ok 0")
        self.boot(until=lambda s: "it starts again once no game runs" in s.log())
        time.sleep(2.5)
        self.assertEqual(self.starts(), 1)                       # the game still runs: no CartShelf beside it, no ES either
        self.assertFalse((self.fake / "es").exists())
        shutil.rmtree(g)                                         # (the key helper and a stray ffmpeg are no games)
        for _ in range(100):
            if (self.fake / "es").exists():
                break
            time.sleep(0.1)
        self.assertEqual(self.starts(), 2)

    def test_a_kill_in_the_menu_starts_it_again_at_once(self):
        # out of memory in the menu (137), or stopped by hand (143): nothing to wait for
        self.game(301, "python3", "-I", "/userdata/system/cartshelf/app/main.py")
        self.game(302, "ffmpeg", "-i", "/userdata/roms/ports/videos/Game.mp4")
        for code in ("137", "143"):
            with self.subTest(code):
                (self.fake / "starts").write_text("")
                (self.fake / "es").unlink(missing_ok=True)
                self.plan("ok " + code, "ok 0")
                t = time.monotonic()
                self.boot(CARTSHELF_FREE_POLL="30")                # (one round of waiting would show)
                self.assertEqual(self.starts(), 2)
                self.assertLess(time.monotonic() - t, 15)
                self.assertIn(f"stopped (exit {code})", self.log())

    def test_the_hold_file(self):
        hold = self.tmp / "t" / "cartshelf.hold"
        hold.write_text("")
        self.plan("ok 137", "ok 0")
        self.boot(until=lambda s: "stopped (exit 137)" in s.log())
        time.sleep(2.5)
        self.assertEqual(self.starts(), 1)
        hold.unlink()
        for _ in range(100):
            if (self.fake / "es").exists():
                break
            time.sleep(0.1)
        self.assertEqual(self.starts(), 2)

    def test_a_second_copy_waits_for_the_first(self):
        (self.fake / "held").write_text("")
        self.plan("ok 77", "ok 0")
        self.boot(until=lambda s: "another CartShelf runs" in s.log())
        time.sleep(2.5)
        self.assertEqual(self.starts(), 1)
        (self.fake / "held").unlink()
        for _ in range(100):
            if (self.fake / "es").exists():
                break
            time.sleep(0.1)
        self.assertEqual(self.starts(), 2)

    def test_battery_saver_only_logged(self):
        # 2026-12-10: CartShelf's knulli_saver sets it at every start (sleep kept on unless Never sleep); custom.sh only logs it
        conf = self.fake / "conf"
        (conf / "system.batterysaver.extendedmode").write_text("suspend")
        (conf / "system.lid").write_text("suspend")
        self.plan("ok 0")
        self.boot()
        self.assertEqual((conf / "system.batterysaver.extendedmode").read_text(), "suspend")
        self.assertIn("battery saver at boot: mode= extendedmode=suspend lid=suspend", self.log())

    def test_takeover(self):
        (self.fake / "conf" / "system.es.atstartup").write_text("1")
        self.plan("ok 0")
        subprocess.run([BASH, posix(K / "custom.sh"), "takeover"], env=self.env(CARTSHELF_TAKEOVER_WAIT="0"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        self.assertIn("started from EmulationStation: it takes over", self.log())
        self.assertEqual((self.fake / "conf" / "system.es.atstartup").read_text(), "0")
        self.assertEqual(self.starts(), 1)

    def test_takeover_not_when_turned_off(self):
        (self.data / "disable").write_text("")
        subprocess.run([BASH, posix(K / "custom.sh"), "takeover"], env=self.env(CARTSHELF_TAKEOVER_WAIT="0"),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        self.assertEqual(self.starts(), 0)


@unittest.skipUnless(BASH and os.name != "nt", "needs bash")
class FromPorts(Boot):  # (Boot's tests run once: see load_tests)
    """CartShelf.sh (the Ports entry): with ES running and CartShelf's boot script there, it hands over and ends at once."""

    def ports(self, **extra):
        cs = self.tmp / "custom.sh"
        cs.write_text('#!/bin/bash\ncase "$1" in\ntakeover)\n\techo "$1" >> "$FAKE/takeover" ;;\nesac\n')
        return subprocess.run([BASH, posix(K / "CartShelf.sh")], env=self.env(CARTSHELF_CUSTOM_SH=posix(cs), **extra),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)

    def test_hands_over_when_es_runs(self):
        (self.fake / "es_running").write_text("")
        self.plan("ok 0")
        r = self.ports()
        self.assertEqual(r.returncode, 0)
        for _ in range(50):
            if (self.fake / "takeover").exists():
                break
            time.sleep(0.1)
        self.assertTrue((self.fake / "takeover").exists())
        self.assertEqual(self.starts(), 0)

    def test_without_es_or_turned_off_as_before(self):
        self.plan("ok 0", "ok 0")
        self.ports()
        self.assertEqual(self.starts(), 1)
        (self.fake / "es_running").write_text("")
        (self.data / "disable").write_text("")
        self.ports()
        self.assertEqual(self.starts(), 2)
        self.assertFalse((self.fake / "takeover").exists())

    def test_another_copy_is_no_error_for_es(self):
        self.plan("ok 77")
        self.assertEqual(self.ports().returncode, 0)


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(Boot))
    for name in loader.getTestCaseNames(FromPorts):
        if name not in vars(Boot):
            suite.addTest(FromPorts(name))
    suite.addTests(loader.loadTestsFromTestCase(TermIsAStop))
    return suite


if __name__ == "__main__":
    unittest.main()


class TermIsAStop(unittest.TestCase):
    """SP 2 2026-12-10: SDL turned SIGTERM into a quit and CartShelf ended with 0, which custom.sh read as "Exit to EmulationStation".
    main.py's own handler (set before pygame starts) ends it the same way but with 143: started again, never ES."""

    def run_py(self, code):
        env = {**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy", "PYGAME_HIDE_SUPPORT_PROMPT": "1"}
        return subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)

    @unittest.skipIf(os.name == "nt", "SIGTERM to itself")
    def test_with_pygame_a_quit_event_and_the_flag(self):
        r = self.run_py("import os, signal, main, pygame\n"
                        "main._term_handler(); pygame.init(); pygame.display.set_mode((8, 8))\n"
                        "os.kill(os.getpid(), signal.SIGTERM)\n"
                        "print(main._TERM[0], any(e.type == pygame.QUIT for e in pygame.event.get()))\n")
        self.assertEqual(r.stdout.split(), ["True", "True"], r.stderr)

    @unittest.skipIf(os.name == "nt", "SIGTERM to itself")
    def test_before_pygame_it_ends_with_143(self):
        r = self.run_py("import os, signal, main\nmain._term_handler()\nos.kill(os.getpid(), signal.SIGTERM)\nimport time; time.sleep(5)\n")
        self.assertEqual(r.returncode, 143)
