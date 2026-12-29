"""gamelog.py (every game's own log + crash report on the handheld) and crash_report.py (one zip under 10 MB), 2026-12-21."""
import json
import os
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest import mock

from cartshelf import crash_report, gamelog, launcher

HERE = os.path.dirname(os.path.abspath(__file__))
GAMELOG = os.path.join(os.path.dirname(HERE), "cartshelf", "gamelog.py")


def cfg(data, days=7, profile="rg_sp", dry=False):
    return SimpleNamespace(data_dir=data, game_log_days=days, profile=profile, dry_run=dry, demo=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.pattern = os.path.join(self.data, "core_pattern")
        self.cores = os.path.join(self.data, "cores")
        os.makedirs(self.cores)
        with open(self.pattern, "w") as f:
            f.write(os.path.join(self.cores, "core.%e") + "\n")
        gamelog.PATTERN_FILE = self.pattern
        os.environ["CARTSHELF_DEV_NOLOG"] = "1"

    def tearDown(self):
        gamelog.PATTERN_FILE = None
        self.tmp.cleanup()

    def runs(self):
        root = os.path.join(self.data, gamelog.FOLDER)
        return sorted(os.path.join(root, n) for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)))


class WrapTest(Base):
    def game(self):
        return SimpleNamespace(title="Super Game", system=SimpleNamespace(id="gba"), path="/userdata/roms/gba/x.zip")

    def test_wraps_on_the_handheld_and_keeps_cwd(self):
        cmd = launcher.Command(["emulatorlauncher", "-system", "gba", "-rom", "/userdata/roms/gba/x.zip"])
        cmd.cwd = "/somewhere"
        with mock.patch("cartshelf.game_memory.handheld", return_value=True):
            out = gamelog.wrap(cfg(self.data), self.game(), cmd)
        self.assertIsInstance(out, launcher.Command)
        self.assertEqual(out.cwd, "/somewhere")
        self.assertEqual(out[1:3], ["-S", GAMELOG])
        self.assertEqual(out[out.index("--") + 1:], list(cmd))
        self.assertIn("--keep", out)
        self.assertEqual(out[out.index("--title") + 1], "Super Game")
        with mock.patch("cartshelf.game_memory.handheld", return_value=True):
            self.assertIs(gamelog.wrap(cfg(self.data), self.game(), out), out)     # never twice

    def test_not_wrapped(self):
        cmd = ["emulatorlauncher", "-rom", "x"]
        with mock.patch("cartshelf.game_memory.handheld", return_value=True):
            self.assertIs(gamelog.wrap(cfg(self.data, days=0), self.game(), cmd), cmd)
            self.assertIs(gamelog.wrap(cfg(self.data, dry=True), self.game(), cmd), cmd)
            link = [launcher.OPEN_URI, "steam://run/1"]
            self.assertIs(gamelog.wrap(cfg(self.data), self.game(), link), link)
        with mock.patch("cartshelf.game_memory.handheld", return_value=False):
            self.assertIs(gamelog.wrap(cfg(self.data), self.game(), cmd), cmd)

    def test_pad_args_still_found_and_dropped(self):
        cmd = ["emulatorlauncher", "-p1index", "0", "-p1guid", "g", "-system", "gba"]
        with mock.patch("cartshelf.game_memory.handheld", return_value=True):
            out = gamelog.wrap(cfg(self.data), self.game(), cmd)
        self.assertIn("-p1index", out)
        plain = [a for i, a in enumerate(out) if not launcher._is_pad_arg(out, i)]
        self.assertEqual(plain[plain.index("--") + 1:], ["emulatorlauncher", "-system", "gba"])

    def test_off_keeps_old_logs_for_the_default_days(self):
        self.assertEqual(gamelog.prune_days(cfg(self.data, days=0)), gamelog.DEFAULT_DAYS)
        self.assertEqual(gamelog.prune_days(cfg(self.data, days=3)), 3)

    def test_days_setting(self):
        self.assertEqual(gamelog.days(cfg(self.data, days=14)), 14)
        self.assertEqual(gamelog.days(cfg(self.data, days="x")), gamelog.DEFAULT_DAYS)
        self.assertEqual(gamelog.days(SimpleNamespace()), 7)


