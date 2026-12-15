"""The Helper's Games tab logic (scrapehelper/romsync.py, 2026-12-02): MADE-UP folders and files only, never anyone's
real ROM library."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from romtools import importer
from scrapehelper import romsync


def put(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def run(p):
    r = importer.Runner(p)
    r.run()
    return r


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"ROMTOOLS_HOME": str(base / "rt")})
        env.start()
        self.addCleanup(env.stop)
        self.pc = base / "PC" / "Emulation" / "roms"            # an ES-DE / EmuDeck-style PC folder
        self.card = base / "Card"
        (self.card / "system").mkdir(parents=True)
        self.sd = self.card / "roms"
        # Game Boy Advance: one on both, two PC-only, one SD-only, a renamed copy, a same-name-different-file, a BIOS
        put(self.pc / "gba" / "Comet Courier.gba", b"A" * 100)
        put(self.pc / "gba" / "Pixel Knights.gba", b"B" * 200)
        put(self.pc / "gba" / "Shared Game.gba", b"S" * 50)
        put(self.pc / "gba" / "Renamed Copy.gba", b"R" * 70)
        put(self.pc / "gba" / "Same Name.gba", b"N" * 30)
        put(self.pc / "gba" / "gba_bios.bin", b"Z" * 16)
        put(self.sd / "gba" / "Shared Game.gba", b"S" * 50)
        put(self.sd / "gba" / "Renamed Copy (USA).gba", b"R" * 70)
        put(self.sd / "gba" / "Same Name.gba", b"M" * 31)
        put(self.sd / "gba" / "Lantern Lane.gba", b"L" * 40)
        # Mega Drive: the PC calls the folder "genesis"
        put(self.pc / "genesis" / "Turbo Teapot.gen", b"T" * 60)   # (ROM Tools reads .md as a text file)
        # PlayStation: a .cue with its track, and an .m3u set in .multidisc/
        put(self.pc / "psx" / "Disc Game.cue", b'FILE "Disc Game.bin" BINARY\n  TRACK 01 MODE2/2352\n')
        put(self.pc / "psx" / "Disc Game.bin", b"D" * 300)
        put(self.pc / "psx" / ".multidisc" / "Two Disc (Disc 1).chd", b"1" * 90)
        put(self.pc / "psx" / ".multidisc" / "Two Disc (Disc 2).chd", b"2" * 90)
        put(self.pc / "psx" / "Two Disc.m3u", b".multidisc/Two Disc (Disc 1).chd\n.multidisc/Two Disc (Disc 2).chd\n")
        # ports are not games here
        put(self.sd / "ports" / "Some Port.sh", b"#!/bin/sh\n")

    def cmp(self):
        return romsync.compare([self.pc], self.card)

    def con(self, c, system):
        return next(x for x in c.consoles if x.system == system)


class CompareTests(Base):
    def test_sorted_into_pc_only_sd_only_both_and_different(self):
        gba = self.con(self.cmp(), "gba")
        self.assertEqual(sorted(g.name for g in gba.only_pc), ["Comet Courier.gba", "Pixel Knights.gba"])
        self.assertEqual([g.name for g in gba.only_sd], ["Lantern Lane.gba"])
        self.assertEqual(sorted((a.name, b.name) for a, b in gba.both),
                         [("Renamed Copy.gba", "Renamed Copy (USA).gba"), ("Shared Game.gba", "Shared Game.gba")])
        self.assertEqual([(a.name, a.size, b.size) for a, b in gba.differ], [("Same Name.gba", 30, 31)])
        self.assertEqual(gba.skipped, [("pc", "gba_bios.bin", "BIOS / firmware / keys: never copied")])

    def test_layout_names_discs_and_ports(self):
        c = self.cmp()
        self.assertEqual([g.name for g in self.con(c, "megadrive").only_pc], ["Turbo Teapot.gen"])
        self.assertTrue(c.pc_folder["megadrive"].endswith("genesis"))
        psx = {g.name: g for g in self.con(c, "psx").only_pc}
        self.assertEqual(sorted(psx), ["Disc Game.cue", "Two Disc.m3u"])           # tracks / discs aren't games of their own
        self.assertEqual(sorted(r for _s, r in psx["Disc Game.cue"].files), ["Disc Game.bin", "Disc Game.cue"])
        self.assertEqual(sorted(r for _s, r in psx["Two Disc.m3u"].files),
                         [".multidisc/Two Disc (Disc 1).chd", ".multidisc/Two Disc (Disc 2).chd", "Two Disc.m3u"])
        self.assertEqual(psx["Disc Game.cue"].size, (self.pc / "psx" / "Disc Game.cue").stat().st_size + 300)
        self.assertFalse(any(x.system == "ports" for x in c.consoles))

    def test_bios_names(self):
        for name in ("gba_bios.bin", "scph1001.bin", "dc_boot.bin", "prod.keys", "bios7.bin", "disksys.rom",
                     "Some BIOS (v1).bin", "firmware.bin", "psx_bios.bin"):
            self.assertTrue(romsync.is_bios(name), name)
        for name in ("Donkey Kong.sfc", "Key Quest.gba", "Monkey Keys.nes", "Biosphere.gba", "Firmware Fighter.md"):
            self.assertFalse(romsync.is_bios(name), name)


class CopyTests(Base):
    def test_copy_to_sd_uses_knulli_folders_and_never_moves(self):
        c = self.cmp()
        games = self.con(c, "megadrive").only_pc + self.con(c, "psx").only_pc
        before = sorted(p for p in self.pc.rglob("*"))
        r = run(romsync.plan(games, "sd", c))
        self.assertEqual(romsync.summary(r)["copied"], 6)       # 1 + a .cue and its track + an .m3u and its 2 discs
        self.assertTrue((self.sd / "megadrive" / "Turbo Teapot.gen").is_file())       # Knulli's id, not "genesis"
        self.assertTrue((self.sd / "psx" / "Disc Game.bin").is_file())
        self.assertTrue((self.sd / "psx" / ".multidisc" / "Two Disc (Disc 2).chd").is_file())
        self.assertEqual(sorted(p for p in self.pc.rglob("*")), before)               # the PC untouched
        self.assertEqual(list(self.sd.rglob("*.part")), [])
        again = self.cmp()
        self.assertEqual(self.con(again, "megadrive").only_pc, [])

    def test_copy_to_pc_into_the_pcs_own_folder_or_a_picked_one(self):
        c = self.cmp()
        lantern = self.con(c, "gba").only_sd
        run(romsync.plan(lantern, "pc", c))
        self.assertTrue((self.pc / "gba" / "Lantern Lane.gba").is_file())
        picked = self.pc.parent / "Picked"
        put(self.sd / "megadrive" / "Only On SD.gen", b"O" * 10)
        c = self.cmp()
        run(romsync.plan(self.con(c, "megadrive").only_sd, "pc", c, pc_dest=picked))
        self.assertTrue((picked / "genesis" / "Only On SD.gen").is_file())           # the PC's own name for the console

    def test_never_overwrites(self):
        c = self.cmp()
        g = self.con(c, "gba").only_pc[0]
        put(self.sd / "gba" / g.name, b"already here")                             # appeared after the look
        r = run(romsync.plan([g], "sd", c))
        self.assertEqual((self.sd / "gba" / g.name).read_bytes(), b"already here")
        self.assertEqual(romsync.summary(r)["copied"], 0)
        self.assertTrue(romsync.summary(r)["skipped"])

    def test_wont_fit_blocks_with_the_reason(self):
        c = self.cmp()
        with mock.patch("shutil.disk_usage", return_value=mock.Mock(free=100)):
            p = romsync.plan(self.con(c, "psx").only_pc, "sd", c)
        self.assertTrue(p.blocked.startswith("Won't fit"))
        r = run(p)
        self.assertEqual(romsync.summary(r)["copied"], 0)
        self.assertFalse((self.sd / "psx").exists())

    def test_stop_leaves_no_half_file(self):
        c = self.cmp()
        p = romsync.plan(self.con(c, "gba").only_pc, "sd", c)
        r = importer.Runner(p)
        r.cancel()
        r.run()
        s = romsync.summary(r)
        self.assertTrue(s["stopped"])
        self.assertEqual(s["copied"], 0)
        self.assertEqual(list(self.sd.rglob("*.part")), [])

    def test_no_network_code(self):
        src = Path(romsync.__file__).read_text(encoding="utf-8")
        for word in ("urllib", "http", "socket", "requests"):
            self.assertNotIn("import " + word, src)


class RootsTests(unittest.TestCase):
    def test_existing_roots_only_and_a_roms_folder_inside(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp, "RetroLib")
            (lib / "roms").mkdir(parents=True)
            with mock.patch("scrapehelper.cards.pc_place", side_effect=OSError), \
                    mock.patch.object(Path, "home", return_value=Path(tmp, "nohome")):
                got = romsync.pc_roots([lib, Path(tmp, "missing")])
            self.assertIn(lib / "roms", got)
            self.assertNotIn(Path(tmp, "missing"), got)


if __name__ == "__main__":
    unittest.main()
