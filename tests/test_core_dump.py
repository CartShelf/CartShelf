"""core_dump.enable: opt-in core dumps on the handheld (SP 1 segfault in SDL's event pump, 2026-12-21: no core, soft limit 0)."""
import os
import tempfile
import unittest
from types import SimpleNamespace

from cartshelf import core_dump

MB = 1024 * 1024
INF = -1


class FakeResource:
    RLIMIT_CORE = 4
    RLIM_INFINITY = INF

    def __init__(self, soft=0, hard=INF):
        self.limit = (soft, hard)
        self.calls = 0

    def getrlimit(self, which):
        assert which == self.RLIMIT_CORE
        return self.limit

    def setrlimit(self, which, limit):
        assert which == self.RLIMIT_CORE
        self.calls += 1
        self.limit = limit


def free(mb):
    return lambda _path: SimpleNamespace(f_bavail=mb, f_frsize=MB)


class CoreDumpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.pattern = os.path.join(self.data, "core_pattern")
        with open(self.pattern, "w") as f:
            f.write("/userdata/system/logs/core.%e\n")

    def tearDown(self):
        self.tmp.cleanup()

    def flag(self, text=""):
        with open(os.path.join(self.data, core_dump.FLAG), "w") as f:
            f.write(text)

    def test_on_by_default_up_to_the_cap(self):
        res = FakeResource()
        line = core_dump.enable(self.data, self.pattern, res, free(10_000))
        self.assertEqual(res.limit, (core_dump.CAP_MB * MB, INF))
        self.assertIn("on, up to 256 MB in /userdata/system/logs", line)

    def test_flag_file_off_turns_it_off(self):
        for text in ("off", "0", "OFF\n"):
            self.flag(text)
            res = FakeResource()
            line = core_dump.enable(self.data, self.pattern, res, free(10_000))
            self.assertEqual(res.calls, 0, text)
            self.assertIn("off", line)

    def test_empty_flag_file_means_the_default_cap(self):
        self.flag()
        res = FakeResource()
        core_dump.enable(self.data, self.pattern, res, free(10_000))
        self.assertEqual(res.limit[0], core_dump.CAP_MB * MB)

    def test_flag_text_sets_the_cap(self):
        self.flag("200\n")
        res = FakeResource()
        core_dump.enable(self.data, self.pattern, res, free(10_000))
        self.assertEqual(res.limit[0], 200 * MB)

    def test_never_above_the_hard_limit(self):
        self.flag()
        res = FakeResource(0, 100 * MB)
        core_dump.enable(self.data, self.pattern, res, free(10_000))
        self.assertEqual(res.limit, (100 * MB, 100 * MB))

    def test_low_space_leaves_it_off(self):
        self.flag()
        res = FakeResource()
        line = core_dump.enable(self.data, self.pattern, res, free(core_dump.MIN_FREE_MB + core_dump.CAP_MB - 1))
        self.assertEqual(res.calls, 0)
        self.assertIn("not turned on, only", line)

    def test_piped_pattern_needs_no_space_check(self):
        self.flag()
        with open(self.pattern, "w") as f:
            f.write("|/usr/lib/systemd/systemd-coredump %P\n")
        res = FakeResource()

        def no_statvfs(_path):
            raise AssertionError("no folder to check")
        line = core_dump.enable(self.data, self.pattern, res, no_statvfs)
        self.assertEqual(res.limit[0], core_dump.CAP_MB * MB)
        self.assertIn("core_pattern program", line)

    def test_errors_never_raise(self):
        self.flag()

        class Broken(FakeResource):
            def setrlimit(self, which, limit):
                raise ValueError("not allowed")
        line = core_dump.enable(self.data, self.pattern, Broken(), free(10_000))
        self.assertIn("not turned on (not allowed)", line)


class TidyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = os.path.join(self.tmp.name, "logs")
        os.mkdir(self.logs)
        self.pattern = os.path.join(self.tmp.name, "core_pattern")
        self.set_pattern(os.path.join(self.logs, "core.%e"))

    def tearDown(self):
        self.tmp.cleanup()

    def set_pattern(self, text):
        with open(self.pattern, "w") as f:
            f.write(text + "\n")

    def make(self, name, age):
        path = os.path.join(self.logs, name)
        with open(path, "wb") as f:
            f.write(b"x" * 10)
        t = 1_000_000 - age
        os.utime(path, (t, t))
        return path

    def test_keeps_only_the_newest_core(self):
        self.make("core.python3", 30)
        newest = self.make("core.retroarch", 10)
        self.make("core.box64", 50)
        other = self.make("boot.log", 1)
        line = core_dump.tidy(self.pattern)
        self.assertEqual(sorted(os.listdir(self.logs)), ["boot.log", "core.retroarch"])
        self.assertTrue(os.path.exists(other))
        self.assertIn(newest, line)
        self.assertIn("2 older deleted", line)

    def test_nothing_to_do(self):
        self.assertIsNone(core_dump.tidy(self.pattern))

    def test_loose_patterns_are_never_tidied(self):
        self.make("core.python3", 30)
        self.make("core.retroarch", 10)
        for pattern in ("core", "|/usr/lib/systemd/systemd-coredump %P", os.path.join(self.logs, "co%e"),
                        os.path.join(self.logs, "core%e")):
            self.set_pattern(pattern)
            self.assertIsNone(core_dump.tidy(self.pattern), pattern)
        self.assertEqual(len(os.listdir(self.logs)), 2)


class AfterCrashTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fault = os.path.join(self.tmp.name, "fault.log")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        with open(self.fault, "w") as f:
            f.write(text)

    def test_last_run_crashed(self):
        self.assertFalse(core_dump.last_run_crashed(self.fault))         # no file
        self.write("--- CartShelf started 1\nFatal Python error: Segmentation fault\n--- CartShelf started 2\n")
        self.assertFalse(core_dump.last_run_crashed(self.fault))         # that crash was the run before
        self.write("--- CartShelf started 1\n--- CartShelf started 2\nFatal Python error: Segmentation fault\n\nThread ...\n")
        self.assertTrue(core_dump.last_run_crashed(self.fault))

    def test_saves_the_kernel_log_end(self):
        lines = "\n".join(f"[k] line {i}" for i in range(1000)).encode()
        seen = []

        def run(cmd, **kw):
            seen.append((cmd, kw.get("timeout")))
            return SimpleNamespace(stdout=lines)
        line = core_dump.after_crash(self.tmp.name, run)
        with open(os.path.join(self.tmp.name, core_dump.DMESG_FILE)) as f:
            saved = f.read().splitlines()
        self.assertEqual(len(saved), core_dump.DMESG_LINES)
        self.assertEqual(saved[-1], "[k] line 999")
        self.assertEqual(seen, [(["dmesg", "-T"], 3)])
        self.assertIn("kernel log saved", line)

    def test_dmesg_failing_never_raises(self):
        def run(cmd, **kw):
            raise FileNotFoundError("dmesg")
        self.assertIn("not saved", core_dump.after_crash(self.tmp.name, run))