class RunTest(Base):
    def run_game(self, script, title="Test Game", rom="/userdata/roms/ports/t.sh", **kw):
        argv = ["--data", self.data, "--keep", "7", "--title", title, "--system", "ports", "--rom", rom, "--", "/bin/sh", "-c", script]
        return gamelog.main(argv, sample_s=kw.get("sample_s", 0.05), own_process=False)

    def test_normal_exit(self):
        code = self.run_game("echo hello; echo oops >&2; sleep 0.3; exit 3")
        self.assertEqual(code, 3)
        (run,) = self.runs()
        out = open(os.path.join(run, "output.txt")).read()
        self.assertIn("hello", out)
        self.assertIn("oops", out)
        self.assertIn("exit 3", out)
        info = json.load(open(os.path.join(run, "run.json")))
        self.assertEqual(info["exit_code"], 3)
        self.assertFalse(info["crashed"])
        self.assertEqual(info["title"], "Test Game")
        rows = open(os.path.join(run, "samples.csv")).read().splitlines()
        self.assertTrue(rows[0].startswith("time,uptime"))
        self.assertGreaterEqual(len(rows), 3)
        self.assertIn("sh:", rows[1])                        # the game's processes on the first sample
        runs = open(os.path.join(self.data, gamelog.FOLDER, gamelog.RUNS)).read().splitlines()
        self.assertEqual(len(runs), 2)
        self.assertFalse(os.path.exists(os.path.join(self.data, gamelog.CRASH_FOLDER)))
        self.assertIsNone(gamelog.take_note(cfg(self.data)))

    def test_the_game_does_not_get_what_names_this_handheld(self):
        """Knulli's launcher prints all of its environment into the log (2026-12-29)."""
        with mock.patch.dict(os.environ, {"snum": "dc12ab", "mac_addr": "a1b2c3", "SDL_NOMOUSE": "1"}):
            self.run_game("env")
        (run,) = self.runs()
        out = open(os.path.join(run, "output.txt")).read()
        self.assertIn("SDL_NOMOUSE=1", out)
        self.assertNotIn("dc12ab", out)
        self.assertNotIn("a1b2c3", out)

    def test_crash_makes_one_report(self):
        code = self.run_game("echo password=hunter2; echo wifi.key=abc; kill -SEGV $$")
        self.assertEqual(code, -signal.SIGSEGV)
        (run,) = self.runs()
        info = json.load(open(os.path.join(run, "run.json")))
        self.assertTrue(info["crashed"])
        self.assertEqual(info["signal"], signal.SIGSEGV)
        zips = os.listdir(os.path.join(self.data, gamelog.CRASH_FOLDER))
        self.assertEqual(len(zips), 1)
        z = zipfile.ZipFile(os.path.join(self.data, gamelog.CRASH_FOLDER, zips[0]))
        names = z.namelist()
        for want in ("summary.txt", "run.json", "device.txt", "output.txt"):
            self.assertIn(want, names)
        out = z.read("output.txt").decode()
        self.assertNotIn("hunter2", out)
        self.assertIn("password=***", out)
        self.assertIn("SIGSEGV", z.read("summary.txt").decode())
        note = gamelog.take_note(cfg(self.data))
        self.assertTrue(note["zip"].endswith(zips[0]))
        self.assertIn("Test Game crashed", gamelog.crash_message(note))
        self.assertIsNone(gamelog.take_note(cfg(self.data)))     # once

    def test_crash_exit_code_from_emulatorlauncher(self):
        code = self.run_game("exit 139")
        self.assertEqual(code, 139)
        info = json.load(open(os.path.join(self.runs()[0], "run.json")))
        self.assertTrue(info["crashed"])
        self.assertIn("SIGSEGV", info["why"][0])

    def test_term_is_not_a_crash(self):
        self.assertEqual(self.run_game("kill -TERM $$"), -signal.SIGTERM)
        info = json.load(open(os.path.join(self.runs()[0], "run.json")))
        self.assertFalse(info["crashed"])

    def test_menu_start_close_is_not_a_crash(self):
        os.makedirs(os.path.join(self.data, "handoff"))
        open(os.path.join(self.data, "handoff", "exit-pressed"), "w").close()
        self.run_game("exit 137")
        info = json.load(open(os.path.join(self.runs()[0], "run.json")))
        self.assertTrue(info["closed_with_menu_start"])
        self.assertFalse(info["crashed"])

    def test_menu_start_press_in_ram_and_in_game_quit(self):
        mark = os.path.join(self.data, "pressed")
        with mock.patch.object(gamelog, "EXIT_PRESSED", mark):
            self.run_game(f"sleep 0.2; touch '{mark}'; exit 0")
            info = json.load(open(os.path.join(self.runs()[-1], "run.json")))
            self.assertTrue(info["closed_with_menu_start"])
            time.sleep(1.2)                           # (same-second folder names)
            old = time.time() - 600
            os.utime(mark, (old, old))                # a press from an earlier game doesn't count
            self.run_game("exit 0")
            info = json.load(open(os.path.join(self.runs()[-1], "run.json")))
            self.assertFalse(info["closed_with_menu_start"])
        os.makedirs(os.path.join(self.data, "ingame"))
        time.sleep(1.2)
        self.run_game(f"touch '{self.data}/ingame/quit-asked'; exit 0")
        info = json.load(open(os.path.join(self.runs()[-1], "run.json")))
        self.assertTrue(info["closed_with_menu_start"])

    def test_new_core_file_named(self):
        script = f"touch {self.cores}/core.mygame; kill -SEGV $$"
        self.run_game(script)
        info = json.load(open(os.path.join(self.runs()[0], "run.json")))
        self.assertEqual(info["core_files"], [os.path.join(self.cores, "core.mygame")])
        z = zipfile.ZipFile(os.path.join(self.data, gamelog.CRASH_FOLDER, os.listdir(os.path.join(self.data, gamelog.CRASH_FOLDER))[0]))
        self.assertIn("core/core.mygame", z.namelist())     # (an empty "core": not ELF, kept whole since it fits)

    def test_piped_cores_through_core_save_same_name_again(self):
        """Knulli: core_pattern pipes to core-save.sh, which keeps <data>/cores/core.<program> (one name per program)."""
        with open(self.pattern, "w") as f:
            f.write(f"|/bin/sh /app/device/knulli/core-save.sh %p %e {self.data}\n")
        core = os.path.join(self.data, "cores", "core.mygame")      # (Base made <data>/cores)
        open(core, "w").close()
        old = time.time() - 3600
        os.utime(core, (old, old))                       # an older crash of the same program
        self.run_game("exit 0")
        info = json.load(open(os.path.join(self.runs()[-1], "run.json")))
        self.assertEqual(info["core_files"], [])
        time.sleep(1.2)
        self.run_game(f"echo x > '{core}.part'; (sleep 0.5; mv '{core}.part' '{core}') & kill -SEGV $$")
        info = json.load(open(os.path.join(self.runs()[-1], "run.json")))
        self.assertEqual(info["core_files"], [core])      # waited for the .part, the same name counts as new

    def left_over(self, age):
        """core-save.sh cut off: an empty .part, `age` seconds old"""
        with open(self.pattern, "w") as f:
            f.write(f"|/bin/sh /app/device/knulli/core-save.sh %p %e {self.data}\n")
        part = os.path.join(self.data, "cores", "core.python3.part")
        open(part, "w").close()
        t = time.time() - age
        os.utime(part, (t, t))
        return part

    def test_a_left_over_unfinished_core_is_not_waited_for(self):
        for age in (7 * 86400, 60, -86400):              # (the last one: the clock was wrong then)
            with self.subTest(age=age):
                part = self.left_over(age)
                t = time.monotonic()
                self.assertEqual(gamelog._cores_since(time.time()), [])
                self.assertLess(time.monotonic() - t, 2.0)
                self.assertTrue(os.path.exists(part))

    def test_a_core_being_saved_is_waited_for_but_not_for_ever(self):
        part = self.left_over(0)
        t = time.monotonic()
        gamelog._cores_since(time.time() - 5, wait_s=0.6)
        self.assertGreaterEqual(time.monotonic() - t, 0.6)
        self.assertTrue(os.path.exists(part))

    def test_a_game_starts_and_the_left_over_core_is_gone(self):
        part = self.left_over(7 * 86400)
        t = time.monotonic()
        self.run_game("exit 0")
        self.assertLess(time.monotonic() - t, 8.0)
        self.assertFalse(os.path.exists(part))

    def test_output_cap_keeps_head_and_newest(self):
        with mock.patch.object(gamelog, "OUTPUT_CAP", 64 * 1024), mock.patch.object(gamelog, "HEAD_KEEP", 1000):
            self.run_game("echo FIRSTLINE; i=0; while [ $i -lt 4000 ]; do echo line $i padding padding padding; i=$((i+1)); done; "
                          "sleep 0.3; echo LASTLINE")
        run = self.runs()[0]
        self.assertIn("FIRSTLINE", open(os.path.join(run, "output.head.txt")).read())
        out = open(os.path.join(run, "output.txt")).read()
        self.assertIn("LASTLINE", out)
        self.assertLess(os.path.getsize(os.path.join(run, "output.txt")), 200 * 1024)

    def test_no_space_runs_the_game_without_logs(self):
        with mock.patch.object(gamelog, "free_mb", return_value=100):
            self.assertEqual(self.run_game("exit 5"), 5)
        self.assertFalse(os.path.exists(os.path.join(self.data, gamelog.FOLDER)) and self.runs())

    def test_port_log_copied(self):
        roms = os.path.join(self.data, "roms", "ports")
        game = os.path.join(roms, "mygame")
        os.makedirs(game)
        sh = os.path.join(roms, "My Game.sh")
        with open(sh, "w") as f:
            f.write('#!/bin/bash\nGAMEDIR="$(dirname -- "$(readlink -f -- "$0")")/mygame"\n')
        self.run_game(f"echo port says hi > '{game}/log.txt'", rom=sh)
        self.assertIn("port says hi", open(os.path.join(self.runs()[0], "port-log.txt")).read())

    def test_as_a_real_process_ends_with_the_same_signal(self):
        p = subprocess.run([sys.executable, "-S", GAMELOG, "--data", self.data, "--keep", "7", "--title", "x", "--",
                            "/bin/sh", "-c", "kill -ABRT $$"], capture_output=True, timeout=30, cwd=self.data)   # (a core lands there)
        self.assertEqual(p.returncode, -signal.SIGABRT)
        p = subprocess.run([sys.executable, "-S", GAMELOG, "--data", self.data, "--keep", "0", "--",
                            "/bin/sh", "-c", "exit 4"], capture_output=True, timeout=30, cwd=self.data)
        self.assertEqual(p.returncode, 4)                    # off: exec'd, nothing written
        self.assertEqual(len(self.runs()), 1)


