"""pc/scan_report.py (owner, 2026-11-25): the games' names and what the scan did, never a path, a drive, a folder's name or the user's name. Made-up
games whose paths are full of all of those; the tests fail if any of them gets into the report."""
import threading
import io
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import library, systems  # noqa: E402
from cartshelf.pc import emulator_places, rom_places, scan_report as sr  # noqa: E402

USER = "zelmabranwen"                     # a made-up user name: it is in every path below
SECRET = ("Zelmas Secret Stuff", "Hidden Archive Folder", "MyEmus", "Old Laptop Backup", "OneDrive - Branwen Family")
SYS = {s.id: s for s in systems.for_build("pc")}


def zipped(*names) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    return b.getvalue()


class Report(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "Users" / USER
        env = {"USERNAME": USER, "USERPROFILE": str(self.home), "APPDATA": str(self.home / "AppData" / "Roaming"),
               "LOCALAPPDATA": str(self.home / "AppData" / "Local"), "ProgramFiles": str(self.base / "Program Files"),
               "ProgramFiles(x86)": str(self.base / "Program Files (x86)")}
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(emulator_places, "_index", [None]), mock.patch.dict(rom_places.SEEN, {})):
            p.start()
            self.addCleanup(p.stop)
        self.data = self.home / "AppData" / "Roaming" / "RetroShelf"  # RENAME-STEP2
        self.data.mkdir(parents=True)

    def game(self, sid, rel, title=None, **k):
        p = self.home / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_bytes(k.pop("data", b"x"))
        cls = library.LinkGame if "uri" in k else library.Game
        return cls(SYS[sid], p, title or p.stem, None, f"{sid}:{p.name}", **k)

    def library(self):
        lib = {
            "snes": [self.game("snes", f"{SECRET[0]}/SNES roms/Amber Coast.sfc"),
                     self.game("snes", f"{SECRET[1]}/{USER} games/pack.zip", data=zipped("sub folder/Fern Gate.sfc", "readme.txt"))],
            "gc": [self.game("gc", f"{SECRET[4]}/GC and Wii/Birch Lake.iso")],
            "ps3": [self.game("ps3", f"{SECRET[3]}/ps3/Copper Hill.ps3", title="Copper Hill")],
            "steam": [self.game("steam", f"Steam/steamapps/common/{SECRET[2]}", title="Dune Post: A/B Test", uri="steam://rungameid/1")],
            "nes": [],
        }
        (self.home / f"{SECRET[3]}/ps3/Copper Hill.ps3").unlink()
        (self.home / f"{SECRET[3]}/ps3/Copper Hill.ps3").mkdir()                       # a game kept as a folder: its title, not the folder
        rom_places.SEEN.update(unsure=[(self.home / SECRET[0] / "disc1.iso", self.home / SECRET[0], 5, "a disc image; which console isn't in it")],
                               not_games=2, away=3, denied=1, late=True, rules={'"gc" -> gc': 1, '"wii" -> wii': 1, '"n64" + roms -> n64': 2})
        return lib

    def emulators(self):
        emus = {"DOLPHIN": [self.home / "Downloads" / SECRET[2] / "Dolphin.exe"], "PCSX2": [self.base / "Program Files" / "PCSX2" / "pcsx2-qt.exe"],
                "DUCKSTATION": [Path(r"D:\Games") / SECRET[2] / "duckstation-qt-x64-ReleaseLTCG.exe"]}
        emulator_places._index[0] = SimpleNamespace(found=emus, done=False)
        (self.data / "emulators.json").write_text('{"emulators": {"MyMesen": ["E:\\\\%s\\\\Mesen.exe"]}}' % SECRET[2], encoding="utf-8")

    def assert_clean(self, text):
        self.assertIsNone(re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", text), "a drive")
        self.assertNotIn("\\", text)
        self.assertNotIn("/", text)
        self.assertNotIn(USER, text.casefold())
        for s in SECRET + ("Users", "AppData", "Roaming", "steamapps", "SNES roms", "GC and Wii", str(self.base)):
            self.assertNotIn(s.casefold(), text.casefold(), s)
        for part in self.base.parts[1:]:
            if len(part) > 3:
                self.assertNotIn(part.casefold(), text.casefold(), part)

    def test_names_and_no_paths(self):
        self.emulators()
        with mock.patch.object(sr, "version_of", lambda p: "2509" if "Dolphin" in str(p) else ""):
            text = sr.text(self.library(), 3.24, self.data, when=0)
        self.assert_clean(text)
        for want in ("CartShelf ", "The scan took 3.2 s.", "Games: 5 on 4 shelves", "Super Nintendo", "(snes): 2", "  Amber Coast.sfc",
                     "  pack.zip > Fern Gate.sfc", "  Birch Lake.iso", "  Copper Hill", "Dune Post: A-B Test", "Not sure: 1",
                     "  disc1.iso: a disc image; which console isn't in it", "not games (installers, films ...): 2",
                     "not opened (links, hidden, only in the cloud): 3", "folders it may not look into: 1", "the rest next time: yes",
                     '  "gc" -> gc: 1', '  "n64" + roms -> n64: 2', "  Dolphin 2509: Downloads", "  PCSX2: Program Files",
                     "  DuckStation: a folder of its own", "  MyMesen: the user's choice", "(the search was still going on)"):
            self.assertIn(want, text)
        self.assertNotIn("(nes)", text)                                                     # (an empty shelf isn't listed)

    def test_a_game_named_after_its_owner(self):
        lib = {"snes": [self.game("snes", f"roms/{USER.title()}'s Quest.sfc")]}
        text = sr.text(lib, 1, self.data, when=0)
        self.assert_clean(text)
        self.assertIn("(name)'s Quest.sfc", text)

    def test_safe(self):
        people = [USER]
        for raw, want in ((r"C:\Users\x\a.sfc", "….sfc"), ("D:/roms/b.nes", "…-b.nes"), (r"\\server\share\c.iso", "c.iso"), ("%USERPROFILE%\\x", "…-x"),
                          (f"{USER.upper()} game", "(name) game"), ("a/b/c d/e", "c e"), ("plain: 3", "plain: 3"), ("two\nlines", "two lines")):
            got = sr._safe(raw, people)
            self.assertNotIn("\\", got, raw)
            self.assertIsNone(re.search(r"[A-Za-z]:[\\/]", got), raw)
            self.assertNotIn(USER, got.casefold(), raw)
            self.assertNotIn("\n", got)
        self.assertEqual(sr._safe("plain: 3", people), "plain: 3")
        self.assertEqual(sr._safe(f"{USER} game", people), "(name) game")
        self.assertNotIn("server", sr._safe(r"\\server\share\c.iso", people))
        self.assertNotIn("share", sr._safe(r"\\server\share\c.iso", people))
        for raw in ("on drive E: now", "E:", "in %APPDATA% too", "%USERPROFILE%"):                    # a drive or a Windows place, no slash after it
            got = sr._safe(raw, people)
            self.assertNotIn("E:", got, raw)
            self.assertNotIn("%", got, raw)

    def test_the_rules_that_matched(self):
        for name, want in (("GC and Wii", ['"gc" -> gc', '"wii" -> wii']), ("n64roms", ['"n64" + roms -> n64']),
                           ("Nintendo - Super Nintendo Entertainment System", ['"super nintendo entertainment system" -> snes']), ("stuff", [])):
            got = []
            rom_places.systems_in(name, got)
            self.assertEqual(sorted(got), sorted(want), name)
        self.assertEqual(rom_places.systems_in("GC and Wii"), {"gc", "wii"})

    def test_place_kinds(self):
        env = dict(os.environ)
        env["ProgramW6432"] = os.environ["ProgramFiles"]
        for p, want in ((self.base / "Program Files" / "x" / "a.exe", "Program Files"), (self.base / "Program Files (x86)" / "a.exe", "Program Files"),
                        (self.home / "AppData" / "Local" / "Programs" / "a.exe", "installed for this user"),
                        (self.home / "AppData" / "Roaming" / "EmuDeck" / "Emulators" / "a.exe", "EmuDeck"),
                        (Path(r"E:\SteamLibrary\steamapps\common\RetroArch\retroarch.exe"), "Steam"), (self.home / "Downloads" / "a.exe", "Downloads"),
                        (self.home / "Desktop" / "x" / "a.exe", "Desktop"), (self.home / "Documents" / "a.exe", "Documents"),
                        (self.home / "Emulators" / "a.exe", "the user's folder"), (Path(r"F:\Emus\a.exe"), "a folder of its own"),
                        (Path(str(self.base / "Program Files") + "Other") / "a.exe", "a folder of its own")):
            self.assertEqual(sr.place_kind(p, env), want, p)

    @unittest.skipUnless(os.name == "nt", "a version resource: Windows")
    def test_a_program_s_own_version(self):
        got = sr.version_of(sys.executable)                                                  # python.exe says its own
        self.assertTrue(re.fullmatch(r"\d+(\.\d+)+", got), got)
        self.assertEqual(sr.version_of(self.base / "none.exe"), "")
        p = self.base / "plain.exe"
        p.write_bytes(b"MZ")
        self.assertEqual(sr.version_of(p), "")

    def test_the_last_three_are_kept(self):
        for k in range(5):
            self.assertEqual(sr.write(self.data, {"snes": [self.game("snes", f"roms/G{k}.sfc")]}, k), self.data / sr.NAME)
        kept = sorted(p.name for p in self.data.glob("scan-report*.txt"))
        self.assertEqual(kept, ["scan-report-1.txt", "scan-report-2.txt", "scan-report.txt"])
        self.assertIn("G4.sfc", (self.data / "scan-report.txt").read_text(encoding="utf-8"))
        self.assertIn("G3.sfc", (self.data / "scan-report-1.txt").read_text(encoding="utf-8"))
        self.assertIn("G2.sfc", (self.data / "scan-report-2.txt").read_text(encoding="utf-8"))
        self.assertIn(b"\r\n", (self.data / sr.NAME).read_bytes())                         # (Notepad on a friend's PC)

    def test_new_and_gone_since_the_last_scan(self):
        a, b, c = (self.game("snes", f"roms/{n}.sfc") for n in ("Amber", "Birch", "Cedar"))
        sr.write(self.data, {"snes": [a, b]}, 1)
        first = (self.data / sr.NAME).read_text(encoding="utf-8")
        self.assertIn("Since the last scan: this is the first report.", first)
        sr.write(self.data, {"snes": [a, b]}, 1)
        self.assertIn("Since the last scan: nothing new, nothing gone.", (self.data / sr.NAME).read_text(encoding="utf-8"))
        sr.write(self.data, {"snes": [b, c]}, 1)
        text = (self.data / sr.NAME).read_text(encoding="utf-8")
        self.assertIn("Since the last scan: 1 new, 1 gone\n  + Super Nintendo: Cedar.sfc\n  - Super Nintendo: Amber.sfc\n", text)
        self.assert_clean(text + (self.data / sr.GAMES).read_text(encoding="utf-8"))           # (the kept list: the same safe names)
        many = [self.game("snes", f"roms/m{k}.sfc") for k in range(sr.MOST_CHANGES + 7)]
        sr.write(self.data, {"snes": many}, 1)
        text = (self.data / sr.NAME).read_text(encoding="utf-8")
        self.assertIn(f"Since the last scan: {sr.MOST_CHANGES + 7} new, 2 gone", text)
        self.assertIn("  + ... and 7 more", text)
        self.assertEqual(text.count("  + Super Nintendo: "), sr.MOST_CHANGES)
        for odd in ("{", "7", '{"a": 1}'):
            (self.data / sr.GAMES).write_text(odd, encoding="utf-8")
            sr.write(self.data, {"snes": [a]}, 1)
            self.assertIn("this is the first report", (self.data / sr.NAME).read_text(encoding="utf-8"), odd)

    def test_settle_waits_for_its_threads(self):
        import threading
        import time
        done, hold = [], threading.Event()                    # ("other" waits until after settle(): no race on who finishes first)
        threading.Thread(target=lambda: (hold.wait(5), done.append("other")), name="other", daemon=True).start()
        for name in ("scan-report", "report-zip"):
            threading.Thread(target=lambda n=name: (time.sleep(0.2), done.append(n)), name=name, daemon=True).start()
        sr.settle()
        self.assertEqual(sorted(done), ["report-zip", "scan-report"])                          # (both waited for; "other" not)
        hold.set()

    def test_never_raises(self):
        with mock.patch.object(sr, "text", side_effect=RuntimeError("odd")), self.assertLogs("cartshelf.pc.scan_report", "ERROR"):
            self.assertIsNone(sr.write(self.data, {}, 1))

    def test_archive_looks_are_capped_and_skip_cloud_files(self):
        lib = {"snes": [self.game("snes", f"roms/p{k}.zip", data=zipped(f"g{k}.sfc")) for k in range(4)]}
        with mock.patch.object(sr, "MOST_ARCHIVES", 2):
            text = sr.text(lib, 1, self.data, when=0)
        self.assertEqual(text.count(".zip > "), 2)
        real = rom_places._attributes
        with mock.patch.object(rom_places, "_attributes", lambda p: 0x400000 if Path(p).suffix == ".zip" else real(p)), \
                mock.patch("cartshelf.pc.disc_look.zip_names", side_effect=AssertionError("opened")):
            text = sr.text(lib, 1, self.data, when=0)
        self.assertNotIn(".zip > ", text)


class Hooked(unittest.TestCase):
    def test_after_every_scan_on_the_pc_only(self):
        from cartshelf.app import App
        for build, dry, want in (("pc", False, 1), ("sp", False, 0), ("android", False, 0), ("pc", True, 0)):
            me = SimpleNamespace(build=build, cfg=SimpleNamespace(dry_run=dry, data_dir=Path("x")))
            with mock.patch("cartshelf.pc.scan_report.write") as w, mock.patch("cartshelf.pc.report_zip.write"):     # (the zip: test_pc_report_zip)
                App._scan_report(me, {"a": []}, 1.5)
                for t in threading.enumerate():                                              # (written on its own thread)
                    if t.name == "scan-report":
                        t.join(5)
            self.assertEqual(w.call_count, want, (build, dry))
        import inspect
        src = inspect.getsource(App)
        self.assertEqual(src.count("self._scan_report("), 3)                                 # the start's scan, the quiet one, Rescan games


if __name__ == "__main__":
    unittest.main()
