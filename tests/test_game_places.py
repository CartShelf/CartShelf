"""game_places.py: games found on other firmwares (2026-12-21), and the Knulli SP's scan left exactly as it was."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cartshelf import game_places as gp
from cartshelf import library
from cartshelf.systems import BY_ID


def touch(root, *rels):
    for rel in rels:
        p = Path(root, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")


def mounts(root, *lines):
    touch(root, "proc/mounts")
    Path(root, "proc/mounts").write_text("".join(f"{dev} {point} {fs} rw 0 0\n" for dev, point, fs in lines))


class Base(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.r = self._d.name
        self.addCleanup(self._d.cleanup)
        self.addCleanup(setattr, library, "FINDER", None)

    def P(self, rel):
        return Path(self.r, rel)

    def find(self, roms_rel):
        return gp.find(self.P(roms_rel), root=self.r, home="")

    def scan(self, roms_rel):
        library.FINDER = lambda: self.find(roms_rel)
        return library.scan(self.P(roms_rel), self.P("data/labels"))

    def keys(self, lib, sid):
        tmp = self.r.lstrip("/") + "/"           # keys hold the folder's full path; the fake tree's top is left out here
        return sorted(g.key.replace(tmp, "") for g in lib.get(sid, []))


class TestFirmwares(Base):
    def test_muos_both_cards_not_the_union(self):
        touch(self.r, "opt/muos/x", "mnt/mmc/ROMS/Nintendo Game Boy Advance/a.gba", "mnt/sdcard/ROMS/GBA/b.gba",
              "mnt/union/ROMS/GBA/b.gba", "mnt/mmc/ROMS/Ports/Balatro.sh")
        lib = self.scan("mnt/mmc/ROMS")
        self.assertEqual(self.keys(lib, "gba"), ["gba:Nintendo Game Boy Advance/a.gba", "gba:mnt/sdcard/ROMS/GBA/b.gba"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:Balatro.sh"])
        self.assertNotIn(str(self.P("mnt/union/ROMS")), [str(r) for r in self.find("mnt/mmc/ROMS").roots])

    def test_trimui_roms_away_from_portmasters_directory(self):
        # PortMaster's $directory on TrimUI is /mnt/SDCARD/Data; the games are in /mnt/SDCARD/Roms/<CODE>
        touch(self.r, "usr/trimui/x", "mnt/SDCARD/Roms/FC/mario.nes", "mnt/SDCARD/Roms/SFC/zelda.sfc",
              "mnt/SDCARD/Roms/MD/sonic.md", "mnt/SDCARD/Roms/PS/ff7.chd", "mnt/SDCARD/Data/ports/Celeste.sh",
              "mnt/SDCARD/Roms/PORTS/Cave Story.sh")
        lib = self.scan("mnt/SDCARD/Data")
        self.assertEqual(self.keys(lib, "nes"), ["nes:mnt/SDCARD/Roms/FC/mario.nes"])
        self.assertEqual(self.keys(lib, "snes"), ["snes:mnt/SDCARD/Roms/SFC/zelda.sfc"])
        self.assertEqual(self.keys(lib, "megadrive"), ["megadrive:mnt/SDCARD/Roms/MD/sonic.md"])
        self.assertEqual(self.keys(lib, "psx"), ["psx:mnt/SDCARD/Roms/PS/ff7.chd"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:Celeste.sh", "ports:mnt/SDCARD/Roms/PORTS/Cave Story.sh"])

    def test_long_names_with_a_code_in_brackets(self):
        touch(self.r, "usr/trimui/x", "mnt/SDCARD/Roms/Nintendo - Game Boy Color (GBC)/t.gbc",
              "mnt/SDCARD/Roms/Sony - PlayStation Portable (PSP)/g.iso")
        lib = self.scan("mnt/SDCARD/Data")
        self.assertEqual(len(lib["gbc"]), 1)
        self.assertEqual(len(lib["psp"]), 1)

    def test_rocknix_merged_cards_counted_once(self):
        touch(self.r, "storage/roms/gba/a.gba", "storage/games-external/roms/gba/a.gba", "storage/roms/ports/Doom.sh")
        mounts(self.r, ("/dev/mmcblk1p1", "/storage/games-external", "exfat"),
               ("/dev/mmcblk0p2", "/storage", "ext4"), ("mergerfs", "/storage/roms", "fuse.mergerfs"))
        lib = self.scan("storage/roms")
        self.assertEqual(self.keys(lib, "gba"), ["gba:a.gba"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:Doom.sh"])

    def test_arkos_second_card(self):
        touch(self.r, "opt/system/x", "roms/gb/a.gb", "roms2/gb/b.gb", "roms2/ports/Quake.sh")
        lib = self.scan("roms")
        self.assertEqual(self.keys(lib, "gb"), ["gb:a.gb", "gb:roms2/gb/b.gb"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:roms2/ports/Quake.sh"])

    def test_spruce_and_onion_ports(self):
        touch(self.r, "mnt/SDCARD/spruce/x", "mnt/SDCARD/Roms/GB/a.gb", "mnt/SDCARD/Roms/PORTS64/Half-Life.sh")
        lib = self.scan("mnt/SDCARD/Roms/PORTS64/..")
        self.assertEqual(len(lib["gb"]), 1)
        self.assertEqual(len(lib["ports"]), 1)

    def test_retrodeck_config(self):
        touch(self.r, "home/deck/" + gp.RETRODECK_CONF, "games/rd/roms/snes/s.sfc")
        Path(self.r, "home/deck", gp.RETRODECK_CONF).write_text('{"paths": {"roms_path": "/games/rd/roms"}}')
        places = gp.find(self.P("nowhere"), root=self.r, home="/home/deck")
        self.assertIn(self.P("games/rd/roms"), places.roots)


class TestCards(Base):
    def test_fallback_finds_roms_and_ports_on_any_card(self):
        touch(self.r, "media/usb0/Games/n64/m.z64", "media/usb0/Games/gba/g.gba", "media/sd2/ports/Spelunky.sh",
              "media/sd2/stuff/notes.txt", "mnt/extra/Handheld/Roms/NES/n.nes")
        mounts(self.r, ("/dev/sda1", "/media/usb0", "vfat"), ("/dev/mmcblk1p1", "/media/sd2", "exfat"),
               ("/dev/mmcblk1p2", "/mnt/extra", "ext4"), ("proc", "/proc", "proc"), ("/dev/root", "/", "ext4"),
               ("tmpfs", "/tmp", "tmpfs"), ("/dev/mmcblk0p1", "/boot", "vfat"))
        lib = self.scan("nowhere")
        self.assertEqual(self.keys(lib, "n64"), ["n64:media/usb0/Games/n64/m.z64"])
        self.assertEqual(self.keys(lib, "gba"), ["gba:media/usb0/Games/gba/g.gba"])
        self.assertEqual(self.keys(lib, "nes"), ["nes:mnt/extra/Handheld/Roms/NES/n.nes"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:media/sd2/ports/Spelunky.sh"])

    def test_a_card_that_is_all_system_folders(self):
        touch(self.r, "mnt/games2/gb/a.gb", "mnt/games2/gbc/b.gbc")
        mounts(self.r, ("/dev/mmcblk1p1", "/mnt/games2", "exfat"))
        lib = self.scan("nowhere")
        self.assertEqual(self.keys(lib, "gb"), ["gb:mnt/games2/gb/a.gb"])

    def test_system_mounts_and_odd_file_systems_are_not_looked_at(self):
        touch(self.r, "boot/roms/gba/a.gba", "run/x/roms/gba/b.gba")
        mounts(self.r, ("/dev/mmcblk0p1", "/boot", "vfat"), ("tmpfs", "/run/x", "tmpfs"))
        self.assertEqual(self.scan("nowhere"), {})

    def test_a_folder_named_roms_without_systems_is_not_a_roms_folder(self):
        touch(self.r, "media/c/roms/readme/x.gba")
        mounts(self.r, ("/dev/sda1", "/media/c", "vfat"))
        self.assertEqual(self.find("nowhere").roots, [self.P("nowhere")])


class TestNames(unittest.TestCase):
    def test_names(self):
        for name, sid in (("GBA", "gba"), ("FC", "nes"), ("SFC", "snes"), ("MD", "megadrive"), ("PS", "psx"),
                          ("Nintendo Game Boy Advance", "gba"), ("Sega Mega Drive", "megadrive"), ("PICO", "pico8"),
                          ("pico-8", "pico8"), ("PORTS", "ports"), ("Something (N64)", "n64"), ("ARCADE", "mame"),
                          ("bios", ""), ("saves", ""), ("PortMaster", "")):
            self.assertEqual(gp.system_of(name), sid, name)


class TestKnulliUnchanged(Base):
    def test_off_on_the_sp_pc_android_and_dev(self):
        with mock.patch.dict(os.environ, {gp.ENV: ""}):
            for prof in ("rg34xx-sp", "pc", "android", "desktop-dev"):
                self.assertFalse(gp.wanted(SimpleNamespace(profile=prof)), prof)
            with mock.patch.object(gp.sys, "platform", "linux"):
                self.assertTrue(gp.wanted(SimpleNamespace(profile="portmaster")))
        with mock.patch.dict(os.environ, {gp.ENV: "0"}):
            self.assertFalse(gp.wanted(SimpleNamespace(profile="portmaster")))

    def test_install_off_leaves_no_finder(self):
        library.FINDER = lambda: None
        with mock.patch.dict(os.environ, {gp.ENV: ""}):
            gp.install(SimpleNamespace(profile="rg34xx-sp", roms_dir=Path("/userdata/roms")))
        self.assertIsNone(library.FINDER)

    def test_without_finder_only_the_own_folders(self):
        # a Knulli card: GBA in upper case and a second card's folder are NOT picked up (the SP's scan as before)
        touch(self.r, "userdata/roms/gba/a.gba", "userdata/roms/GB/b.gb", "userdata/roms/genesis/s.md",
              "userdata/roms/ports/X.sh", "mnt/sdcard/ROMS/gba/c.gba")
        mounts(self.r, ("/dev/mmcblk1p1", "/mnt/sdcard", "exfat"))
        library.FINDER = None
        lib = library.scan(self.P("userdata/roms"), self.P("data/labels"))
        self.assertEqual(self.keys(lib, "gba"), ["gba:a.gba"])
        self.assertEqual(self.keys(lib, "megadrive"), ["megadrive:genesis/s.md"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:X.sh"])
        self.assertNotIn("gb", lib)

    def test_finder_keeps_the_main_folders_keys(self):
        touch(self.r, "userdata/system/knulli.conf", "userdata/roms/gba/a.gba", "userdata/roms/genesis/s.md",
              "userdata/roms/ports/X.sh")
        lib = self.scan("userdata/roms")
        self.assertEqual(self.keys(lib, "gba"), ["gba:a.gba"])
        self.assertEqual(self.keys(lib, "megadrive"), ["megadrive:genesis/s.md"])
        self.assertEqual(self.keys(lib, "ports"), ["ports:X.sh"])

    def test_a_broken_finder_falls_back(self):
        touch(self.r, "userdata/roms/gba/a.gba")

        def boom():
            raise RuntimeError("x")
        library.FINDER = boom
        lib = library.scan(self.P("userdata/roms"), self.P("data/labels"))
        self.assertEqual(self.keys(lib, "gba"), ["gba:a.gba"])

    def test_own_folders_match_the_old_loop(self):
        for s in BY_ID.values():
            got = library._own_folders(s, Path("/userdata/roms"))
            want = [(Path("/userdata/roms") / n, f"{s.id}:" if n == s.id else f"{s.id}:{n}/") for n in (s.id, *s.folders)]
            self.assertEqual(got, want)


if __name__ == "__main__":
    unittest.main()
