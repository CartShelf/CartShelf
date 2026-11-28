"""Stage 2b / 2c: PlayStation discs by what is in them (pc/disc_look.py), files that aren't sure (never on a shelf) and the user's answers. Made-up disc
images of a few KB in a temporary folder; nothing of this PC is read."""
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

from cartshelf import config, menus, pc, rom_setup  # noqa: E402
from cartshelf.pc import custom_menus, disc_look, emulator_places as places, emulators as em, rom_places as rp  # noqa: E402

SECTOR = 2048


def iso(files: dict, raw=False, mode=2) -> bytes:
    """A made-up ISO 9660 disc: a root folder with these files (name -> content), nothing else."""
    sectors = {18: b""}
    root, at = b"", 20

    def rec(name: bytes, where: int, size: int, flags=0) -> bytes:
        body = struct.pack("<BI", 0, where) + struct.pack(">I", where) + struct.pack("<I", size) + struct.pack(">I", size) + b"\0" * 7 + bytes([flags]) + b"\0\0" + \
            struct.pack("<H", 1) + struct.pack(">H", 1) + bytes([len(name)]) + name
        body = bytes([len(body) + 1 + (len(body) + 1) % 2]) + body
        return body + b"\0" * (body[0] - len(body))
    root += rec(b"\x00", 18, SECTOR, 2) + rec(b"\x01", 18, SECTOR, 2)
    for name, content in files.items():
        folder = content is None
        root += rec(name.encode() + (b"" if folder else b";1"), at, SECTOR if folder else len(content), 2 if folder else 0)
        sectors[at] = content or b""
        at += 1
    sectors[18] = root
    pvd = b"\x01CD001\x01" + b"\0" * (156 - 7) + rec(b"\0", 18, SECTOR, 2)
    sectors[16] = pvd
    n = max(sectors) + 1
    out = bytearray()
    for k in range(n):
        data = sectors.get(k, b"").ljust(SECTOR, b"\0")
        if raw:
            out += b"\x00" + b"\xff" * 10 + b"\x00" + b"\0\0\0" + bytes([mode]) + (b"\0" * 8 if mode == 2 else b"") + data + b"\0" * (2352 - 16 - (8 if mode == 2 else 0) - SECTOR)
        else:
            out += data
    return bytes(out)


PS2 = {"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_200.62;1\r\nVER = 1.00\r\n", "SLUS_200.62": b"x"}
PS1 = {"SYSTEM.CNF": b"BOOT = cdrom:\\SCUS_944.26;1\r\nTCB = 4\r\n", "SCUS_944.26": b"x"}