class PruneTest(Base):
    def make(self, sub, name, age_days, size=10):
        path = os.path.join(self.data, sub, name)
        if name.endswith(".zip"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "wb").write(b"x" * size)
        else:
            os.makedirs(path)
            open(os.path.join(path, "output.txt"), "wb").write(b"x" * size)
        t = time.time() - age_days * 86400
        os.utime(path, (t, t))
        return path

    def test_old_runs_zips_and_cores_go(self):
        old = self.make(gamelog.FOLDER, "20261201-120000-Old", 10)
        new = self.make(gamelog.FOLDER, "20261220-120000-New", 1)
        oldzip = self.make(gamelog.CRASH_FOLDER, "20261201-120000-Old.zip", 10)
        core = os.path.join(self.cores, "core.retroarch")
        open(core, "w").close()
        t = time.time() - 9 * 86400
        os.utime(core, (t, t))
        keep_core = os.path.join(self.cores, "core.python3")
        open(keep_core, "w").close()
        other = os.path.join(self.data, gamelog.FOLDER, "notes-by-hand.txt")
        open(other, "w").close()
        line = gamelog.prune(self.data, 7, pattern_file=self.pattern)
        self.assertFalse(os.path.exists(old))
        self.assertFalse(os.path.exists(oldzip))
        self.assertFalse(os.path.exists(core))
        self.assertTrue(os.path.exists(new))
        self.assertTrue(os.path.exists(keep_core))
        self.assertTrue(os.path.exists(other))
        self.assertIn("1 core", line)

    def test_unfinished_cores_go_once_they_are_old(self):
        with open(self.pattern, "w") as f:
            f.write(f"|/bin/sh /app/device/knulli/core-save.sh %p %e {self.data}\n")
        paths = [os.path.join(self.data, "cores", n) for n in ("core.python3.part", "core.game.part", "notes.part")]
        for path, age in zip(paths, (7 * 86400, 5, 7 * 86400)):
            open(path, "w").close()
            t = time.time() - age
            os.utime(path, (t, t))
        self.assertIn("1 core", gamelog.prune(self.data, 7))
        self.assertEqual([os.path.exists(p) for p in paths], [False, True, True])      # one being saved now, and a file that isn't ours

    def test_total_cap_oldest_first(self):
        a = self.make(gamelog.FOLDER, "20261219-120000-A", 1, 600 * 1024)
        b = self.make(gamelog.FOLDER, "20261220-120000-B", 1, 600 * 1024)
        gamelog.prune(self.data, 7, total_cap_mb=1, pattern_file=self.pattern)
        self.assertFalse(os.path.exists(a))
        self.assertTrue(os.path.exists(b))

    def test_the_start_leaves_the_old_logs_to_a_thread_once_the_shelf_shows(self):
        import main
        old = self.make(gamelog.FOLDER, "20261201-120000-Old", 40)
        c = cfg(self.data, days=7)
        with mock.patch("cartshelf.game_memory.handheld", return_value=True):
            main._game_logs(c)
            self.assertTrue(os.path.exists(old))
            with mock.patch.object(gamelog, "PATTERN_FILE", self.pattern):
                gamelog.tidy_later(c).join(10)
        self.assertFalse(os.path.exists(old))
        with mock.patch("cartshelf.game_memory.handheld", return_value=False):
            self.assertIsNone(gamelog.tidy_later(c))

    def test_off_deletes_everything(self):
        a = self.make(gamelog.FOLDER, "20261220-120000-A", 0)
        gamelog.prune(self.data, 0, pattern_file=self.pattern)
        self.assertFalse(os.path.exists(a))


