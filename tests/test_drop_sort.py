"""drop_sort / rom_sniff: the drop folder sorts by header and extension, asks when unsure, never deletes."""
import hashlib
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
for cand in (HERE.parent / "cartshelf" / "app", HERE.parent):
    if (cand / "cartshelf" / "drop_sort.py").is_file():
        sys.path.insert(0, str(cand))
        break

from cartshelf import drop_sort, rom_sniff  # noqa: E402

GBA_LOGO = bytes.fromhex("24FFAE51699AA2213D84820A84E409AD")
OLD = time.time() - 600


def gba() -> bytes:
    b = bytearray(0x400)
    b[4:4 + len(GBA_LOGO)] = GBA_LOGO
    b[0xB2] = 0x96
    return bytes(b)


def nes() -> bytes:
    return b"NES\x1a" + bytes(0x400)


def iso(sysid: str) -> bytes:
    b = bytearray(0x8000 + 2048 * 2)
    b[0x8000:0x8006] = b"\x01CD001"
    b[0x8008:0x8008 + len(sysid)] = sysid.encode()
    return bytes(b)


def raw_bin(first_sector: bytes) -> bytes:
    """A raw 2352-byte-sector (mode 1) image: sector 0's user data = first_sector."""
    sync = b"\x00" + b"\xff" * 10 + b"\x00"
    out = bytearray()
    for lba in range(20):
        sec = bytearray(2352)
        sec[:12] = sync
        sec[15] = 1
        if lba == 0:
            sec[16:16 + len(first_sector)] = first_sector
        out += sec
    return bytes(out)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.drop = root / "roms", root / drop_sort.FOLDER
        self.roms.mkdir()
        drop_sort.ensure(self.drop)
        self.state = {}

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, data, old=True):
        p = self.drop / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        if old:
            os.utime(p, (OLD, OLD))
        return p

    def look(self, **kw):
        return drop_sort.look(self.drop, self.roms, self.state, time.time(), held=set(), **kw)