class Look(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def put(self, name, data):
        p = self.base / name
        p.write_bytes(data)
        return p

    def test_what_is_on_it(self):
        for name, data, want in (("a.iso", iso(PS2), ("ps2", "")), ("b.iso", iso(PS1), ("psx", "")), ("c.bin", iso(PS1, raw=True), ("psx", "")),
                                 ("c1.bin", iso(PS1, raw=True, mode=1), ("psx", "")), ("d.iso", iso({"PSP_GAME": None, "UMD_DATA.BIN": b"x"}), ("psp", "")),
                                 ("e.iso", iso({"PS3_GAME": None, "PS3_DISC.SFB": b"x"}), ("ps3", "")), ("f.iso", iso({"SOURCES": None, "BOOTMGR": b"x", "EFI": None, "BOOT": None}), (None, "Windows")),
                                 ("g.iso", iso({"CASPER": None, "ISOLINUX": None}), (None, "Linux")),
                                 ("f2.iso", iso({"SOURCES": None, "BOOT": None}), (None, "Windows")), ("f3.iso", iso({"SOURCES": None, "DATA": None}), (None, "")),
                                 ("p.iso", (lambda d: d[:16 * SECTOR] + b"\x02" + d[16 * SECTOR + 1:])(iso(PS2)), (None, "")), ("h.iso", iso({"VIDEO_TS": None, "AUDIO_TS": None}), (None, "a film")),
                                 ("i.iso", iso({"README.TXT": b"x", "SETUP.EXE": b"x"}), (None, "")), ("j.iso", b"\0" * 40000, (None, "")), ("k.iso", b"", (None, "")),
                                 ("l.iso", b"\0" * (16 * SECTOR) + b"\x01CD001" + b"\xff" * 200, (None, "")), ("m.iso", iso({"SYSTEM.CNF": b"VER = 1\r\n"}), (None, ""))):
            self.assertEqual(disc_look.look(self.put(name, data)), want, name)
        self.assertEqual(disc_look.look(self.base / "none.iso"), (None, ""))

    def test_damaged_never_raises(self):
        import random
        rng = random.Random(3)
        good = bytearray(iso(PS2))
        for _ in range(400):
            b = bytearray(good)
            for _ in range(rng.randint(1, 30)):
                b[rng.randrange(16 * SECTOR, len(b))] = rng.randrange(256)
            disc_look.look(self.put("x.iso", bytes(b[:rng.randint(0, len(b))])))


def chd(tag: bytes, version=5) -> bytes:
    head = bytearray(b"MComprHD" + bytes(116))
    struct.pack_into(">I", head, 12, version)
    struct.pack_into(">Q", head, 48 if version == 5 else 36, 200)
    meta = bytes(200 - len(head)) + tag + b"\x01" + b"\0\0\x10" + bytes(8) + b"TRACK:1 TYPE:MODE1"
    return bytes(head) + meta


def zipped(*names) -> bytes:
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    return b.getvalue()


class Packed(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def put(self, name, data):
        p = self.base / name
        p.write_bytes(data)
        return p

    def test_chd(self):
        for name, data, want in (("a.chd", chd(b"CHGD"), "gd"), ("b.chd", chd(b"CHT2"), "cd"), ("c.chd", chd(b"CHCD", 4), "cd"), ("d.chd", chd(b"DVD "), "dvd"),
                                 ("e.chd", chd(b"XXXX"), ""), ("f.chd", b"MComprHD" + bytes(10), ""), ("g.chd", b"nothing", ""), ("h.chd", chd(b"CHGD", 2), "")):
            self.assertEqual(disc_look.chd_kind(self.put(name, data)), want, name)
        loop = bytearray(chd(b"XXXX"))
        struct.pack_into(">Q", loop, 208, 200)                                    # a chain that points at itself
        self.assertEqual(disc_look.chd_kind(self.put("loop.chd", bytes(loop))), "")
        self.assertEqual(rp.what_disc(self.put("gd.chd", chd(b"CHGD"))), ("dreamcast", ""))
        self.assertEqual(rp.what_disc(self.put("cd.chd", chd(b"CHT2"))), (None, ""))

    def test_zip(self):
        for names, want in ((("Amber Coast.sfc",), "snes"), (("a.gba", "readme.txt"), "gba"), (("a.nes", "b.nes", "info.nfo"), "nes"), (("a.sfc", "b.gba"), None), (("a.sfc", "game.exe"), None),
                            (("a.bin", "b.bin"), None), (("game.exe",), None), (("x.txt",), None), ((), None), (("sub/c.z64",), "n64")):
            self.assertEqual(rp.what_disc(self.put("x.zip", zipped(*names))), (want, ""), names)
        self.assertEqual(rp.what_disc(self.put("broken.zip", b"PK\x03\x04 nothing")), (None, ""))
        self.assertEqual(disc_look.zip_names(self.put("y.zip", zipped("a.nes"))), ["a.nes"])


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for p in (mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch.object(places, "Windows", side_effect=AssertionError("this PC")),
                  mock.patch.object(em, "_registry", lambda *a: None), mock.patch.dict(os.environ, {"APPDATA": str(self.base / "ad"), "USERPROFILE": str(self.base / "home")}),
                  mock.patch("shutil.which", lambda n: None), mock.patch.object(custom_menus, "pick_folder", side_effect=AssertionError("a dialog")),
                  mock.patch.object(places, "find", lambda i: []), mock.patch.object(pc, "esde_install", lambda: None)):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = SimpleNamespace(roms_dir=self.base / "roms", data_dir=self.base / "data", labels_dir=self.base / "data" / "labels")
        self.cfg.data_dir.mkdir()
        self.addCleanup(rp.SEEN.update, {"unsure": [], "not_games": 0})

    def put(self, rel, data=b"") -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def found(self):
        return {sid: sorted(g.path.name for g in v) for sid, v in rp.games(self.cfg).items()}


class Sorted(Base):
    def test_mixed_isos(self):
        self.put("roms/mixed ISOs/Gran.iso", iso(PS2))
        self.put("roms/mixed ISOs/Crash.bin", iso(PS1, raw=True))
        self.put("roms/mixed ISOs/Win11.iso", iso({"SOURCES": None, "BOOTMGR": b"x"}))
        self.put("roms/mixed ISOs/film.iso", iso({"VIDEO_TS": None}))
        self.put("roms/mixed ISOs/disc1.iso", b"\0" * 50000)
        self.put("roms/mixed ISOs/pack.zip", b"PK")
        self.put("roms/mixed ISOs/Fern Gate.zip", zipped("Fern Gate.sfc"))
        self.put("roms/mixed ISOs/Iris.chd", chd(b"CHGD"))
        self.put("roms/mixed ISOs/notes.txt")
        self.assertEqual(self.found(), {"ps2": ["Gran.iso"], "psx": ["Crash.bin"], "snes": ["Fern Gate.zip"], "dreamcast": ["Iris.chd"]})
        self.assertEqual(sorted(e[0].name for e in rp.SEEN["unsure"]), ["disc1.iso", "pack.zip"])
        self.assertEqual(rp.SEEN["not_games"], 2)
        self.assertEqual({e[0].name: e[3] for e in rp.SEEN["unsure"]}["pack.zip"], "an archive; what is in it wasn't opened")

    def test_a_folder_that_names_one_system_and_a_disc_that_says_another(self):
        self.put("roms/PS2 games/Crash.iso", iso(PS1))
        self.put("roms/PS2 games/Gran.iso", iso(PS2))
        self.assertEqual(self.found(), {"ps2": ["Gran.iso"]})
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], ["Crash.iso"])

    def test_a_zip_in_a_named_folder_that_doesn_t_say(self):
        self.put("roms/SNES roms/a.zip", zipped("a.sfc"))
        self.put("roms/SNES roms/b.zip", zipped("data.dat"))
        self.put("roms/SNES roms/c.zip", zipped("c.gba"))
        self.assertEqual(self.found(), {"snes": ["a.zip"]})
        self.assertEqual(sorted(e[0].name for e in rp.SEEN["unsure"]), ["b.zip", "c.zip"])

    def test_answers_count_until_the_file_changes(self):
        a = self.put("roms/stuff/disc1.iso", b"\0" * 50000)
        b = self.put("roms/stuff/old.zip", b"PK")
        self.found()
        self.assertEqual(len(rp.SEEN["unsure"]), 2)
        self.assertTrue(rp.answer(self.cfg, [a], "ps2"))
        self.assertTrue(rp.answer(self.cfg, [b], "no"))
        got = rp.games(self.cfg)
        self.assertEqual(([g.key for g in got["ps2"]], rp.SEEN["unsure"]), (["ps2:@/stuff/disc1.iso"], []))
        os.utime(a, (a.stat().st_atime, a.stat().st_mtime + 100))                # the same size, changed
        self.assertEqual((self.found(), [e[0].name for e in rp.SEEN["unsure"]]), ({}, ["disc1.iso"]))
        rp.answer(self.cfg, [a], "ps2")
        a.write_bytes(b"\0" * 50001)
        self.assertEqual((self.found(), [e[0].name for e in rp.SEEN["unsure"]]), ({}, ["disc1.iso"]))
        data = json.loads((self.cfg.data_dir / rp.ANSWERS).read_text(encoding="utf-8"))
        self.assertEqual(sorted(v["is"] for v in data["answers"].values()), ["no", "ps2"])

    def test_odd_answers_file(self):
        p = self.put("roms/stuff/disc1.iso", b"\0" * 50000)
        k = json.dumps(rp._norm(p))
        for odd in ("{", "[]", '{"answers": 7}', '{"answers": {"x": 3, "y": {"is": 4}}}', '{"answers": {%s: 3}}' % k, '{"answers": {%s: {"is": 4}}}' % k):
            (self.cfg.data_dir / rp.ANSWERS).write_text(odd, encoding="utf-8")
            self.assertEqual((self.found(), len(rp.SEEN["unsure"])), ({}, 1), odd)

    def test_a_cue_speaks_for_its_bin(self):
        self.put("roms/stuff/Game.cue", b'FILE "Game.bin" BINARY')
        self.put("roms/stuff/Game.bin", b"\0" * 5000)
        self.put("roms/psx/x.cue")
        self.found()
        self.assertEqual([e[0].name for e in rp.SEEN["unsure"]], [])


