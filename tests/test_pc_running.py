"""PC: "is CartShelf running?" through CartShelf's own named mutex, and no process listing anywhere in what runs on the PC
(manager, 2026-11-25: Riot's games and Vanguard on the owner's PC)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf.pc import running  # noqa: E402


class FakeKernel:
    """Windows' kernel32 as far as running.py uses it: names that exist, and the last error."""

    def __init__(self, error=running.NOT_FOUND, fail=False):
        self.names, self.handles, self.error, self.fail, self.closed = set(), {}, error, fail, []

    def CreateMutexW(self, attrs, owned, name):
        if self.fail:
            return 0
        self.names.add(name)
        h = len(self.handles) + 100
        self.handles[h] = name
        return h

    def OpenMutexW(self, access, inherit, name):
        assert access == running.SYNCHRONIZE                 # asks for nothing more than to wait on it
        if name in self.names:
            h = len(self.handles) + 100
            self.handles[h] = name
            return h
        return 0

    def CloseHandle(self, h):
        self.closed.append(h)
        name = self.handles.pop(h, None)
        if name and name not in self.handles.values():
            self.names.discard(name)

    def ask(self):
        return self, lambda: self.error


class MutexTests(unittest.TestCase):
    def tearDown(self):
        running._HELD.clear()

    def test_held_then_seen_then_gone(self):
        k = FakeKernel()
        self.assertFalse(running.is_running(k.ask()))
        self.assertTrue(running.hold(k.ask()))
        self.assertTrue(running.is_running(k.ask()))
        self.assertTrue(running.hold(k.ask()))                 # twice: still one handle of each name (today's and the one before the rename)
        self.assertEqual(len(running._HELD), 2)
        running.let_go(k.ask())
        self.assertFalse(running.is_running(k.ask()))

    def test_windows_cant_say_is_none(self):
        k = FakeKernel(error=5)                               # access denied: someone has it, or something odd
        self.assertIsNone(running.is_running(k.ask()))
        k = FakeKernel(fail=True)
        self.assertFalse(running.hold(k.ask()))

    def test_the_name_is_this_sessions_and_fixed(self):
        self.assertEqual(running.NAME, "Local\\CartShelf-running")

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_for_real_in_this_windows(self):
        """The real kernel32, in this test's own process: held, seen, let go. Only our own name is touched."""
        before = running.is_running()
        if before:
            self.skipTest("a CartShelf PC is running on this PC right now")
        self.assertTrue(running.hold())
        try:
            self.assertTrue(running.is_running())
        finally:
            running.let_go()
        self.assertFalse(running.is_running())

    def test_main_holds_it_on_the_pc_build_only(self):
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        pc_branch = src[src.index('== "pc":'):src.index("else:\n        _fault_log(")]
        self.assertIn("running.hold()", pc_branch)
        self.assertEqual(src.count("running.hold()"), 1)


class GateTests(unittest.TestCase):
    def test_the_helper_waits_while_cartshelf_runs_and_lists_no_process(self):
        from scrapehelper import picks, plan
        from scrapehelper.cards import Card
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("a program was started")), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a program was started")):
            for answer, gate, pick in ((True, True, True), (False, False, False), (None, False, True)):
                with mock.patch.object(running, "is_running", return_value=answer):
                    self.assertEqual(plan.Gate._running(), gate, answer)
                    pc = Card(Path("x"), kind="pc", data_dir=Path("x"))
                    self.assertEqual(picks.cartshelf_running(pc), pick, answer)


class NoListingTests(unittest.TestCase):
    """Nothing that runs on the PC lists, opens or reads other programs' processes (services, drivers, memory)."""
    WORDS = re.compile(r"tasklist|Get-Process|wmic|psutil|EnumProcesses|CreateToolhelp32Snapshot|Process32|"
                       r"QueryFullProcessImageName|NtQuerySystemInformation|NtQueryInformationProcess|OpenProcess|"
                       r"ReadProcessMemory|WriteProcessMemory|VirtualQueryEx|EnumServicesStatus|OpenSCManager|"
                       r"OpenService|NtLoadDriver|DebugActiveProcess|CreateRemoteThread|taskkill")

    def files(self):
        out = [ROOT / "main.py", ROOT / "tools" / "pc_main.py", ROOT / "tools" / "demo_main.py"]
        for top in ("cartshelf", "scrapehelper", "romtools"):
            out += [p for p in (ROOT / top).rglob("*.py") if "android" not in p.parts]
        return [p for p in out if p.is_file()]

    def test_none_of_those_words_in_what_runs_on_the_pc(self):
        found = []
        for p in self.files():
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if self.WORDS.search(line):
                    found.append(f"{p.relative_to(ROOT)}:{n}")
        self.assertEqual(found, [], "a process is listed / opened: use cartshelf/pc/running.py's mutex instead")

    def test_the_guard_would_see_one(self):
        self.assertTrue(self.WORDS.search('subprocess.run(["tasklist", "/NH"])'))
        self.assertTrue(self.WORDS.search("k.CreateToolhelp32Snapshot(2, 0)"))


if __name__ == "__main__":
    unittest.main()
