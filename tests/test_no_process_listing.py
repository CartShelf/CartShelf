"""No process lists in our code (owner, 2026-11-25: "don't read Riot / anti-cheat processes").

Product code (cartshelf/, scrapehelper/, romtools/, installer/, android/, device/, main.py) lists no processes at all;
tools/ only asks Windows for processes by name (tasklist /FI "IMAGENAME eq x", Win32_Process -Filter "Name='x'",
Get-Process -Name x) and reads GPU counters only for known pids. A full listing anywhere fails here, with file:line.
"""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PRODUCT = ["cartshelf", "scrapehelper", "romtools", "installer", "android", "device", "main.py"]
TOOLS = ["tools", "android/local"]          # android/local = the local Android build box (dev only, never shipped)
KINDS = {".py", ".ps1", ".psm1", ".cmd", ".bat", ".iss", ".sh", ".java", ".kt", ".vbs", ".js"}

ALWAYS = re.compile(r"process_iter|psutil\.pids|CreateToolhelp32Snapshot|EnumProcesses\b|Process32(First|Next)|"
                    r"NtQuerySystemInformation|ZwQuerySystemInformation|GPU Engine\(\*|"
                    r"\bwmic\b[^\n]*\bprocess\b(?![^\n]*\bwhere\b)", re.I)
TASKLIST = re.compile(r"""(["']tasklist(\.exe)?["']|^\s*tasklist(\.exe)?\s|[|&;`]\s*tasklist(\.exe)?\s)""", re.I)
WMI = re.compile(r"\bWin32_Process\b", re.I)
GET_PROCESS = re.compile(r"\bGet-Process\b\s*(\||;|\)|$|-(?!Name\b|Id\b)\w+)", re.I | re.M)
FILTERED = re.compile(r"/FI\b|-Filter\b|\bWHERE\b", re.I)


def problems(text, product):
    """[(line number, why)] of the process listings in a file's text."""
    out, lines = [], text.splitlines()
    for i, line in enumerate(lines):
        near = " ".join(lines[i:i + 3])            # an argument list may go on over the next lines
        if ALWAYS.search(line):
            out.append((i + 1, "lists every process"))
        elif TASKLIST.search(line) and (product or not FILTERED.search(near)):
            out.append((i + 1, "tasklist" + ("" if product else " without /FI")))
        elif WMI.search(line) and not line.lstrip().startswith(("#", "//", "rem ", "REM ")) \
                and (product or not FILTERED.search(near)):
            out.append((i + 1, "Win32_Process" + ("" if product else " without a name filter")))
        elif GET_PROCESS.search(line) and not line.lstrip().startswith(("#", "rem ")):
            out.append((i + 1, "Get-Process without -Name / -Id"))
    return out


def files(roots, skip=()):
    for root in roots:
        p = REPO / root
        for f in ([p] if p.is_file() else p.rglob("*")):
            parts = f.relative_to(REPO).parts
            if any(f.relative_to(REPO).as_posix().startswith(s + "/") for s in skip):
                continue
            if f.is_file() and f.suffix.lower() in KINDS and not any(x in ("__pycache__", ".buildozer", "build", "bin")
                                                                     for x in parts):
                yield f


class MatcherTests(unittest.TestCase):
    def found(self, text, product=False):
        return [why for _, why in problems(text, product)]

    def test_full_listings(self):
        for text in ('subprocess.run(["tasklist", "/NH"])', "tasklist /fo csv /nh", 'run(["tasklist.exe"])',
                     "for p in psutil.process_iter():", "k.CreateToolhelp32Snapshot(2, 0)", "Process32FirstW(snap, e)",
                     "Get-CimInstance Win32_Process | Select Name", "Get-WmiObject Win32_Process", "Get-Process | sort",
                     "$p = Get-Process", "(Get-Process)", r'path = r"\GPU Engine(*)\Utilization Percentage"',
                     "wmic process get name", "EnumProcesses(arr, size, needed)"):
            self.assertTrue(self.found(text), text)

    def test_by_name_is_fine_in_tools(self):
        for text in ('run(["tasklist", "/NH", "/FI", "IMAGENAME eq RetroShelf.exe"])',  # RENAME-STEP2
                     'run(["tasklist", "/NH",\n     "/FI", "IMAGENAME eq x.exe"])',
                     """Get-CimInstance Win32_Process -Filter "Name='dwm.exe'" """,
                     "Get-Process -Name ollama", "Get-Process -Id 5", r'rf"\GPU Engine(pid_{pid}_*)\Utilization"',
                     "When Windows can't say (tasklist fails or is slow), it counts as running",
                     "wmic process where name='x.exe' get processid"):
            self.assertEqual(self.found(text), [], text)

    def test_the_product_asks_for_no_process_at_all(self):
        self.assertTrue(self.found('run(["tasklist", "/NH", "/FI", "IMAGENAME eq RetroShelf.exe"])', product=True))  # RENAME-STEP2
        self.assertTrue(self.found("""Get-CimInstance Win32_Process -Filter "Name='x.exe'" """, product=True))
        self.assertEqual(self.found("OpenMutexW(SYNCHRONIZE, False, 'Local\\\\RetroShelf-running')", product=True), [])  # RENAME-STEP2


class RepoTests(unittest.TestCase):
    def check(self, roots, product):
        bad = []
        for f in files(roots, skip=[t for t in TOOLS if "/" in t] if product else ()):
            text = f.read_text(encoding="utf-8", errors="replace")
            bad += [f"{f.relative_to(REPO).as_posix()}:{n}: {why}" for n, why in problems(text, product)]
        self.assertEqual(bad, [], "process listings (anti-cheat rule):\n" + "\n".join(bad))

    def test_product_lists_no_processes(self):
        self.check(PRODUCT, product=True)

    def test_tools_ask_by_name_only(self):
        self.check(TOOLS, product=False)


if __name__ == "__main__":
    unittest.main()