class Page(Base):
    def setUp(self):
        super().setUp()
        from cartshelf.app import App
        self.put("roms/nes/A.nes")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch.object(rom_setup, "candidates", lambda: []),
                  mock.patch.object(pc, "_CFG", [None])):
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

    def test_six_a_page(self):
        for i in range(14):
            self.put(f"roms/stuff/disc{i:02}.iso", b"\0" * (50000 + i))
        rp.games(self.app.cfg)
        self.app.menu = rp.not_sure_page(self.app).load()
        labels = [i.label for i in self.app.menu.items]
        self.assertEqual((len(labels), labels[1], labels[-1]), (9, "Answer a whole folder ...", "More ...   8"))
        self.assertNotIn(str(self.base), " ".join(labels))                                  # the folder is in the help line
        self.assertIn("In ", self.app.menu.items[2].help)
        self.press("disc00")
        self.press("More")
        self.assertEqual((len(self.app.menu.items), self.app.menu.items[-1].label), (9, "More ...   2"))
        self.press("More")
        self.assertEqual(len(self.app.menu.items), 4)
        self.press("disc13")
        self.press("The chosen ones")
        with mock.patch.object(self.app, "rescan_now"):
            self.press("Not a game")
        said = json.loads((self.base / "data" / rp.ANSWERS).read_text(encoding="utf-8"))["answers"]
        self.assertEqual(sorted(Path(k).name for k in said), ["disc00.iso", "disc13.iso"])

    def test_tick_a_whole_folder(self):
        for i in range(3):
            self.put(f"roms/PS2 stuff/d{i}.iso", b"\0" * (50000 + i))
            self.put(f"roms/other/e{i}.iso", b"\0" * (60000 + i))
        self.put("roms/alone/f.iso", b"\0" * 70000)
        rp.games(self.app.cfg)
        self.app.menu = rp.not_sure_page(self.app).load()
        self.press("Answer a whole folder")
        rows = [(i.label, i.help) for i in self.app.menu.items]
        self.assertEqual([r[0] for r in rows], ["other   3 files", "PS2 stuff   3 files"])          # (one file alone: ticked on the list itself)
        self.assertTrue(rows[1][1].startswith("In ") and rows[1][1].endswith("PS2 stuff"))
        with mock.patch.object(self.app, "notify") as note:
            self.press("PS2 stuff")
        note.assert_called_once_with("3 chosen", 2)
        self.assertEqual((self.app.menu.title, self.app.menu.items[self.app.menu.sel].label), (rp.NOT_SURE, "The chosen ones are ..."))
        on = {i.label.split()[0] for i in self.app.menu.items if i.kind == "toggle" and i.get()}
        self.assertIn("d1.iso", on)                                                         # (the page its files begin on)
        self.press("d1.iso")                                                                 # untick one that is something else
        self.press("The chosen ones")
        with mock.patch.object(self.app, "rescan_now"):
            self.press("PlayStation 2")
        said = json.loads((self.base / "data" / rp.ANSWERS).read_text(encoding="utf-8"))["answers"]
        self.assertEqual(sorted((Path(k).name, v["is"]) for k, v in said.items()), [("d0.iso", "ps2"), ("d2.iso", "ps2")])

    def test_no_folder_row_when_each_folder_has_one(self):
        self.put("roms/a/x.iso", b"\0" * 50000)
        self.put("roms/b/y.iso", b"\0" * 50001)
        rp.games(self.app.cfg)
        labels = [i.label for i in rp.not_sure_page(self.app).items]
        self.assertNotIn("Answer a whole folder ...", labels)

    def test_say_what_they_are(self):
        a = self.put("roms/stuff/disc1.iso", b"\0" * 50000)
        self.put("roms/stuff/disc2.iso", b"\0" * 60000)
        self.put("roms/stuff/w.iso", iso({"SOURCES": None, "BOOTMGR": b"x"}))
        rp.games(self.app.cfg)
        self.app.menu = rp.page(self.app).load()
        self.assertEqual([i.label for i in self.app.menu.items], ["Not sure   2", "Left out", "Add a folder ..."])
        self.press("Not sure")
        self.assertTrue(self.app.menu.paragraph)
        self.assertEqual(len(self.app.menu.items), 4)                                         # (with "Answer a whole folder ...": two in one)
        self.press("The chosen ones")
        with mock.patch.object(self.app, "notify") as said:
            self.press("PlayStation 2")
        self.assertEqual(said.call_args.args[0], "Choose one first")
        self.app.on_action("b")
        self.press("disc1.iso")                                         # ticked
        self.press("The chosen ones")
        with mock.patch.object(self.app, "rescan_now") as rescan:
            self.press("PlayStation 2")
        rescan.assert_called_once()
        self.assertEqual((self.app.menu.title, [i.label for i in self.app.menu.items][0]), ("More folders", "Not sure   1"))
        self.assertIn(rp._norm(a), json.loads((self.base / "data" / rp.ANSWERS).read_text(encoding="utf-8"))["answers"])
        self.assertTrue(a.is_file())


del Base

if __name__ == "__main__":
    unittest.main()