class HelperTest(unittest.TestCase):
    """use_helper: core_pattern piped to core-save.sh only where the kernel can't write (FUSE), and put back when turned off."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "cartshelf")
        os.mkdir(self.data)
        self.pattern = os.path.join(self.tmp.name, "core_pattern")
        self.mounts = os.path.join(self.tmp.name, "mounts")
        self.helper = os.path.join(self.tmp.name, "core-save.sh")
        open(self.helper, "w").close()
        self.set_pattern("/userdata/system/logs/core.%e")
        with open(self.mounts, "w") as f:
            f.write("/dev/root / squashfs ro 0 0\n/dev/mmcblk1p1 /userdata fuseblk rw,user_id=0 0 0\n"
                    "tmpfs /tmp tmpfs rw 0 0\n/dev/sda1 /media/ext ext4 rw 0 0\n")

    def tearDown(self):
        self.tmp.cleanup()

    def set_pattern(self, text):
        with open(self.pattern, "w") as f:
            f.write(text + "\n")

    def pattern_now(self):
        with open(self.pattern) as f:
            return f.read().strip()

    def use(self):
        return core_dump.use_helper(self.data, self.pattern, self.mounts, self.helper)

    def test_fuse_folder_gets_the_helper_and_the_old_pattern_is_kept(self):
        line = self.use()
        self.assertEqual(self.pattern_now(), f"|/bin/sh {self.helper} %p %e {self.data}")
        with open(os.path.join(self.data, core_dump.ORIG)) as f:
            self.assertEqual(f.read().strip(), "/userdata/system/logs/core.%e")
        self.assertIn("core-save.sh", line)
        self.assertIsNone(self.use())                                    # already set: nothing to do

    def test_a_folder_the_kernel_writes_to_is_left_alone(self):
        for pattern in ("/tmp/core.%e", "/media/ext/core.%e", "|/usr/lib/systemd/systemd-coredump %P"):
            self.set_pattern(pattern)
            self.assertIsNone(self.use(), pattern)
            self.assertEqual(self.pattern_now(), pattern)

    def test_off_puts_the_old_pattern_back(self):
        self.use()
        with open(os.path.join(self.data, core_dump.FLAG), "w") as f:
            f.write("off")
        line = self.use()
        self.assertEqual(self.pattern_now(), "/userdata/system/logs/core.%e")
        self.assertIn("put back", line)
        self.assertIsNone(self.use())                                    # off and not ours: nothing to do

    def test_not_root_never_raises(self):
        os.chmod(self.pattern, 0o444)
        if os.access(self.pattern, os.W_OK):
            self.skipTest("running as root: the file stays writable")
        self.assertIn("helper not set", self.use())

    def test_fstype(self):
        self.assertEqual(core_dump._fstype("/userdata/system/logs", self.mounts), "fuseblk")
        self.assertEqual(core_dump._fstype("/usr/lib", self.mounts), "squashfs")
        self.assertEqual(core_dump._fstype("/userdatax", self.mounts), "squashfs")


class CoreSaveScriptTest(unittest.TestCase):
    """device/knulli/core-save.sh, run as the kernel would run it (the core on stdin)."""

    def setUp(self):
        import shutil
        if shutil.which("sh") is None or shutil.which("gzip") is None:
            self.skipTest("needs sh and gzip")
        self.tmp = tempfile.TemporaryDirectory()
        self.data = self.tmp.name
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            p.kill()
            p.wait()
        self.tmp.cleanup()

    def process(self, script_path):
        import subprocess
        import sys
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", script_path])
        self.procs.append(p)
        return p.pid

    def run_helper(self, pid, core: bytes, min_free="0", name="python3"):
        import subprocess
        env = dict(os.environ, CARTSHELF_CORE_MIN_FREE_MB=min_free)
        return subprocess.run(["sh", core_dump.HELPER, str(pid), name, self.data], input=core, env=env,
                              capture_output=True, timeout=30)

    def saved(self, name="core.python3"):
        path = os.path.join(self.data, "cores", name)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            return f.read()

    def test_core_saved_plain_and_only_the_newest_kept(self):
        pid = self.process("/userdata/system/cartshelf/app/main.py")
        self.assertEqual(self.run_helper(pid, b"first core" * 1000).returncode, 0)
        self.assertEqual(self.saved(), b"first core" * 1000)
        self.run_helper(pid, b"second", name="retroarch")
        self.assertEqual(self.saved("core.retroarch"), b"second")
        self.assertEqual(sorted(os.listdir(os.path.join(self.data, "cores"))), ["core.retroarch", "last.txt"])   # one at a time
        with open(os.path.join(self.data, "cores", "last.txt")) as f:
            self.assertIn(f"pid {pid} (retroarch)", f.read())

    def test_cut_at_the_cap(self):
        with open(os.path.join(self.data, core_dump.FLAG), "w") as f:
            f.write("16")
        pid = self.process("/userdata/roms/ports/cartshelf/app/main.py")
        self.run_helper(pid, b"\0" * (17 * 1024 * 1024))
        self.assertEqual(len(self.saved()), 16 * 1024 * 1024)

    def test_off_and_no_room_write_nothing(self):
        pid = self.process("/userdata/system/cartshelf/app/main.py")
        self.run_helper(pid, b"core", min_free=str(10 ** 9))            # no room: nothing, no part file
        self.assertEqual(os.listdir(self.data), [])
        with open(os.path.join(self.data, core_dump.FLAG), "w") as f:
            f.write("off")
        self.run_helper(pid, b"core")
        self.assertIsNone(self.saved())

    def test_core_files_finds_the_helpers_folder(self):
        pattern = os.path.join(self.data, "core_pattern")
        with open(pattern, "w") as f:
            f.write(core_dump.helper_pattern("/userdata/system/cartshelf") + "\n")
        self.assertEqual(core_dump.core_files(pattern), ("/userdata/system/cartshelf/cores", "core."))
        with open(pattern, "w") as f:
            f.write("|/usr/lib/systemd/systemd-coredump %P %u\n")
        self.assertIsNone(core_dump.core_files(pattern))
        with open(pattern, "w") as f:
            f.write("/userdata/system/logs/core.%e\n")
        self.assertEqual(core_dump.core_files(pattern), ("/userdata/system/logs", "core."))


if __name__ == "__main__":
    unittest.main()