class Sorting(Base):
    def test_headers_and_extensions(self):
        self.put("Pokemon Emerald (USA).gba", gba())
        self.put("weird name.bin", nes())                 # an iNES header wins over the .bin name
        self.put("Tetris.gb", b"\x00" * 0x200)            # extension alone
        res = self.look()
        self.assertTrue((self.roms / "gba" / "Pokemon Emerald (USA).gba").is_file())
        self.assertTrue((self.roms / "nes" / "weird name.bin").is_file())
        self.assertTrue((self.roms / "gb" / "Tetris.gb").is_file())
        self.assertEqual(sorted(t for t, _ in res.added), ["Pokemon Emerald", "Tetris", "weird name"])
        note = (self.drop / drop_sort.LOG).read_text("utf-8")
        self.assertNotIn("Pokemon", note)                 # look() returns the lines; write_log writes them
        drop_sort.write_log(self.drop, res.lines)
        self.assertIn("Pokemon Emerald (USA).gba  -> Game Boy Advance shelf (roms/gba)", (self.drop / drop_sort.LOG).read_text("utf-8"))

    def test_still_copying_waits(self):
        self.put("New.gba", gba(), old=False)
        res = self.look()
        self.assertTrue(res.later)
        self.assertTrue((self.drop / "New.gba").is_file())
        p = self.drop / "Held.gba"
        p.write_bytes(gba())
        os.utime(p, (OLD, OLD))
        res = drop_sort.look(self.drop, self.roms, self.state, time.time(), held={str(p)})
        self.assertTrue(p.is_file())

    def test_unsure_asks_then_moves_on_answer(self):
        self.put("Sonic 3.bin", bytes(0x10000))
        res = self.look()
        self.assertEqual(res.asks, ["Sonic 3.bin"])
        self.assertEqual(self.state["pending"][0]["maybe"][0], "megadrive")
        self.assertTrue((self.drop / "Sonic 3.bin").is_file())
        self.assertEqual(self.look().asks, [])            # asked once
        res = self.look(answers={"Sonic 3.bin": "megadrive"})
        self.assertTrue((self.roms / "megadrive" / "Sonic 3.bin").is_file())
        self.assertEqual(self.state["pending"], [])

    def test_not_a_game_answer_leaves_it(self):
        self.put("thing.bin", bytes(0x10000))
        self.look()
        res = self.look(answers={"thing.bin": ""})
        self.assertTrue((self.drop / "thing.bin").is_file())
        self.assertIn("isn't a game", res.lines[0])
        self.assertEqual(self.look().lines, [])           # said once

    def test_not_games_and_other_consoles_stay(self):
        self.put("manual.pdf", b"%PDF")
        self.put("Zelda.3ds", b"\x00" * 64)
        self.put("Thumbs.db", b"x")
        res = self.look()
        self.assertTrue((self.drop / "manual.pdf").is_file() and (self.drop / "Zelda.3ds").is_file())
        text = "\n".join(res.lines)
        self.assertIn("manual.pdf  not a game", text)
        self.assertIn("Nintendo 3DS", text)
        self.assertNotIn("Thumbs", text)
        self.assertEqual(self.look().lines, [])

    def test_same_file_stays_different_gets_new_name(self):
        (self.roms / "gba").mkdir()
        (self.roms / "gba" / "A.gba").write_bytes(gba())
        (self.roms / "gba" / "B.gba").write_bytes(gba() + b"other")
        self.put("A.gba", gba())
        self.put("B.gba", gba())
        res = self.look()
        self.assertTrue((self.drop / "A.gba").is_file())
        self.assertTrue((self.roms / "gba" / "B (2).gba").is_file())
        self.assertEqual((self.roms / "gba" / "B.gba").read_bytes(), gba() + b"other")   # never overwritten
        self.assertIn("already on the", "\n".join(res.lines))

    def test_cue_moves_with_its_tracks(self):
        self.put("FF7 (Disc 1).bin", raw_bin(b"") [:0] + iso("PLAYSTATION"))
        self.put("FF7 (Disc 1).cue", b'FILE "FF7 (Disc 1).bin" BINARY\n  TRACK 01 MODE2/2352\n')
        res = self.look()
        self.assertTrue((self.roms / "psx" / "FF7 (Disc 1).cue").is_file())
        self.assertTrue((self.roms / "psx" / "FF7 (Disc 1).bin").is_file())
        self.assertEqual(len(res.added), 1)

    def test_disc_marks(self):
        self.assertEqual(rom_sniff.guess(self.put("a.iso", iso("PSP GAME"))).system, "psp")
        self.assertEqual(rom_sniff.guess(self.put("b.bin", raw_bin(b"SEGADISCSYSTEM  "))).system, "segacd")
        self.assertEqual(rom_sniff.guess(self.put("c.iso", iso("PLAYSTATION"))).system, "psx")

    def test_folder_with_one_disc_game_moves_whole(self):
        self.put("Crash/Crash.cue", b'FILE "Crash.bin" BINARY\n')
        self.put("Crash/Crash.bin", iso("PLAYSTATION"))
        self.put("Crash/readme.txt", b"hi")
        self.look()
        self.assertTrue((self.roms / "psx" / "Crash" / "Crash.cue").is_file())
        self.assertTrue((self.roms / "psx" / "Crash" / "readme.txt").is_file())

    def test_folder_of_games_and_system_named_folder(self):
        self.put("my games/a.gba", gba())
        self.put("my games/b.nes", nes())
        self.put("Genesis/sonic.bin", bytes(0x10000))      # the folder name settles .bin
        self.look()
        self.assertTrue((self.roms / "gba" / "a.gba").is_file())
        self.assertTrue((self.roms / "nes" / "b.nes").is_file())
        self.assertTrue((self.roms / "megadrive" / "sonic.bin").is_file())
        self.assertFalse((self.drop / "my games").exists())   # emptied by the moves, so tidied

    def test_zip(self):
        p = self.drop / "Metroid.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("Metroid Fusion.gba", gba())
        os.utime(p, (OLD, OLD))
        self.look()
        self.assertTrue((self.roms / "gba" / "Metroid.zip").is_file())

    def test_arcade_zip(self):
        p = self.drop / "sf2.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("sf2_30a.bin", bytes(64))
            z.writestr("sf2e.30g", bytes(64))
        os.utime(p, (OLD, OLD))
        self.look()
        self.assertTrue((self.roms / "fbneo" / "sf2.zip").is_file())     # a known arcade set: FinalBurn Neo, no question

    def test_bios_by_md5_only(self):
        data = b"pretend bios " * 100
        md5 = hashlib.md5(data).hexdigest()
        self.put("scph5501.bin", data)
        self.put("other.bin", b"another" * 100)
        res = self.look(bios={md5: "bios/scph5501.bin"})
        self.assertTrue((self.roms.parent / "bios" / "scph5501.bin").is_file())
        self.assertTrue((self.drop / "other.bin").is_file())      # unknown hash: asked, not filed as BIOS

    def test_bios_table_parses_batocera_list(self):
        lst = Path(self.tmp.name) / "batocera-systems"
        lst.write_text('"psx": { "name": "PSX", "biosFiles": [ { "md5": "490f666e1afb15b7362b406ed1cea246", "file": "bios/scph5501.bin" },\n'
                       '{ "file": "bios/gba_bios.bin", "md5": "a860e8c0b6d573d191e4ec7db1b1e4f6" } ] }')
        t = drop_sort.bios_table([str(lst)])
        self.assertEqual(t["490f666e1afb15b7362b406ed1cea246"], "bios/scph5501.bin")
        self.assertEqual(t["a860e8c0b6d573d191e4ec7db1b1e4f6"], "bios/gba_bios.bin")