class PrivateTest(unittest.TestCase):
    def test_text(self):
        t = crash_report.blank_text('connect psk "my secret" token=abc123 password: pw ssid=Home')
        for bad in ("my secret", "abc123", " pw", "Home"):
            self.assertNotIn(bad, t)

    def test_this_handheld(self):
        """Knulli's launcher prints its whole environment into the log, twice: once as a command, once as Python prints it."""
        self.assertEqual(gamelog.DEVICE_NAMES, crash_report.DEVICE_NAMES)
        home = (".".join(("192", "168", "1", "23")), ".".join(("10", "0", "0", "7")))      # (put together: no home address stands in our files)
        t = crash_report.blank_text("bt_mac= RUNLEVEL=S snum=dc12ab PWD=/x mac_addr=a1b2c3 {'bt_mac': '', 'RUNLEVEL': 'S', 'snum': 'dc12ab', "
                                    "'wifi_mac': \"77fe\"} at %s:80 and %s, 4c:0a:3d:11:22:33 version 2.30.12 1.1.1.1 12:30:45" % home)
        for bad in ("dc12ab", "a1b2c3", "77fe", "4c:0a") + home:
            self.assertNotIn(bad, t)
        for good in ("bt_mac= RUNLEVEL=S", "PWD=/x", "'bt_mac': ''", "'RUNLEVEL': 'S'", "2.30.12", "1.1.1.1", "12:30:45"):
            self.assertIn(good, t)

    def test_conf(self):
        t = crash_report.blank_conf("wifi.key=hunter2\nwifi.ssid=MyHome\nglobal.retroachievements.password=pw\n"
                                    "global.retroachievements.username=player1\ngba.core=mgba\n# wifi.key=comment\n")
        self.assertNotIn("hunter2", t)
        self.assertNotIn("MyHome", t)
        self.assertNotIn("=pw", t)
        self.assertNotIn("player1", t)
        self.assertIn("gba.core=mgba", t)

    def test_json(self):
        d = crash_report.blank_json({"press_lock_code": "1234", "store_key": "k", "wifi_saved": {"Home": "x"}, "theme": "blue",
                                     "list": [{"api_key": "z"}]})
        self.assertEqual(d["press_lock_code"], "***")
        self.assertEqual(d["store_key"], "***")
        self.assertEqual(d["theme"], "blue")
        self.assertEqual(d["list"][0]["api_key"], "***")


