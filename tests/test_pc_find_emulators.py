"""Emulators found on a made-up PC: pc/emulator_list.py, emulator_places.py, emulators_page.py (owner, 2026-11-25). Nothing of this PC is read (made-up
registry, shortcuts and folders), nothing is started, the file dialog never opens."""
import json
import os
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from cartshelf import config, menus, pc, rom_setup  # noqa: E402
from cartshelf.pc import custom_menus, emulator_list as el, emulator_places as places, emulators as em, emulators_page as page  # noqa: E402
from cartshelf.systems import for_build  # noqa: E402


def lnk(target, unicode=True, flags=0x03, info=1) -> bytes:
    """A made-up shortcut."""
    ids = b"\x04\x00ab\x00\x00"
    head = struct.pack("<I", 0x4C) + b"\0" * 16 + struct.pack("<I", flags) + b"\0" * 52
    size = 0x24 if unicode else 0x1C
    ansi, wide = target.encode("latin-1", "replace") + b"\0", target.encode("utf-16-le") + b"\0\0"
    body = struct.pack("<IIIIIII", size + len(ansi) + len(wide), size, info, 0, size, 0, 0) + (struct.pack("<II", size + len(ansi), 0) if unicode else b"")
    return head + struct.pack("<H", len(ids)) + ids + body + ansi + (wide if unicode else b"")