if __name__ == "__main__":
    unittest.main()


class Share(unittest.TestCase):
    def test_build_copies_share_login_settings(self):
        from cartshelf import samba_drop
        knulli = ("[global]\n  workgroup = WORKGROUP\n  security = user\n\n[share]\n  comment = KNULLI user data\n"
                  "  path = /userdata\n  writeable = yes\n  guest ok = no\n  create mask = 0644\n  ; a comment\n\n[other]\n  path = /x\n")
        text = samba_drop.build(knulli, "/etc/samba/smb.conf", "/userdata/Drop games here")
        self.assertIn("include = /etc/samba/smb.conf", text)
        self.assertIn("[Drop games here]", text)
        self.assertIn("path = /userdata/Drop games here", text)
        self.assertIn("guest ok = no", text)
        self.assertIn("create mask = 0644", text)
        self.assertNotIn("/userdata\n", text.split("[Drop games here]")[1].replace("Drop games here\n", ""))
        self.assertNotIn("/x", text)

    def test_apply_does_nothing_when_sharing_is_off(self):
        from cartshelf import samba_drop
        with tempfile.TemporaryDirectory() as d:
            orig = samba_drop.smbd_pids
            samba_drop.smbd_pids = lambda: []
            try:
                self.assertFalse(samba_drop.apply(d, Path(d) / "drop"))
                self.assertFalse((Path(d) / samba_drop.OURS).exists())
            finally:
                samba_drop.smbd_pids = orig


class Facts(unittest.TestCase):
    """Facts read on the handheld (2026-12-15): Knulli starts smbd with --configfile=..., the BIOS list is /usr/bin/knulli-systems (Python)."""
    def test_config_of(self):
        from cartshelf import samba_drop
        self.assertEqual(samba_drop.config_of(["/usr/sbin/smbd", "-D", "--configfile=/etc/samba/smb-secure.conf"]), "/etc/samba/smb-secure.conf")
        self.assertEqual(samba_drop.config_of(["/usr/sbin/smbd", "-D", "-s", "/x/smb.conf"]), "/x/smb.conf")
        self.assertEqual(samba_drop.config_of(["/usr/sbin/smbd", "-D"]), "")

    def test_bios_list_single_quotes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "knulli-systems"
            p.write_text("systems = {'gba': {'biosFiles': [{'md5': 'a860e8c0b6d573d191e4ec7db1b1e4f6', 'file': 'bios/gba_bios.bin'}]}}")
            self.assertEqual(drop_sort.bios_table([str(p)]), {"a860e8c0b6d573d191e4ec7db1b1e4f6": "bios/gba_bios.bin"})


class Testparm(unittest.TestCase):
    def test_loaded_ok_counts_even_with_exit_1(self):
        from unittest import mock
        from cartshelf import samba_drop
        done = mock.Mock(returncode=1, stdout=b"Load smb config files from x\nLoaded services file OK.\n",
                         stderr=b"ERROR: the 'unix password sync' parameter is set and the 'passwd program' (/usr/bin/passwd) cannot be executed\n")
        with mock.patch.object(samba_drop.shutil, "which", return_value="/usr/bin/testparm"), \
                mock.patch.object(samba_drop.subprocess, "run", return_value=done):
            self.assertTrue(samba_drop.conf_ok("/x/smb.conf"))
        bad = mock.Mock(returncode=1, stdout=b"", stderr=b"Error loading services.\n")
        with mock.patch.object(samba_drop.shutil, "which", return_value="/usr/bin/testparm"), \
                mock.patch.object(samba_drop.subprocess, "run", return_value=bad):
            self.assertFalse(samba_drop.conf_ok("/x/smb.conf"))
