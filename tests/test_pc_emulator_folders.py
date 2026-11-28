"""Stage 2: the game folders Cemu, Ryujinx, RPCS3 and RetroArch were told about (pc/rom_places.py), offered on "More folders" as Dolphin's are. Each
read from made-up settings files in a temporary folder only; nothing of this PC is read."""
import json
import os
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import pc  # noqa: E402
from cartshelf.pc import rom_places as rp  # noqa: E402
from tests import test_pc_rom_places  # noqa: E402

Base = test_pc_rom_places.Dolphin.__mro__[1]


class Folders(Base):
    def text(self, where, text):
        return self.put(where, text.encode("utf-8"))

    def test_cemu(self):
        a, b = self.base / "wiiu games", self.base / "more"
        xml = f"<?xml version='1.0'?><content><GamePaths><Entry>{a}</Entry><Entry>relative</Entry><Entry> </Entry><Entry>{b}</Entry></GamePaths>" \
              f"<MlcPath>{self.base / 'mlc'}</MlcPath><RecentFiles><Entry>{self.base / 'recent.wud'}</Entry></RecentFiles></content>"
        self.text("ad/Cemu/settings.xml", xml)
        self.assertEqual(rp.cemu_folders(None), [a, b])
        exe = self.put("cemu/Cemu.exe")
        self.text("cemu/portable/settings.xml", f"<content><GamePaths><Entry>{b}</Entry></GamePaths></content>")
        self.assertEqual(rp.cemu_folders(exe), [b])                                          # (Cemu 2's portable folder first)
        old = self.put("cemu1/Cemu.exe")
        self.text("cemu1/settings.xml", f"<content><GamePaths><Entry>{a}</Entry></GamePaths></content>")
        self.assertEqual(rp.cemu_folders(old), [a])
        for odd in ("<content><GamePaths>", "not xml", '<!DOCTYPE x [<!ENTITY e "' + str(self.base) + '">]><content><GamePaths><Entry>&e;</Entry></GamePaths></content>'):
            self.text("ad/Cemu/settings.xml", odd)
            self.assertEqual(rp.cemu_folders(None), [], odd)

    def test_ryujinx(self):
        a = self.base / "switch games"
        self.text("ad/Ryujinx/Config.json", json.dumps({"version": 50, "game_dirs": [str(a), "rel", 7, None, str(a)], "language_code": "en_US"}))
        self.assertEqual(rp.ryujinx_folders(None), [a])
        exe = self.put("ryu/Ryujinx.exe")
        self.text("ryu/portable/Config.json", json.dumps({"game_dirs": [str(self.base / "p")]}))
        self.assertEqual(rp.ryujinx_folders(exe), [self.base / "p"])
        for odd in ("{", "[]", '{"game_dirs": "x"}', '{"other": 1}', json.dumps({"game_dirs": {str(a): 1}})):
            self.text("ad/Ryujinx/Config.json", odd)
            self.assertEqual(rp.ryujinx_folders(None), [], odd)

    def test_rpcs3(self):
        exe = self.put("rpcs3/rpcs3.exe")
        games = self.base / "PS3 Games"
        self.text("rpcs3/config/games.yml", f"BLUS30001: {games.as_posix()}/Game A/\nBLES00002: \"{games / 'Game B'}\\\\\"\n"
                  f"NPUB30003: {(self.base / 'rpcs3' / 'dev_hdd0' / 'game' / 'NPUB30003').as_posix()}/\nBADLINE\n  indented: {self.base}/x/\n"
                  f"BLUS30004: relative/game/\nBLUS30005: {(self.base / 'other' / 'Game C').as_posix()}/\n")
        self.assertEqual(rp.rpcs3_folders(exe), [games, self.base / "other"])
        self.assertEqual(rp.rpcs3_folders(None), [])
        self.assertEqual(rp.rpcs3_folders(self.put("bare/rpcs3.exe")), [])

    def test_retroarch(self):
        exe = self.put("ra/retroarch.exe")
        snes, nes, zips = self.base / "snes roms", self.base / "nes", self.base / "packs"
        items = [{"path": str(snes / "a.sfc"), "label": "A"}, {"path": str(snes / "b.sfc")}, {"path": str(zips / "x.zip") + "#sub/inner.nes"},
                 {"path": "relative/c.sfc"}, {"path": 7}, "odd", {"label": "no path"}]
        self.text("ra/playlists/Nintendo - SNES.lpl", json.dumps({"version": "1.5", "items": items}))
        self.text("ra/playlists/Nintendo - NES.lpl", json.dumps({"items": [{"path": str(nes / "d.nes")}]}))
        self.text("ra/playlists/old.lpl", "D:\\x.sfc\nX\nDETECT\nDETECT\n0|crc\nold.lpl\n")
        self.text("ra/playlists/notes.txt", json.dumps({"items": [{"path": str(self.base / "no" / "e.sfc")}]}))
        self.assertEqual(rp.retroarch_folders(exe), [nes, snes, zips])
        self.assertEqual(rp.retroarch_folders(exe, most=2), [nes, snes])
        self.assertEqual(rp.retroarch_folders(None), [])

    def test_big_or_cloud_files_aren_t_read(self):
        self.text("ad/Ryujinx/Config.json", json.dumps({"game_dirs": [str(self.base / "g")]}))
        with mock.patch.object(rp, "MOST_CONFIG", 10):
            self.assertEqual(rp.ryujinx_folders(None), [])
        real = rp._attributes
        with mock.patch.object(rp, "_attributes", lambda p: 0x400000 if Path(p).name == "Config.json" else real(p)), \
                mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("opened")):
            self.assertEqual(rp.ryujinx_folders(None), [])

    def test_nothing_where_it_may_not_look(self):
        self.text("ad/Ryujinx/Config.json", json.dumps({"game_dirs": [str(self.base)]}))
        with mock.patch("cartshelf.pc.emulator_places.allowed", return_value=False), mock.patch.object(rp, "ryujinx_folders", side_effect=AssertionError("read")):
            self.assertEqual((rp.known(self.cfg), rp.offered(self.cfg)), ([], []))

    def test_offered(self):
        p = mock.patch("cartshelf.pc.emulator_places.allowed", return_value=True)       # (made-up settings files only: APPDATA is a temp folder)
        p.start()
        self.addCleanup(p.stop)
        wiiu, switch = self.base / "wiiu", self.base / "switch"
        wiiu.mkdir()
        switch.mkdir()
        self.text("ad/Cemu/settings.xml", f"<content><GamePaths><Entry>{wiiu}</Entry></GamePaths></content>")
        self.text("ad/Ryujinx/Config.json", json.dumps({"game_dirs": [str(switch), str(self.base / "gone")]}))
        table = mock.Mock()
        table.exe.return_value = None
        with mock.patch.object(pc, "emulator_table", lambda cfg, **k: (None, table)):
            self.assertEqual(rp.offered(self.cfg), [("Cemu", wiiu), ("Ryujinx", switch)])
            rp.set_folders(self.cfg, [switch])
            self.assertEqual(rp.offered(self.cfg), [("Cemu", wiiu)])


del Base


if __name__ == "__main__":
    unittest.main()