class Here:
    """A made-up PC."""

    def __init__(self, base):
        self.base, self.paths, self.programs, self.links, self.steams, self.use = base, [], [], [], [], []

    def app_paths(self):
        return self.paths

    def installed(self):
        return self.programs

    def shortcut_folders(self):
        return self.links

    def steam(self):
        return self.steams

    def usual(self):
        return self.use


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.here = Here(self.base)
        places._DRIVES.clear()
        self.addCleanup(places._DRIVES.clear)
        for p in (mock.patch("subprocess.Popen", side_effect=AssertionError("started")), mock.patch("os.startfile", create=True, side_effect=AssertionError("started")),
                  mock.patch.object(places, "Windows", side_effect=AssertionError("this PC")),
                  mock.patch.dict(os.environ, {"APPDATA": str(self.base / "ad"), "ProgramFiles": str(self.base / "pf")}),
                  mock.patch.object(custom_menus, "pick_file", side_effect=AssertionError("a dialog")), mock.patch("shutil.which", lambda n: None),
                  mock.patch.object(em, "_registry", lambda *a: None)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop(places.ENV, None)
        places.forget()
        self.addCleanup(places.forget)

    def put(self, rel, when=None) -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
        if when:
            os.utime(p, (when, when))
        return p

    def look(self, **k):
        return places.Index(self.here, **k).found


class List(unittest.TestCase):
    def test_it_is_whole(self):
        ids = [e.id for e in el.EMULATORS]
        self.assertEqual(len(ids), len(set(ids)))
        known = {s.id for s in for_build("pc") if s.extensions}
        for e in el.EMULATORS:
            self.assertTrue(e.exes and all(x == x.lower() and x.endswith(".exe") for x in e.exes), e.id)
            self.assertEqual(set(e.plays) - known, set(), e.id)
            for sid in e.plays:
                words = em.words(el.command(e, sid))
                self.assertIn("%ROM%", words, (e.id, sid))
                self.assertEqual(words.count(f"%EMULATOR_{e.id}%"), 1)
                self.assertEqual(em.emulators_in(el.command(e, sid)), [e.id])

    def test_every_system_has_one_without_retroarch(self):
        table = em.Table.builtin()
        for s in for_build("pc"):
            if s.extensions and s.id != "pico8":
                self.assertTrue([c for _, c in table.systems[s.id] if "RETROARCH" not in c], s.id)

    def test_what_was_tried_first_is_tried_first(self):
        table = em.Table.builtin()
        for sid, cmds in em.DEFAULT_SYSTEMS.items():
            self.assertEqual(table.systems[sid][:len(cmds)], cmds, sid)
        self.assertEqual(table.systems["gc"], em.DEFAULT_SYSTEMS["gc"])              # its own is there already: not twice
        for sid, cmds in table.systems.items():
            self.assertEqual(len({n for n, _ in cmds}), len(cmds), sid)

    def test_by_program(self):
        for name, want in (("Dolphin.exe", "DOLPHIN"), ("pcsx2-qtx64-avx2.exe", "PCSX2"), ("duckstation-qt-x64-ReleaseLTCG.exe", "DUCKSTATION"), ("snes9x-x64.exe", "SNES9X"),
                           ("PPSSPPWindows64.exe", "PPSSPP"), ("EmuHawk.exe", "BIZHAWK"), ("DeSmuME_0.9.13_x64.exe", "DESMUME"), ("mGBA.exe", "MGBA")):
            self.assertEqual([e.id for e in el.by_program(name)], [want], name)
        for name in ("snes9x-setup.exe", "desmume-0.9.13-installer.exe", "PPSSPPWindows-setup.exe", "gopher64-installer.exe", "snes9x-1.62-uninstall.exe", "duckstation-qt-Installer.exe"):
            self.assertEqual(el.by_program(name), [], name)
        for name in ("notepad.exe", "dolphin.exe.txt", "", "xdolphin.exe", "RetroShelf.exe", "mgba.dll", "uninstall.exe", "setup.exe"):  # RENAME-STEP2
            self.assertEqual(el.by_program(name), [], name)


class Expanded(Base):
    def test_what_is_missing_is_named_short(self):
        table = em.Table.builtin()
        none = em.Finder(table, which=lambda n: None, places=lambda i: [])
        for sid, want in (("nes", "Install Mesen or RetroArch to play this"), ("gc", "Install Dolphin or RetroArch to play this"), ("switch", "Install Eden or Ryujinx to play this"),
                          ("wiiu", "Install Cemu to play this")):
            with self.assertRaises(em.Missing) as e:
                em.resolve(table, sid, Path("D:/x"), none)
            self.assertEqual(str(e.exception), want)
        ra = em.Finder(table, which=lambda n: None, places=lambda i: [Path("D:/no/retroarch.exe")] if i == "RETROARCH" else [])
        with self.assertRaises(em.Missing) as e:
            em.resolve(table, "snes", Path("D:/x"), ra)
        self.assertEqual(str(e.exception), "Install the RetroArch core snes9x_libretro.dll to play this")

    def test_each_command_is_what_the_emulator_wants(self):
        rom = self.base / "my roms" / 'Amber "x" Coast.rom'
        table = em.Table.builtin()
        finder = em.Finder(table, which=lambda n: None, places=lambda i: [Path(f"D:/Emu dir/{i}.exe")])
        for e in el.EMULATORS:
            for sid in e.plays:
                got = em.expand("x", el.command(e, sid), rom, finder)
                self.assertTrue(got.argv[0].endswith(f"{e.id}.exe"), got.argv)
                self.assertEqual(got.argv.count(str(rom)), 1)
                self.assertFalse([a for a in got.argv if a.startswith("%")], got.argv)
        got = em.expand("x", el.command(el.BY_ID["ARES"], "gb"), rom, finder)
        self.assertEqual(got.argv[1:], ["--fullscreen", "--system", "Game Boy", str(rom)])
        got = em.expand("x", el.command(el.BY_ID["XEMU"], "xbox"), rom, finder)
        self.assertEqual((got.cwd, got.argv[1:]), (str(Path("D:/Emu dir")), ["-dvd_path", str(rom)]))
        self.assertTrue(el.command(el.BY_ID["XEMU"], "xbox").startswith("%STARTDIR%=%EMUDIR% %EMULATOR_XEMU% "))


class Found(Base):
    def test_each_place(self):
        a = self.put("a/retroarch.exe")
        b = self.put("Program Files/mGBA/mGBA.exe")
        c = self.put("x/Cemu.exe")
        d = self.put("Old PC/Dolphin 5/Dolphin.exe")
        (d.parent / "Sys").mkdir()
        e = self.put("steam/common/RetroArch/retroarch.exe")
        f = self.put("Emus/nintendo/snes9x-x64.exe")
        (self.base / "menu" / "Emus").mkdir(parents=True)
        (self.base / "menu" / "Emus" / "Dolphin.lnk").write_bytes(lnk(str(d)))
        self.here.paths = [str(a), "", "relative.exe", '"' + str(self.base / "gone" / "ares.exe") + '"']
        self.here.programs = [(str(b.parent), ""), ("", f"{c},0"), ("", ""), (r"\\server\share", r"\\server\share\mesen.exe,0"), ("C:\\does not exist", "x")]
        self.here.links, self.here.steams, self.here.use = [self.base / "menu", self.base / "no"], [self.base / "steam" / "common"], [self.base / "Emus", self.base / "none"]
        found = self.look()
        self.assertEqual(found, {"RETROARCH": [a, e], "MGBA": [b], "CEMU": [c], "DOLPHIN": [d], "SNES9X": [f]})

    def test_a_name_others_use_too(self):
        self.put("KDE/Dolphin.exe")
        self.here.use = [self.base]
        self.assertEqual(self.look(), {})

    def test_friend_2(self):
        """Emulators unpacked one by one, under any name (made up)."""
        want = {}
        for rel, e in (("Games/Emulators/dolphin-x64-5.0-x/Dolphin.exe", "DOLPHIN"), ("Games/Emulators/PCSX2 v2/pcsx2-qt.exe", "PCSX2"), ("Games/Emulators/duck/duckstation-qt-x64-ReleaseLTCG.exe", "DUCKSTATION"),
                       ("Games/Emulators/mGBA-0.10-win64/mGBA.exe", "MGBA"), ("Games/Emulators/Snes9x 1.63/snes9x-x64.exe", "SNES9X"), ("Games/Emulators/Nintendo/melon/melonDS.exe", "MELONDS")):
            want[e] = [self.put(rel)]
        (want["DOLPHIN"][0].parent / "Sys").mkdir()
        self.here.use = [self.base / "Games" / "Emulators"]
        self.assertEqual(self.look(), want)

    def test_of_copies_lying_about_the_newest(self):
        old, new = self.put("E/a/ares.exe", 1000), self.put("E/z/ares.exe", 2000)
        sure = self.put("set/ares.exe", 500)
        self.here.use = [self.base / "E"]
        self.assertEqual(self.look()["ARES"], [new, old])
        self.here.programs = [(str(sure.parent), "")]
        self.assertEqual(self.look()["ARES"], [sure, new, old])                      # what Windows knows comes first

    def test_how_deep_and_what_is_left_alone(self):
        self.put("E/1/2/ares.exe")
        self.put("E/1/2/3/mesen.exe")
        for d in ("node_modules", ".git", "steamapps"):
            self.put(f"E/{d}/cemu.exe")
        self.put("E/ares.txt")
        (self.base / "E" / "rmg.exe").mkdir()                                        # a folder of that name
        self.here.use = [self.base / "E"]
        self.assertEqual(sorted(self.look()), ["ARES"])

    def test_links_and_the_cloud(self):
        self.put("E/cloud/ares.exe")
        self.put("E/plain/mesen.exe")
        self.here.use = [self.base / "E"]
        real = places._leave
        for bit in (0x2, 0x4, 0x400, 0x1000, 0x40000, 0x400000):
            asked = []

            def leave(e):
                asked.append(e.name)
                return e.name == "cloud" or real(e)
            with mock.patch.object(places, "_leave", leave), mock.patch.object(places, "_entries", side_effect=places._entries) as listed:
                self.assertEqual(sorted(self.look()), ["MESEN"])
            self.assertFalse([c for c in listed.call_args_list if str(c.args[0]).endswith("cloud")])
            entry = SimpleNamespace(stat=lambda follow_symlinks: SimpleNamespace(st_file_attributes=bit | 0x20), is_symlink=lambda: False)
            self.assertTrue(places._leave(entry), hex(bit))
        entry.stat = lambda follow_symlinks: SimpleNamespace(st_file_attributes=0x10 | 0x20)
        self.assertFalse(places._leave(entry))
        entry.is_symlink = lambda: True
        self.assertTrue(places._leave(entry))

    def test_a_hidden_program_and_one_seen_twice(self):
        a = self.put("E/ares.exe")
        self.put("E/mesen.exe")
        real = places._leave
        self.here.use = [self.base / "E", self.base / "E"]
        self.here.programs = [(str(self.base / "E"), str(a) + ",0")]
        with mock.patch.object(places, "_leave", lambda e: e.name == "mesen.exe" or real(e)):
            self.assertEqual(self.look(), {"ARES": [a]})

    def test_its_limits(self):
        for i in range(40):
            self.put(f"E/{i:02}/x/y.txt")
        self.put("E/zz/ares.exe")
        self.here.use = [self.base / "E"]
        with mock.patch.object(places, "MOST_DIRS", 10):
            ix = places.Index(self.here)
        self.assertEqual((ix.found, ix.dirs), ({}, 10))
        t = [0.0]

        def clock():
            t[0] += 0.5
            return t[0]
        ix = places.Index(self.here, clock=clock)
        self.assertLess(ix.dirs, 30)

    def test_one_place_that_fails_is_not_the_end(self):
        a = self.put("E/ares.exe")
        self.here.use = [self.base / "E"]
        for name in ("app_paths", "installed", "shortcut_folders", "steam"):
            setattr(self.here, name, mock.Mock(side_effect=RuntimeError("x")))
        self.assertEqual(self.look(), {"ARES": [a]})
        self.here.usual = mock.Mock(side_effect=OSError("x"))
        self.assertEqual(self.look(), {})

    def test_one_without_permission_skips_only_itself(self):
        good, bad = self.put("one/ares.exe"), self.put("locked/mesen.exe")
        real = Path.is_file
        for err in (PermissionError(13, "no"), OSError(53, "no network path"), OSError(1231, "unreachable")):
            def is_file(p):
                if "locked" in str(p):
                    raise err
                return real(p)
            for name, value in (("paths", [str(bad), str(good)]), ("programs", [(str(bad.parent), ""), (str(good.parent), "")]), ("use", [bad.parent, good.parent])):
                self.here = Here(self.base)
                setattr(self.here, name, value)
                with mock.patch.object(Path, "is_file", is_file):
                    self.assertEqual(self.look(), {"ARES": [good]}, name)
        odd = [SimpleNamespace(name="a.exe", is_dir=mock.Mock(side_effect=PermissionError)), SimpleNamespace(name="d", path="x", is_dir=mock.Mock(side_effect=PermissionError))]
        real_entries = places._entries
        with mock.patch.object(places, "_entries", lambda f: odd + real_entries(f)):
            self.here = Here(self.base)
            self.here.use = [good.parent]
            self.here.links = [good.parent]
            self.assertEqual(self.look(), {"ARES": [good]})

    def test_no_network_drive_is_looked_into(self):
        a, asked = self.put("E/ares.exe"), []
        (self.base / "menu").mkdir()
        (self.base / "menu" / "z.lnk").write_bytes(lnk("Z:\\emu\\cemu.exe"))
        self.here.paths, self.here.programs = ["Z:\\emu\\ares.exe", str(a)], [("Z:\\games", "Z:\\games\\mesen.exe,0")]
        self.here.links, self.here.steams, self.here.use = [self.base / "menu", Path("Z:/menu")], [Path("Z:/steam/common")], [Path("Z:/Emulators")]
        real_file, real_dir, real_stat, real_kind = Path.is_file, places._entries, os.lstat, places._kind
        seen = lambda p: asked.append(str(p)) if str(p)[:1].upper() == "Z" else None
        with mock.patch.object(places, "_kind", lambda c: 4 if c == "Z" else real_kind(c)), mock.patch.object(Path, "is_file", lambda p: seen(p) or real_file(p)), \
                mock.patch.object(places, "_entries", lambda f: seen(f) or real_dir(f)), mock.patch.object(os, "lstat", lambda p, **k: seen(p) or real_stat(p, **k)):
            self.assertEqual(self.look(), {"ARES": [a]})
            self.assertFalse(places.there("Z:\\emu\\ares.exe"))
        self.assertEqual(asked, [])

    def test_what_kind_of_drive(self):
        for kind, want in ((0, False), (1, False), (2, True), (3, True), (4, False), (5, False), (6, False)):
            places._DRIVES.clear()
            with mock.patch.object(places, "_kind", return_value=kind) as asked:
                self.assertEqual([places._here(p) for p in ("Q:\\x", "q:/y", "Q:", "\\\\pc\\x", "x", "")], [want, want, False, False, False, False], kind)
            asked.assert_called_once_with("Q")

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_roots_that_are_links_are_not_followed(self):
        import _winapi
        self.put("elsewhere/ares.exe")
        self.put("elsewhere/sub/mesen.exe")
        link = self.base / "Games"
        _winapi.CreateJunction(str(self.base / "elsewhere"), str(link))
        self.addCleanup(os.rmdir, link)
        for name, value in (("use", [link, link / "sub"]), ("programs", [(str(link), ""), (str(link / "sub"), "")]), ("links", [link])):
            self.here = Here(self.base)
            setattr(self.here, name, value)
            (self.base / "elsewhere" / "x.lnk").write_bytes(lnk(str(self.base / "elsewhere" / "ares.exe")))
            self.assertEqual(self.look(), {}, name)
        self.here = Here(self.base)
        self.here.use = [self.base / "elsewhere"]
        self.assertEqual(sorted(self.look()), ["ARES", "MESEN"])

    def test_a_shortcut_that_is_only_in_the_cloud_is_not_opened(self):
        a = self.put("E/ares.exe")
        (self.base / "menu").mkdir()
        (self.base / "menu" / "a.lnk").write_bytes(lnk(str(a)))
        self.here.links = [self.base / "menu"]
        self.assertEqual(self.look(), {"ARES": [a]})
        with mock.patch.object(places, "_leave", lambda e: e.name.endswith(".lnk")), mock.patch.object(places, "lnk_target", return_value=None) as opened:
            self.assertEqual(self.look(), {})
        opened.assert_not_called()

    def test_each_folder_has_its_share(self):
        for i in range(60):
            self.put(f"big/{i:03}/x/y.txt")
        a = self.put("Downloads/z/ares.exe")
        self.here.use = [self.base / "big", self.base / "Downloads"]
        with mock.patch.object(places, "MOST_DIRS", 50):
            ix = places.Index(self.here)
        self.assertEqual(ix.found, {"ARES": [a]})
        self.assertLessEqual(ix.dirs, 50)

    def test_the_time_is_for_all_of_it(self):
        self.here.paths = [str(self.put(f"p{i}/ares.exe")) for i in range(50)]
        self.here.programs = [(str(self.put(f"q{i}/mesen.exe").parent), "") for i in range(50)]
        t = [0.0]

        def clock():
            t[0] += 1.0
            return t[0]
        ix = places.Index(self.here, clock=clock)
        self.assertLess(len(ix.found["ARES"]), 15)
        self.assertNotIn("MESEN", ix.found)
        self.assertTrue(ix.done)

    def test_one_that_is_gone_is_not_handed_out(self):
        a, b = self.put("E/ares.exe", 2000), self.put("F/ares.exe", 1000)
        self.here.use = [self.base / "E", self.base / "F"]
        places._index[0] = places.Index(self.here)
        finder = em.Finder(em.Table.builtin(), which=lambda n: None)
        self.assertEqual(finder.exe("ARES"), a)
        a.unlink()
        self.assertEqual((finder.exe("ARES"), places.find("ARES")), (b, [b]))
        b.unlink()
        self.assertIsNone(finder.exe("ARES"))
        with mock.patch.object(Path, "is_file", side_effect=PermissionError):
            self.assertEqual(places.find("ARES"), [])

    def test_shortcuts(self):
        p = self.base / "s.lnk"
        for data, want in ((lnk(r"D:\E m u\Dolphin.exe"), r"D:\E m u\Dolphin.exe"), (lnk("D:\\Emü\\x.exe", False), "D:\\Emü\\x.exe"), (lnk("D:\\ゲーム\\x.exe"), "D:\\ゲーム\\x.exe"),
                           (lnk("D:\\x.exe", flags=0x01), None), (lnk("D:\\x.exe", info=0), None), (b"", None), (b"MZ" * 100, None), (lnk("D:\\x.exe")[:90], None),
                           (b"\x4c\0\0\0" + b"\xff" * 200, None)):
            p.write_bytes(data)
            self.assertEqual(places.lnk_target(p), want, data[:8])
        self.assertIsNone(places.lnk_target(self.base / "none.lnk"))

    def test_paths_as_windows_writes_them(self):
        with mock.patch.dict(os.environ, {"EMUS": "D:\\Emus"}), mock.patch.object(places, "_kind", return_value=3):
            for text, want in (('"C:\\a b\\x.exe",0', "C:\\a b\\x.exe"), ("C:\\a\\x.exe,-12", "C:\\a\\x.exe"), ("C:\\a,b\\x.exe", "C:\\a,b\\x.exe"), (" C:/a/x.exe ", "C:/a/x.exe"),
                               ("%EMUS%\\x.exe", "D:\\Emus\\x.exe"), ("\\\\pc\\s\\x.exe", ""), ("x.exe", ""), ("", ""), (None, ""), ("shell:x", "")):
                self.assertEqual(places._local(text), want, text)


class Registry(Base):
    """What is read of the registry: those values, no other."""

    def test_only_these(self):
        asked = []

        class Key:
            def __init__(self, path):
                self.path = path

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

        class Reg:
            HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "U", "M"
            keys = {"U": {"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths": ["retroarch.exe"], "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall": ["A"]},
                    "M": {"SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall": ["B"]}}

            def OpenKey(self, hive, path):
                if path not in self.keys[hive] and not any(path == k + "\\" + n for k, v in self.keys[hive].items() for n in v):
                    raise FileNotFoundError(path)
                return Key((hive, path))

            def EnumKey(self, k, i):
                names = self.keys[k.path[0]].get(k.path[1], [])
                if i >= len(names):
                    raise OSError
                return names[i]

            def QueryValueEx(self, k, name):
                asked.append(name)
                return ("D:\\x" if name != "DisplayIcon" else 7, 1)
        here = object.__new__(places_windows)
        here.w = Reg()
        self.assertEqual(list(here.app_paths()), ["D:\\x"])
        self.assertEqual(list(here.installed()), [("D:\\x", ""), ("D:\\x", "")])
        self.assertEqual(set(asked), {"", "InstallLocation", "DisplayIcon"})


places_windows = places.Windows


class Switch(Base):
    def test_never_without_the_real_app(self):
        self.assertFalse(places.allowed())
        self.assertIsNone(places.index())
        self.assertEqual(places.find("DOLPHIN"), [])
        with mock.patch.object(threading, "Thread", side_effect=AssertionError):
            places.warm()
        text = (Path(__file__).resolve().parent.parent / "tools" / "pc_main.py").read_text(encoding="utf-8")
        self.assertIn(f'os.environ.setdefault("{places.ENV}", "1")', text)

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_once_and_again_when_asked(self):
        a = self.put("E/ares.exe")
        self.here.use = [self.base / "E"]
        made = []

        def windows():
            made.append(1)
            return self.here
        with mock.patch.dict(os.environ, {places.ENV: "1"}), mock.patch.object(places, "Windows", windows):
            self.assertFalse(places.known())
            places.warm()
            self.assertTrue(places.wait(5) and places.known())
            self.assertEqual((places.find("ARES"), places.find("CEMU"), len(made)), ([a], [], 1))
            b = self.put("E/b/cemu.exe")
            self.assertEqual(places.find("CEMU"), [])
            places.forget()
            self.assertTrue(places.wait(5))
            self.assertEqual((places.find("CEMU"), len(made)), ([b], 2))
            with mock.patch.object(places, "Windows", side_effect=OSError("no registry")):
                places.forget()
                self.assertTrue(places.wait(5))                                      # (an error in it is the end of it, not of CartShelf)
                self.assertEqual(places.find("CEMU"), [])

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_a_start_never_waits_for_the_search(self):
        a, b = self.put("E/ares.exe"), self.put("late/cemu.exe")
        go, asked = threading.Event(), threading.Event()

        def slow():
            asked.set()
            go.wait(10)                                                              # a drive that doesn't answer
            return [(str(b.parent), "")]
        self.here.paths, self.here.installed = [str(a)], slow
        with mock.patch.dict(os.environ, {places.ENV: "1"}), mock.patch.object(places, "Windows", lambda: self.here):
            finder = em.Finder(em.Table.builtin(), which=lambda n: None)
            began = time.monotonic()
            finder.exe("CEMU")
            self.assertTrue(asked.wait(5))
            self.assertEqual((finder.exe("ARES"), finder.exe("CEMU"), places.known()), (a, None, False))      # what is known so far
            self.assertLess(time.monotonic() - began, 3)
            self.assertFalse(places.wait(0.1))
            go.set()
            self.assertTrue(places.wait(5))
            self.assertEqual(finder.exe("CEMU"), b)                                  # (the "no" from before wasn't kept)

    def test_a_rule_beats_a_place(self):
        table = em.Table.builtin()
        mine = self.put("mine/ares.exe")
        table.find["ARES"] = [str(mine)]
        f = em.Finder(table, which=lambda n: None, places=lambda i: [Path("D:/other.exe")])
        self.assertEqual((f.exe("ARES"), f.exe("CEMU")), (mine, Path("D:/other.exe")))

    def test_the_handheld_and_android_never_ask(self):
        root = Path(__file__).resolve().parent.parent / "cartshelf"
        for p in list(root.glob("*.py")) + list((root / "android").glob("*.py")):
            self.assertNotIn("emulator_places", p.read_text(encoding="utf-8"), p.name)


class Plugged(Base):
    def test_look_again_sees_a_stick_plugged_in_meanwhile(self):
        self.addCleanup(places._DRIVES.clear)
        with mock.patch.object(places, "_kind", lambda letter: 1):
            places._DRIVES.clear()
            self.assertFalse(places._here("Q:\\x"))
        with mock.patch.object(places, "_kind", lambda letter: 2):
            self.assertFalse(places._here("Q:\\x"))
            places.forget()
            self.assertTrue(places._here("Q:\\x"))


class Pages(Base):
    def setUp(self):
        super().setUp()
        from cartshelf.app import App
        roms = self.base / "roms"
        for rel in ("nes/A.nes", "gc/B.iso", "n64/C.z64"):
            self.put(f"roms/{rel}")
        self.spots = {}
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pc, "esde_install", lambda: None),
                  mock.patch.object(places, "find", lambda i: self.spots.get(i, []))):
            p.start()
            self.addCleanup(p.stop)
        pc._TABLES.clear()
        self.addCleanup(pc._TABLES.clear)
        self.app = App(config.load_config(str(roms), str(self.base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.app.menu = None
        self.app.cfg.animations = False

    def have(self, *ids):
        self.spots = {i: [self.put(f"emus/{el.BY_ID[i].exes[0].replace('*', '')}")] for i in ids}
        pc.emulator_table(self.app.cfg, refresh=True)

    def open(self):
        self.app.menu = menus.library_page(self.app).load()
        self.press("Emulators")
        return [i.label for i in self.app.menu.items]

    def press(self, label):
        self.app.menu.sel = next(i for i, it in enumerate(self.app.menu.items) if it.label.startswith(label))
        self.app.on_action("a")
        self.app.render()

    def saved(self):
        self.assertFalse((self.base / "data" / "emulators.json").exists())
        return json.loads((self.base / "data" / "found_emulators.json").read_text(encoding="utf-8"))

    def test_none(self):
        self.assertEqual(self.open(), ["Nintendo Entertainment System", "Nintendo 64", "GameCube", "Choose a program ...", "Look again"])
        self.assertEqual(self.app.menu.paragraph, ("No emulator was found: choose yours.",))

    def test_found_ones_and_systems_without(self):
        self.have("DOLPHIN", "MESEN", "SIMPLE64")
        self.assertEqual(self.open(), ["Dolphin   GC, WII", "Mesen   10 systems", "simple64   found only", "Nintendo 64", "Choose a program ...", "Look again"])
        self.press("Dolphin")
        self.assertEqual([i.label for i in self.app.menu.items], ["Program", "Starts", "Choose another program ..."])
        self.assertEqual(self.app.menu.items[0].value, str(self.spots["DOLPHIN"][0]))

    def test_a_game_starts_with_a_lone_emulator(self):
        from cartshelf import launcher
        self.have("MESEN", "DOLPHIN")
        g = {s: self.app.library[s][0] for s in ("nes", "gc", "n64")}
        self.assertEqual(launcher.plan(self.app.cfg, g["nes"]), [str(self.spots["MESEN"][0]), "--fullscreen", str(g["nes"].path)])
        self.assertEqual(launcher.plan(self.app.cfg, g["gc"]), [str(self.spots["DOLPHIN"][0]), "-b", "-e", str(g["gc"].path)])
        self.assertEqual(launcher.plan(self.app.cfg, g["n64"]), [launcher.NO_EMULATOR, "Install RetroArch or Rosalie's Mupen GUI to play this"])

    def test_only_those_that_are_here_are_offered_for_a_game(self):
        self.have("MESEN")
        game = self.app.library["nes"][0]
        self.assertEqual(pc.emulator_options(self.app.cfg, game), [("", "System default: Mesen (Standalone)"), ("FCEUmm", "FCEUmm (not installed)"),
                                                                 ("Nestopia UE", "Nestopia UE (not installed)"), ("Mesen (Standalone)", "Mesen (Standalone)")])
        pc.set_game_emulator(self.app.cfg, game, "ares (Standalone)")
        self.assertIn(("ares (Standalone)", "ares (Standalone) (not installed)"), pc.emulator_options(self.app.cfg, game))
        self.assertEqual([i.label for i in menus.game_emulator(self.app, game).items], ["Emulator", "Emulators"])

    def choose(self, program, label="Choose a program ..."):
        with mock.patch.object(custom_menus, "pick_file", return_value=program) as asked:
            self.press(label)
        asked.assert_called_once()

    def test_choose_one_its_name_says_what_it_is(self):
        exe = self.put("somewhere odd/Mesen.exe")
        self.open()
        self.choose(str(exe))
        self.assertEqual(self.saved(), {"chosen": {"MESEN": str(exe)}})
        self.assertTrue(self.app.menu.items[0].label.startswith("Mesen"))
        self.assertEqual(self.app.menu.title, "Emulators")
        self.press("Mesen")
        self.press("As found")
        self.assertEqual(self.saved(), {"chosen": {}})
        self.assertEqual((self.app.menu.title, self.app.menu.paragraph), ("Emulators", ("No emulator was found: choose yours.",)))
        self.app.on_action("b")
        self.assertEqual(self.app.menu.title, "Games & Library")

    def test_choose_one_with_another_name(self):
        exe = self.put("x/my emu.exe")
        self.open()
        self.choose(str(exe))
        self.assertEqual(self.app.menu.title, "What is my emu.exe?")
        self.press("Project64")
        self.assertEqual((self.saved(), self.app.menu.title), ({"chosen": {"PROJECT64": str(exe)}}, "Emulators"))

    def test_another_program_for_a_found_one(self):
        self.have("DOLPHIN")
        exe = self.put("new/whatever.exe")
        self.open()
        self.press("Dolphin")
        self.choose(str(exe), "Choose another")
        self.assertEqual(self.saved(), {"chosen": {"DOLPHIN": str(exe)}})
        self.assertEqual(self.app.menu.items[0].help, str(exe))

    def test_what_is_refused_changes_nothing(self):
        self.open()
        folder = self.base / "dir.exe"
        folder.mkdir()
        for program in (None, "", str(self.base / "gone.exe"), str(self.put("a.lnk")), str(self.put("a.bat")), "\\\\pc\\s\\mesen.exe", str(self.put("100%APPDATA%/Mesen.exe")), "Mesen.exe", str(folder)):
            self.choose(program)
            self.assertFalse((self.base / "data" / "found_emulators.json").exists(), program)
            self.assertEqual(self.app.menu.title, "Emulators")

    def test_what_is_written_by_hand_is_never_touched(self):
        path = self.base / "data" / "emulators.json"
        path.parent.mkdir(exist_ok=True)
        mine, exe, two = self.put("hand/Mesen.exe"), self.put("x/Mesen.exe"), self.put("y/Mesen.exe")
        for hand in ({"emulators": {"MESEN": [str(mine)]}}, {"emulators": {"mesen": [str(mine)], "MESEN": ["D:/b/Mesen.exe"]}, "systems": {"nes": {"default": "Mine"}}, "games": {"nes:a": "x"}}):
            path.write_text(json.dumps(hand), encoding="utf-8")
            before = path.read_bytes()
            for p in (exe, two):
                self.assertTrue(page.set_own(self.app.cfg, "MESEN", str(p)))
                self.assertEqual(pc.emulator_table(self.app.cfg)[1].exe("MESEN"), p)         # the choice is what is used
            self.assertTrue(page.set_own(self.app.cfg, "MESEN", ""))
            self.assertEqual((page.own(self.app.cfg, "MESEN"), path.read_bytes()), ("", before))
        path.write_text(json.dumps({"emulators": {"MESEN": [str(mine)]}}), encoding="utf-8")
        pc.emulator_table(self.app.cfg, refresh=True)
        self.assertEqual(pc.emulator_table(self.app.cfg)[1].exe("MESEN"), mine)
        self.open()
        self.press("Mesen")
        self.assertEqual([i.label for i in self.app.menu.items], ["Program", "Starts", "Choose another program ..."])        # no "As found": it wasn't chosen here

    def test_a_damaged_file_is_left_alone(self):
        path = self.base / "data" / "found_emulators.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text("{oops", encoding="utf-8")
        self.assertFalse(page.set_own(self.app.cfg, "MESEN", "D:/x/Mesen.exe"))
        self.assertEqual(path.read_text(encoding="utf-8"), "{oops")
        for odd in ('{"chosen": 7}', '{"chosen": {"MESEN": [1], "x": 3}}', '{"chosen": {"MESEN": ""}}', "{}"):
            path.write_text(odd, encoding="utf-8")
            self.assertEqual(page.own(self.app.cfg, "MESEN"), "", odd)
            pc.emulator_table(self.app.cfg, refresh=True)
            self.assertTrue(page.set_own(self.app.cfg, "MESEN", "D:/x/Mesen.exe"), odd)
            self.assertEqual(page.own(self.app.cfg, "MESEN"), "D:/x/Mesen.exe", odd)

    def test_a_game_s_page_says_what_is_so_now(self):
        self.app.menu = menus.game_emulator(self.app, self.app.library["nes"][0]).load()
        before = [k for k, _ in self.app.menu.items[0].options]
        self.assertNotIn("Mesen (Standalone)", before)
        exe = self.put("x/Mesen.exe")
        self.press("Emulators")
        self.choose(str(exe))
        self.app.on_action("b")
        self.assertEqual(self.app.menu.title, "Emulator")
        self.assertIn(("Mesen (Standalone)", "Mesen (Standalone)"), self.app.menu.items[0].options)

    def test_still_looking_is_said(self):
        with mock.patch.object(places, "known", return_value=False):
            self.open()
            self.assertEqual(self.app.menu.paragraph, ("Still looking: Look again shows the rest.",))

    def test_look_again(self):
        self.open()
        self.spots = {"MGBA": [self.put("emus/mgba.exe")]}
        with mock.patch.object(places, "wait", return_value=True), mock.patch.object(places, "forget") as forgot:
            self.press("Look again")
            for _ in range(200):
                if self.app._bg is None or self.app._bg["finished"]:
                    break
                time.sleep(0.02)
            self.app._finish_background()
        forgot.assert_called_once()
        self.assertTrue(self.app.menu.items[0].label.startswith("mGBA"))

    def test_kiosk_hides_it(self):
        self.app.kiosk.set_enabled(True)
        self.app.kiosk.relock()
        self.assertFalse({"ROM folder", "Emulators"} & {i.label for i in menus.library_page(self.app).load().items})


class OnTheHandheld(Base):
    def test_no_such_row(self):
        from cartshelf.app import App
        (self.base / "roms").mkdir()
        app = App(config.load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="rg34xx-sp"), headless=True)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.assertNotIn("Emulators", [i.label for i in menus.library_page(app).items])


del Base

if __name__ == "__main__":
    unittest.main()
