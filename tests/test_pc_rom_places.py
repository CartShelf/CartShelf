"""pc/rom_places.py (stage 2, owner 2026-11-25): loosely named folders, more ROM folders, Dolphin's game folders. Made-up folders and tiny made-up disc
headers in a temporary folder; nothing of this PC is read, nothing started, no dialog opened."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import config, library, menus, pc, rom_setup  # noqa: E402
from cartshelf.pc import custom_menus, emulator_places as places, emulators as em, rom_places as rp  # noqa: E402

GC_DISC = b"GALE01" + b"\0" * 0x16 + rp.GC + b"\0" * 0x40
WII_DISC = b"RSBE01" + b"\0" * 0x12 + rp.WII + b"\0" * 0x44


def packed(kind, disc_type) -> bytes:
    if kind in ("RVZ", "WIA"):
        return kind.encode() + b"\x01" + b"\0" * (0x48 - 4) + struct.pack(">I", disc_type) + b"\0" * 0x20
    if kind == "GCZ":
        return struct.pack("<II", 0xB10BC001, disc_type) + b"\0" * 0x60
    raise ValueError(kind)


class Names(unittest.TestCase):
    def test_folder_names(self):
        for name, want in (("GC and Wii", {"gc", "wii"}), ("GameCube ISOs", {"gc"}), ("n64 roms (USA)", {"n64"}), ("Nintendo - Super Nintendo Entertainment System", {"snes"}),
                           ("Nintendo - Nintendo Entertainment System", {"nes"}), ("Wii U", {"wiiu"}), ("WiiU games", {"wiiu"}), ("Wii", {"wii"}), ("Game Boy Advance", {"gba"}),
                           ("Nintendo - Game Boy Color", {"gbc"}), ("gameboy", {"gb"}), ("gcisos", {"gc"}), ("n64roms", {"n64"}), ("PS2 & PSP", {"ps2", "psp"}),
                           ("Sony - PlayStation 2", {"ps2"}), ("PlayStation", {"psx"}), ("Dreamcast (Redump)", {"dreamcast"}), ("Nintendo DS", {"nds"}), ("3DS", {"n3ds"}),
                           ("Switch games", {"switch"}), ("SNES_roms", {"snes"}), ("snes-roms", {"snes"}), ("Super Famicom", {"snes"}), ("GENESIS", {"megadrive"}),
                           ("Sega", set()), ("Nintendo", set()), ("ROMS (backup) 2", set()), ("My Games", set()), ("Downloads", set()), ("Spiele", set()), ("", set()),
                           ("Retroarch", set()), ("Games", set()), ("nes classics", {"nes"}), ("Wii and Wii U", {"wii", "wiiu"}), ("ゲーム", set()), ("Pokémon", set()),
                           ("gamecube.bak", {"gc"}), ("windows", set()), ("snesdev", set()), ("dsp", set()), ("gbaemu", set())):
            self.assertEqual(rp.systems_in(name), want, name)


class Discs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def put(self, name, data) -> Path:
        p = self.base / name
        p.write_bytes(data)
        return p

    def test_what_a_disc_says(self):
        for name, data, want in (("a.iso", GC_DISC, "gc"), ("b.iso", WII_DISC, "wii"), ("c.rvz", packed("RVZ", 1), "gc"), ("d.rvz", packed("RVZ", 2), "wii"),
                                 ("e.wia", packed("WIA", 2), "wii"), ("f.gcz", packed("GCZ", 0), "gc"), ("g.gcz", packed("GCZ", 1), "wii"), ("h.wbfs", b"WBFS" + b"\0" * 60, "wii"),
                                 ("i.ciso", b"CISO" + b"\0" * (0x8000 - 4) + WII_DISC, "wii"), ("j.ciso", b"CISO" + b"\0" * 10, None), ("k.rvz", packed("RVZ", 3), None),
                                 ("l.iso", b"\0" * 0x8000 + b"\x01CD001" + b"\0" * 100, None), ("m.iso", b"", None), ("n.iso", b"x" * 10, None), ("o.rvz", b"RVZ\x01" + b"\0" * 10, None)):
            self.assertEqual(rp.disc_of(self.put(name, data)), want, name)
        self.assertIsNone(rp.disc_of(self.base / "none.iso"))
        self.assertIsNone(rp.disc_of(self.base))

    def test_reads_little(self):
        p = self.put("big.iso", b"x" * (1 << 20))
        real = open
        read = []

        def counting(*a, **k):
            f = real(*a, **k)
            r = f.read
            f2 = mock.Mock(wraps=f)
            f2.read = lambda n=-1: read.append(n) or r(n)
            f2.__enter__ = lambda s: f2
            f2.__exit__ = lambda s, *e: f.close()
            return f2
        with mock.patch("builtins.open", counting):
            rp.disc_of(p)
        self.assertTrue(read and all(0 < n <= 0x60 for n in read), read)

    def test_decided_per_file(self):
        systems = rp._systems()
        gc, wii, plain = self.put("g.iso", GC_DISC), self.put("w.rvz", packed("RVZ", 2)), self.put("win.iso", b"\0" * 0x8000 + b"\x01CD001" + b"\0" * 64)
        for path, named, want in ((gc, {"gc", "wii"}, "gc"), (wii, {"gc", "wii"}, "wii"), (plain, {"gc", "wii"}, None), (gc, {"wii"}, None), (gc, {"gc"}, "gc"),
                                  (plain, {"gc"}, None), (self.put("x.z64", b"\x80\x37\x12\x40"), {"n64"}, "n64"), (self.put("y.txt", b""), {"n64"}, None),
                                  (self.put("z.sfc", b""), {"snes", "nes"}, "snes"), (self.put("p.iso", b""), {"ps2", "psp"}, None), (self.put("q.cso", b""), {"ps2", "psp"}, None)):
            self.assertEqual(rp.decide(path, named, systems), want, (path.name, named))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for p in (mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch("os.startfile", create=True, side_effect=AssertionError("started")),
                  mock.patch.object(places, "Windows", side_effect=AssertionError("this PC")), mock.patch.object(em, "_registry", lambda *a: None),
                  mock.patch.dict(os.environ, {"APPDATA": str(self.base / "ad"), "USERPROFILE": str(self.base / "home"), "ProgramFiles": str(self.base / "pf")}),
                  mock.patch("shutil.which", lambda n: None), mock.patch.object(custom_menus, "pick_folder", side_effect=AssertionError("a dialog")),
                  mock.patch.object(places, "find", lambda i: []), mock.patch.object(pc, "esde_install", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop(places.ENV, None)
        pc._TABLES.clear()
        self.addCleanup(pc._TABLES.clear)
        self.cfg = SimpleNamespace(roms_dir=self.base / "roms", data_dir=self.base / "data", labels_dir=self.base / "data" / "labels")
        self.cfg.data_dir.mkdir()

    def put(self, rel, data=b"") -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def found(self):
        return {sid: sorted(str(g.path.relative_to(self.base)).replace("\\", "/") for g in v) for sid, v in rp.games(self.cfg).items()}


class Folders(Base):
    def test_friend_s_folders(self):
        self.put("roms/GC and Wii/Melee.iso", GC_DISC)
        self.put("roms/GC and Wii/Brawl.rvz", packed("RVZ", 2))
        self.put("roms/GC and Wii/Windows 11.iso", b"\0" * 0x8000 + b"\x01CD001" + b"\0" * 64)
        self.put("roms/GC and Wii/notes.txt")
        self.put("roms/n64 roms (USA)/Mario.z64")
        self.put("roms/My Games/psx/Crash.cue")
        self.put("roms/gc/Exact.iso", GC_DISC)                       # (library.scan's own: not here)
        self.put("roms/Sega/Sonic.md")                               # "Sega" says nothing
        self.assertEqual(self.found(), {"gc": ["roms/GC and Wii/Melee.iso"], "wii": ["roms/GC and Wii/Brawl.rvz"], "n64": ["roms/n64 roms (USA)/Mario.z64"],
                                        "psx": ["roms/My Games/psx/Crash.cue"]})

    def test_a_game_lying_loose_at_the_top_of_the_rom_folder(self):
        """Friend's PC, 2026-11-27: "Advance Wars (USA) (Rev 1).zip" (a .gba inside) at the top of the ROM folder was on no shelf and not in Not sure."""
        import zipfile
        with zipfile.ZipFile(self.base / "aw.zip", "w") as z:
            z.writestr("Advance Wars (USA) (Rev 1).gba", b"x" * 64)
        self.put("roms/Advance Wars (USA) (Rev 1).zip", (self.base / "aw.zip").read_bytes())
        self.put("roms/Mystery.zip", b"PK nothing")                  # can't be told: Not sure, never a shelf
        self.put("roms/readme.txt")
        self.put("roms/gba/Kept.gba")                                # (library.scan's own: not here)
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})
        got = rp.games(self.cfg)
        self.assertEqual({sid: [g.path.name for g in v] for sid, v in got.items()}, {"gba": ["Advance Wars (USA) (Rev 1).zip"]})
        self.assertEqual(got["gba"][0].key, "gba:@/Advance Wars (USA) (Rev 1).zip")
        self.assertEqual([(e[0].name, e[1]) for e in rp.SEEN["unsure"]], [("Mystery.zip", self.base / "roms")])

    def test_the_rom_folder_s_own_name_says_nothing(self):
        self.cfg.roms_dir = self.base / "GBA roms"
        self.put("GBA roms/Fern.sfc")                                # in a folder NAMED gba this would be "don't agree"; at the top it is unsorted
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})
        rp.games(self.cfg)
        self.assertEqual([e[3] for e in rp.SEEN["unsure"]], ["the folder's name doesn't say which console"])

    def test_keys_are_steady_and_apart(self):
        self.put("roms/GameCube ISOs/A.iso", GC_DISC)
        self.put("more/GameCube ISOs/A.iso", GC_DISC)
        rp.set_folders(self.cfg, [self.base / "more"])
        keys = sorted(g.key for v in rp.games(self.cfg).values() for g in v)
        tag = rp._root_tag(1, self.base / "more")
        self.assertEqual(keys, sorted(["gc:@/GameCube ISOs/A.iso", f"gc:@{tag}/GameCube ISOs/A.iso"]))
        self.put("other/GameCube ISOs/B.iso", GC_DISC)
        for folders in ([self.base / "other", self.base / "more"], [self.base / "more"], [self.base / "more", self.base / "other"]):
            rp.set_folders(self.cfg, folders)                                              # added before it, taken away, after it: the same key
            self.assertIn(f"gc:@{tag}/GameCube ISOs/A.iso", [g.key for v in rp.games(self.cfg).values() for g in v], folders)
        self.cfg.roms_dir = self.base / "roms2"                                            # the ROM folder moved: its games keep theirs
        self.put("roms2/GameCube ISOs/A.iso", GC_DISC)
        self.assertIn("gc:@/GameCube ISOs/A.iso", [g.key for v in rp.games(self.cfg).values() for g in v])
        self.assertEqual(len(tag), 8)
        self.assertNotEqual(tag, rp._root_tag(1, self.base / "other"))

    def test_a_further_folder_that_is_a_system_folder_itself(self):
        self.put("D/ISOs/x.iso", GC_DISC)
        self.put("D/GameCube/y.iso", GC_DISC)
        self.put("D/n64/z.z64")
        rp.set_folders(self.cfg, [self.base / "D" / "GameCube", self.base / "D"])
        self.put("D/ISOs/w.iso", b"\0" * 40000)
        self.assertEqual(self.found(), {"gc": ["D/GameCube/y.iso", "D/ISOs/x.iso"], "n64": ["D/n64/z.z64"]})     # "ISOs" says nothing: what is in it does
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["w.iso"])
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})

    def test_a_named_folder_below_a_named_one(self):
        self.put("roms/Nintendo/GC and Wii/Wii/a.wbfs", b"WBFS" + b"\0" * 64)
        self.put("roms/Nintendo/GC and Wii/b.iso", GC_DISC)
        self.assertEqual(self.found(), {"gc": ["roms/Nintendo/GC and Wii/b.iso"], "wii": ["roms/Nintendo/GC and Wii/Wii/a.wbfs"]})

    def test_a_further_folder_named_for_a_system(self):
        self.put("D/GameCube/y.iso", GC_DISC)
        rp.set_folders(self.cfg, [self.base / "D" / "GameCube"])
        self.assertEqual(self.found(), {"gc": ["D/GameCube/y.iso"]})

    def test_a_folder_inside_says_otherwise(self):
        self.put("roms/GC and Wii/GC/a.wbfs", b"WBFS" + b"\0" * 64)
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})
        self.assertEqual(self.found(), {})
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["a.wbfs"])

    def test_gone_or_odd_folders(self):
        (self.cfg.data_dir / rp.FILE).write_text(json.dumps({"folders": [str(self.base / "gone"), 7, "", None]}), encoding="utf-8")
        self.assertEqual(rp.extra_folders(self.cfg.data_dir), [self.base / "gone"])
        self.assertEqual(self.found(), {})
        for odd in ("{", "[]", '{"folders": 3}'):
            (self.cfg.data_dir / rp.FILE).write_text(odd, encoding="utf-8")
            self.assertEqual(rp.extra_folders(self.cfg.data_dir), [], odd)

    def test_nothing_is_written_beside_the_games(self):
        self.put("roms/GC and Wii/Melee.iso", GC_DISC)
        before = sorted(p for p in (self.base / "roms").rglob("*"))
        rp.games(self.cfg)
        self.assertEqual(sorted(p for p in (self.base / "roms").rglob("*")), before)