def fake_arm64_core(path, lib):
    """An aarch64 ELF core: one thread (pc in lib's func_b, a frame chain back into func_a), NT_FILE mapping lib at 0x400000,
    a stack segment at 0x7f0000 and the lib's code segment (executable)."""
    e = "<"
    base, stack, sp = 0x400000, 0x7F0000, 0x7F0100
    fp1, fp2 = sp + 0x40, sp + 0x80
    stack_data = bytearray(0x1000)
    struct.pack_into(e + "QQ", stack_data, fp1 - stack, fp2, base + 0x1010 + 4)   # -> func_a
    struct.pack_into(e + "QQ", stack_data, fp2 - stack, 0, 0)
    struct.pack_into(e + "Q", stack_data, sp - stack + 0x10, base + 0x1020)                    # a return address on the stack
    regs = [0] * 34
    regs[29], regs[30], regs[31], regs[32] = fp1, base + 0x1010 + 8, sp, base + 0x1104     # x29, lr, sp, pc
    prstatus = struct.pack(e + "iii", 11, 0, 0) + struct.pack(e + "h", 11) + b"\0" * 2 + b"\0" * 16 + struct.pack(e + "i", 4242) \
        + b"\0" * 12 + b"\0" * 64 + struct.pack(e + "34Q", *regs) + struct.pack(e + "i", 1) + b"\0" * 4
    names = lib.encode() + b"\0"
    ntfile = struct.pack(e + "QQ", 1, 4096) + struct.pack(e + "QQQ", base, base + 0x2000, 0) + names
    siginfo = struct.pack(e + "iii", 11, 0, 1) + b"\0" * 4 + struct.pack(e + "Q", 0x10) + b"\0" * 104

    def note(t, name, desc):
        n = name + b"\0"
        return struct.pack(e + "III", len(n), len(desc), t) + n + b"\0" * (-len(n) % 4) + desc + b"\0" * (-len(desc) % 4)
    notes = note(1, b"CORE", prstatus) + note(0x53494749, b"CORE", siginfo) + note(0x46494C45, b"CORE", ntfile)
    code = b"\0" * 0x2000
    phs, off = [], 64 + 3 * 56
    body = b""
    for t, fl, va, data in ((4, 0, 0, notes), (1, 5, base, code), (1, 6, stack, bytes(stack_data))):
        phs.append(struct.pack(e + "IIQQQQQQ", t, fl, off, va, 0, len(data), len(data), 1))
        body += data
        off += len(data)
    ident = b"\x7fELF" + bytes([2, 1, 1]) + b"\0" * 9
    head = struct.pack(e + "16sHHIQQQIHHHHHH", ident, 4, 183, 1, 0, 64, 0, 0, 64, 56, 3, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(head + b"".join(phs) + body)


def fake_lib(path):
    """An aarch64 shared library: one PT_LOAD (offset 0 = vaddr 0), a build id note, .dynsym with func_a @0x1000 and func_b @0x1100."""
    e = "<"
    strtab = b"\0func_a\0func_b\0.dynsym\0.dynstr\0"
    syms = b"\0" * 24 + struct.pack(e + "IBBHQQ", 1, 0x12, 0, 1, 0x1000, 0x40) + struct.pack(e + "IBBHQQ", 8, 0x12, 0, 1, 0x1100, 0x40)
    bid = bytes(range(20))
    note = struct.pack(e + "III", 4, 20, 3) + b"GNU\0" + bid
    data = bytearray(0x3000)
    phoff, noteoff, symoff, stroff, shoff = 64, 0x200, 0x300, 0x400, 0x500
    data[noteoff:noteoff + len(note)] = note
    data[symoff:symoff + len(syms)] = syms
    data[stroff:stroff + len(strtab)] = strtab
    struct.pack_into(e + "IIQQQQQQ", data, phoff, 1, 5, 0, 0, 0, 0x3000, 0x3000, 0x1000)
    struct.pack_into(e + "IIQQQQQQ", data, phoff + 56, 4, 4, noteoff, noteoff, 0, len(note), len(note), 4)
    sh = [(0, 0, 0, 0, 0, 0, 0, 0, 0, 0), (0, 11, 0, 0, symoff, len(syms), 2, 1, 8, 24), (0, 3, 0, 0, stroff, len(strtab), 0, 0, 1, 0)]
    for i, s in enumerate(sh):
        struct.pack_into(e + "IIQQQQIIQQ", data, shoff + i * 64, *s)
    ident = b"\x7fELF" + bytes([2, 1, 1]) + b"\0" * 9
    struct.pack_into(e + "16sHHIQQQIHHHHHH", data, 0, ident, 3, 183, 1, 0, phoff, shoff, 0, 64, 56, 2, 64, 3, 0)
    with open(path, "wb") as f:
        f.write(bytes(data))


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.lib = os.path.join(self.tmp.name, "libgame.so")
        self.core = os.path.join(self.tmp.name, "core.game")
        fake_lib(self.lib)
        fake_arm64_core(self.core, self.lib)
        crash_report.Symbols.cache.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_backtrace_names_functions(self):
        core = crash_report.Core(self.core)
        text, top = crash_report.backtrace(core)
        self.assertIn("signal 11", text)
        self.assertIn("CRASHED", top[0])
        self.assertIn("func_b+0x4", top[1])               # pc
        self.assertIn("lr", top[2])
        self.assertIn("fp 0x401014", text)                 # the frame chain
        self.assertIn("func_a+0x14", text)
        self.assertIn("stack+0x10", text)                  # a return address found on the stack
        self.assertIn("build-id " + bytes(range(20)).hex(), text)
        core.close()

    def test_minicore_reads_back(self):
        core = crash_report.Core(self.core)
        mini = crash_report.minicore(core)
        core.close()
        path = os.path.join(self.tmp.name, "mini")
        open(path, "wb").write(mini)
        again = crash_report.Core(path)
        self.assertEqual(again.threads[0]["pid"], 4242)
        self.assertEqual(again.files[0][3], self.lib)
        self.assertTrue(again.read(0x7F0100 + 0x40, 16))
        self.assertLess(len(mini), os.path.getsize(self.core))
        again.close()

    def test_report_under_budget(self):
        big = os.path.join(self.tmp.name, "output.txt")
        with open(big, "wb") as f:
            f.write(os.urandom(3 * 1024 * 1024).hex().encode())        # 6 MB that barely compresses
        path = crash_report.build(self.tmp.name, "20261221-000000-x", {"title": "x", "why": ["signal 11"]},
                                  {"output.txt": big}, self.core, budget=1_000_000)
        self.assertLessEqual(os.path.getsize(path), 1_000_000)
        z = zipfile.ZipFile(path)
        names = z.namelist()
        for want in ("summary.txt", "backtrace.txt", "device.txt", "minicore.elf", "output.txt", "cut.txt"):
            self.assertIn(want, names)
        self.assertIn("func_b", z.read("summary.txt").decode())
        self.assertIn("output.txt: only its last", z.read("cut.txt").decode())


class OwnCrashTest(Base):
    def test_cartshelf_crash_report(self):
        with open(os.path.join(self.data, "fault.log"), "w") as f:
            f.write("--- CartShelf started 2026-12-21 02:00:00\nFatal Python error: Segmentation fault\n\nCurrent thread 0x1 "
                    "(most recent call first):\n  File \"rest.py\", line 90 in peek\n--- CartShelf started 2026-12-21 02:30:00\n")
        open(os.path.join(self.data, "config.json"), "w").write(json.dumps({"press_lock_code": "1234", "theme": "blue"}))
        path = gamelog.own_crash_report(self.data, pattern_file=self.pattern)
        z = zipfile.ZipFile(path)
        self.assertIn("Fatal Python error: Segmentation fault", z.read("summary.txt").decode())
        self.assertIn("rest.py", z.read("fault.log").decode())
        self.assertNotIn("1234", z.read("config.json").decode())
        note = gamelog.take_note(cfg(self.data))
        self.assertIn("CartShelf crashed last time", gamelog.crash_message(note))


class PortLogTest(unittest.TestCase):
    """A port's own log is found without the dev Bugs tab (public builds have no cartshelf/ingame/bugs.py)."""

    def test_gamedir_log_txt_then_newest_log(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            roms = Path(d) / "roms"
            game = roms / "ports" / "mygame"
            game.mkdir(parents=True)
            sh = roms / "ports" / "My Game.sh"
            sh.write_text('#!/bin/bash\nGAMEDIR="/$directory/ports/mygame"\n', encoding="utf-8")
            (game / "old.log").write_text("x", encoding="utf-8")
            self.assertEqual(gamelog._port_log(str(sh), str(roms)), str(game / "old.log"))
            (game / "log.txt").write_text("y", encoding="utf-8")
            self.assertEqual(gamelog._port_log(str(sh), str(roms)), str(game / "log.txt"))
            self.assertIsNone(gamelog._port_log(str(roms / "game.gba"), str(roms)))


if __name__ == "__main__":
    unittest.main()