class Dolphin(Base):
    def ini(self, where, text):
        p = self.put(where, text.encode())
        return p

    def test_its_folders(self):
        self.ini("ad/Dolphin Emulator/Config/Dolphin.ini", "[General]\nISOPaths = 2\nISOPath0 = " + str(self.base / "isos") + "\nISOPath1 = relative\n"
                 "RecursiveISOPaths = True\nISOPathsMore = " + str(self.base / "x") + "\n[Interface]\nISOPath2 = " + str(self.base / "no") + "\n")
        self.assertEqual(rp.dolphin_folders(None), [self.base / "isos"])
        exe = self.put("emu/Dolphin.exe")
        self.put("emu/portable.txt")
        self.ini("emu/User/Config/Dolphin.ini", "[General]\nISOPath0 = " + str(self.base / "portable isos") + "\n")
        self.assertEqual(rp.dolphin_folders(exe), [self.base / "portable isos"])
        self.assertEqual(rp.dolphin_folders(self.base / "elsewhere" / "Dolphin.exe"), [self.base / "isos"])
        other = self.put("emu2/Dolphin.exe")
        self.ini("emu2/User/Config/Dolphin.ini", "[General]\nISOPath0 = " + str(self.base / "not portable") + "\n")
        self.assertEqual(rp.dolphin_folders(other), [self.base / "isos"])

    def test_none(self):
        self.assertEqual(rp.dolphin_folders(None), [])
        self.ini("home/Documents/Dolphin Emulator/Config/Dolphin.ini", "garbage\n[General\n=\n")
        self.assertEqual(rp.dolphin_folders(None), [])

    def test_pcsx2_and_duckstation(self):
        a, b, c = self.base / "ps2 a", self.base / "ps2 b", self.base / "psx"
        text = lambda *ps: "[UI]\nPaths = " + str(self.base / "no") + "\n[GameList]\n" + "".join(f"{k} = {p}\n" for k, p in ps) + "Paths = relative\nExcludedPaths = " + str(self.base / "x") + "\n"
        self.ini("home/Documents/PCSX2/inis/PCSX2.ini", text(("RecursivePaths", a), ("Paths", b)))
        self.assertEqual(rp.pcsx2_folders(None), [a, b])
        exe = self.put("pcsx2/pcsx2-qt.exe")
        self.put("pcsx2/portable.txt")
        self.ini("pcsx2/inis/PCSX2.ini", text(("Paths", c)))
        self.assertEqual(rp.pcsx2_folders(exe), [c])
        other = self.put("pcsx2b/pcsx2-qt.exe")
        self.ini("pcsx2b/inis/PCSX2.ini", text(("Paths", c)))                              # not portable: its inis beside it don't count
        self.assertEqual(rp.pcsx2_folders(other), [a, b])
        self.assertEqual(rp.duckstation_folders(None), [])
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.base / "lad")}):
            self.ini("lad/DuckStation/settings.ini", text(("RecursivePaths", c)))
            self.assertEqual(rp.duckstation_folders(None), [c])
            self.ini("home/Documents/DuckStation/settings.ini", text(("Paths", a)))
            self.assertEqual(rp.duckstation_folders(None), [a])                     # old installs: Documents first
            duck = self.put("duck/duckstation-qt-x64-ReleaseLTCG.exe")
            self.ini("duck/settings.ini", text(("Paths", b)))                          # portable: settings.ini beside it
            self.assertEqual(rp.duckstation_folders(duck), [b])

    def test_offered_until_added(self):
        p = mock.patch("cartshelf.pc.emulator_places.allowed", return_value=True)       # (made-up settings files only: APPDATA is a temp folder)
        p.start()
        self.addCleanup(p.stop)
        isos = self.base / "isos"
        isos.mkdir()
        self.ini("ad/Dolphin Emulator/Config/Dolphin.ini", f"[General]\nISOPath0 = {isos}\nISOPath1 = {self.base / 'roms' / 'gc'}\nISOPath2 = {self.base / 'gone'}\n")
        (self.base / "roms" / "gc").mkdir(parents=True)
        self.assertEqual(rp.offered(self.cfg), [("Dolphin", isos)])
        self.ini("home/Documents/PCSX2/inis/PCSX2.ini", f"[GameList]\nPaths = {isos}\n")
        self.assertEqual(rp.offered(self.cfg), [("Dolphin", isos)])                        # once, though two emulators know it
        rp.set_folders(self.cfg, [isos])
        self.assertEqual(rp.offered(self.cfg), [])


class Page(Base):
    def setUp(self):
        super().setUp()
        from cartshelf.app import App
        self.put("roms/nes/A.nes")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch.object(rom_setup, "candidates", lambda: [])):
            p.start()
            self.addCleanup(p.stop)
        with mock.patch("cartshelf.pc.sources", return_value=[]):
            self.app = App(config.load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.app.menu, self.app.cfg.animations = None, False

    def press(self, label):
        self.app.menu.sel = next(i for i, it in enumerate(self.app.menu.items) if it.label.startswith(label))
        self.app.on_action("a")
        self.app.render()

    def test_add_and_take_away(self):
        more = self.base / "D" / "Games"
        self.put("D/Games/GC and Wii/m.iso", GC_DISC)
        self.app.menu = menus.library_page(self.app).load()
        self.press(rom_setup.TITLE)
        self.press("More folders")
        self.assertEqual([i.label for i in self.app.menu.items], ["Add a folder ..."])
        self.assertTrue(self.app.menu.paragraph)
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(more)), mock.patch.object(self.app, "rescan_now") as rescan:
            self.press("Add a folder")
        rescan.assert_called_once()
        self.assertEqual(json.loads((self.base / "data" / rp.FILE).read_text(encoding="utf-8")), {"folders": [str(more)]})
        self.assertEqual([i.label for i in self.app.menu.items], [str(more), "Add a folder ..."])
        with mock.patch.object(rom_setup, "pick_folder", return_value=str(more)), mock.patch.object(self.app, "notify") as said:
            self.press("Add a folder")
        self.assertIn("already", said.call_args.args[0])
        with mock.patch.object(rom_setup, "pick_folder", return_value=None):
            self.press("Add a folder")
        self.assertEqual(self.app.menu.items[0].right, "Remove")
        with mock.patch.object(self.app, "rescan_now"):
            self.press(str(more))                                                            # (Remove on its row: one press)
        self.assertEqual((self.app.menu.title, [i.label for i in self.app.menu.items]), ("More folders", ["Add a folder ..."]))
        self.assertTrue((self.base / "D/Games/GC and Wii/m.iso").is_file())

    def test_the_games_come_onto_the_shelves(self):
        self.put("roms/GC and Wii/Melee.iso", GC_DISC)
        pc._CFG[0] = self.app.cfg
        self.addCleanup(pc._CFG.__setitem__, 0, None)
        got = library.scan(self.app.cfg.roms_dir, self.app.cfg.labels_dir, sources=[lambda: rp.games(self.app.cfg)], systems=self.app.scan_systems)
        self.assertEqual([g.title for g in got.get("gc", [])], ["Melee"])

    def test_the_sources_have_it_once_set_up(self):
        pc._CFG[0] = None
        self.addCleanup(pc._CFG.__setitem__, 0, None)
        n = len(pc.sources())
        pc._CFG[0] = self.app.cfg
        self.assertEqual(len(pc.sources()), n + 1)


class Handheld(unittest.TestCase):
    def test_never_on_the_handheld_or_android(self):
        root = Path(rp.__file__).resolve().parent.parent
        for p in [*root.glob("*.py"), *(root / "android").glob("*.py")]:
            if p.name != "rom_setup.py":
                self.assertNotIn("rom_places", p.read_text(encoding="utf-8"), p.name)


del Base

if __name__ == "__main__":
    unittest.main()
