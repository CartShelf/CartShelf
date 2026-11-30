"""The rename RetroShelf -> CartShelf (2026-11-28), the PC side: every way something of the old name is carried over. Everything happens in
temporary folders, a fake registry and a fake kernel; this PC's own %APPDATA%, registry and processes are never touched."""
import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cartshelf import backup, config, profiles, romdelete
from cartshelf.pc import autostart, data_move, running

OLD = "Retro" + "Shelf"                   # (the old name, built so the step-2 search finds only its own markers)


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.ad = self.base / "Roaming"
        self.ad.mkdir()
        p = mock.patch.dict(os.environ, {"APPDATA": str(self.ad), "LOCALAPPDATA": str(self.base / "Local")})
        p.start()
        self.addCleanup(p.stop)

    def put(self, rel, data: bytes = b"x") -> Path:
        p = self.ad / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p


class Move(Temp):
    def old_folder(self):
        old = self.ad / OLD
        self.put(f"{OLD}/state.json", json.dumps({"favorites": ["gba:A.gba"]}).encode())
        self.put(f"{OLD}/theme.json", json.dumps({"stickers": [{"file": str(old / "stickers" / "a.png")}], "other": "C:/Elsewhere/x.png"}).encode())
        self.put(f"{OLD}/rom_folders.json", json.dumps({"folders": [str(old / "more roms"), "D:/Games"]}).encode())
        self.put(f"{OLD}/stickers/a.png", b"\x89PNG" + bytes(100))
        self.put(f"{OLD}/labels/gba/A.png", b"\x89PNG" + bytes(50))
        self.put(f"{OLD}/retroshelf.log", b"log text\n")
        self.put(f"{OLD}/retroshelf.log.1", b"older\n")
        self.put(f"{OLD}/{OLD}-report.zip", b"PK")
        self.put(f"{OLD}/retroshelf.lock", b"")
        self.put(f"{OLD}/roms/gba/A.gba", b"rom" * 1000)
        return old

    def test_moved_once_whole_and_the_old_folder_left_with_a_note(self):
        old = self.old_folder()
        before = {p.relative_to(old).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in old.rglob("*") if p.is_file()}
        self.assertEqual(data_move.run(), self.ad / "CartShelf")
        new = self.ad / "CartShelf"
        self.assertEqual(data_move.LAST["result"], "moved")
        self.assertEqual(json.loads((new / "state.json").read_text(encoding="utf-8")), {"favorites": ["gba:A.gba"]})
        self.assertTrue((new / "labels/gba/A.png").is_file() and (new / "stickers/a.png").is_file())
        self.assertEqual(((new / "cartshelf.log").read_text(), (new / "cartshelf.log.1").read_text()), ("log text\n", "older\n"))
        self.assertTrue((new / "CartShelf-report.zip").is_file())
        self.assertFalse((new / "roms").exists() or (new / "retroshelf.lock").exists())      # (the ROMs stay; a lock is a run's)
        self.assertEqual(json.loads((new / "config.json").read_text(encoding="utf-8")), {"roms_dir": str(old / "roms")})
        theme = json.loads((new / "theme.json").read_text(encoding="utf-8"))
        self.assertEqual(theme, {"stickers": [{"file": str(new / "stickers" / "a.png")}], "other": "C:/Elsewhere/x.png"})
        self.assertEqual(json.loads((new / "rom_folders.json").read_text(encoding="utf-8"))["folders"], [str(new / "more roms"), "D:/Games"])
        after = {p.relative_to(old).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in old.rglob("*") if p.is_file()}
        self.assertEqual({k: v for k, v in after.items() if k != data_move.NOTE}, before)    # the old folder: as it was, plus the note
        self.assertIn(str(new), (old / data_move.NOTE).read_text(encoding="utf-8"))
        self.assertFalse((self.ad / "CartShelf.part").exists())
        (new / "state.json").write_text("{}", encoding="utf-8")
        self.assertEqual(data_move.run(), new)                                                 # once: the new folder is never copied over again
        self.assertEqual((data_move.LAST["result"], (new / "state.json").read_text()), ("nothing", "{}"))

    def test_a_roms_dir_of_its_own_is_kept(self):
        old = self.old_folder()
        self.put(f"{OLD}/config.json", json.dumps({"roms_dir": "E:/My ROMs", "sounds": False}).encode())
        data_move.run()
        self.assertEqual(json.loads((self.ad / "CartShelf" / "config.json").read_text(encoding="utf-8")), {"roms_dir": "E:/My ROMs", "sounds": False})
        self.put(f"{OLD}/x", b"")
        self.assertTrue(old.is_dir())

    def test_a_roms_dir_in_the_old_folder_points_there_still(self):
        old = self.old_folder()
        self.put(f"{OLD}/config.json", json.dumps({"roms_dir": str(old / "roms")}).encode())
        data_move.run()
        self.assertEqual(json.loads((self.ad / "CartShelf" / "config.json").read_text(encoding="utf-8"))["roms_dir"], str(old / "roms"))

    def test_nothing_without_an_old_folder_or_with_a_new_one(self):
        self.assertEqual(data_move.run(), self.ad / "CartShelf")                                 # a fresh install
        self.assertEqual(data_move.LAST["result"], "nothing")
        self.assertFalse((self.ad / "CartShelf").exists())
        self.old_folder()
        (self.ad / "CartShelf").mkdir()
        self.assertEqual(data_move.run(), self.ad / "CartShelf")
        self.assertEqual((data_move.LAST["result"], list((self.ad / "CartShelf").iterdir())), ("nothing", []))

    def test_a_failed_copy_switches_nothing_and_this_start_uses_the_old_folder(self):
        old = self.old_folder()
        real = data_move._hash
        with mock.patch.object(data_move, "_hash", lambda p: "x" if p.name == "state.json" and "part" in str(p) else real(p)):
            self.assertEqual(data_move.run(), old)
        self.assertTrue(data_move.LAST["result"].startswith("failed: state.json differs"))
        self.assertFalse((self.ad / "CartShelf").exists() or (self.ad / "CartShelf.part").exists())
        self.assertFalse((old / data_move.NOTE).exists())
        with mock.patch("shutil.copytree", side_effect=OSError("disk full")):
            self.assertEqual(data_move.run(), old)
        self.assertIn("disk full", data_move.LAST["result"])
        self.assertEqual(data_move.run(), self.ad / "CartShelf")                                 # the next start: moved
        self.assertEqual(data_move.LAST["result"], "moved")

    def test_a_half_copy_another_start_left(self):
        old = self.old_folder()
        part = self.ad / "CartShelf.part"
        (part / "half").mkdir(parents=True)
        self.assertEqual(data_move.run(), old)                                                  # young: maybe another start at work
        self.assertEqual(data_move.LAST["result"], "busy")
        self.assertTrue(part.exists())
        self.assertEqual(data_move.move_once(old, self.ad / "CartShelf", data_move.SKIP, clock=lambda: time.time() + 3600), "moved")
        self.assertFalse((self.ad / "CartShelf" / "half").exists() or part.exists())

    def test_a_count_or_size_that_differs_fails(self):
        old = self.old_folder()
        with mock.patch.object(data_move, "_files", side_effect=[{"a": 1}, {"a": 2}]):
            self.assertEqual(data_move.run(), old)
        self.assertIn("differ", data_move.LAST["result"])

    def test_the_log_line(self):
        self.old_folder()
        data_move.run()
        log = mock.Mock()
        data_move.log_last(log)
        self.assertIn("moved", log.info.call_args[0][1])
        data_move.LAST["result"] = "nothing"
        log.reset_mock()
        data_move.log_last(log)
        log.info.assert_not_called()

    def test_the_pc_start_moves_it_then_runs_on_the_right_folder(self):
        old = self.old_folder()
        src = Path(__file__).resolve().parent.parent.joinpath("tools", "pc_main.py").read_text(encoding="utf-8")
        start = src[src.index('if __name__ == "__main__":'):]
        self.assertLess(start.index("data_move.run()"), start.index("main.main()"))
        argv = ["CartShelf.exe"]
        with mock.patch.object(data_move, "move_once", return_value="failed: x"), mock.patch.object(sys, "argv", argv):
            import textwrap
            code = textwrap.dedent(start.split("\n    app_icon.use_app_id()")[0].replace('if __name__ == "__main__":\n', ""))
            exec(compile(code, "pc_main", "exec"), {"sys": sys})
        self.assertEqual(argv, ["CartShelf.exe", "--data", str(old)])                          # not moved: this start on the old folder
        argv = ["CartShelf.exe", "--data", "X:/own"]
        with mock.patch.object(data_move, "run", side_effect=AssertionError("moved")), mock.patch.object(sys, "argv", argv):
            exec(compile(code, "pc_main", "exec"), {"sys": sys})
        self.assertEqual(argv, ["CartShelf.exe", "--data", "X:/own"])                          # a folder of the user's own: never moved

    def test_the_profile(self):
        self.assertEqual((profiles.PC.data_dir.name, profiles.PC.roms_dir.parent.name), ("CartShelf", "CartShelf"))


class NeverNew(Temp):
    """Owner's data, 2026-11-28: an uninstall had removed the settings files; the moved folder was taken for a new install and
    first_run wrote the built-in look over it. A moved folder is never new; nothing moved is overwritten."""

    def test_a_moved_folder_without_settings_is_not_new(self):
        from cartshelf import first_run
        self.put(f"{OLD}/theme.json.before-helper-picks", json.dumps({"cart_games": {"gba:A.gba": {"label": "x.png"}}}).encode())
        self.put(f"{OLD}/scrapehelper_picks.json", b"{}")
        self.put(f"{OLD}/boxart/gba/A.png", b"\x89PNG")
        new = data_move.run()
        self.assertEqual(data_move.LAST["result"], "moved")
        self.assertIn("none of the settings files", data_move.LAST["warning"])
        self.assertTrue((new / data_move.MARKER).is_file())
        self.assertFalse(first_run.is_new(new))
        before = {p.name: p.read_bytes() for p in new.iterdir() if p.is_file()}
        self.assertFalse(first_run.apply(SimpleNamespace(data_dir=new)))
        self.assertEqual({p.name: p.read_bytes() for p in new.iterdir() if p.is_file()}, before)      # nothing written
        log = mock.Mock()
        data_move.log_last(log)
        self.assertIn("none of the settings files", log.warning.call_args[0][1])

    def test_a_fresh_install_is_still_new_and_a_good_move_has_no_warning(self):
        from cartshelf import first_run
        self.assertTrue(first_run.is_new(self.ad / "CartShelf"))
        self.put(f"{OLD}/theme.json", b"{}")
        data_move.run()
        self.assertNotIn("warning", data_move.LAST)
        self.assertFalse(first_run.is_new(self.ad / "CartShelf"))

    def test_the_note_says_what_happened(self):
        self.put(f"{OLD}/state.json", b"{}")
        data_move.run()
        note = (self.ad / OLD / data_move.NOTE).read_text(encoding="utf-8")
        self.assertIn("changed nothing here except this note", note)
        self.assertEqual(data_move.MARKER, __import__("cartshelf.first_run", fromlist=["MOVED"]).MOVED)



class UntrustedLinks(unittest.TestCase):
    def test_said_once_as_information_not_as_damage(self):
        from cartshelf import safe_fs
        err = OSError(22, "The path cannot be traversed because it contains an untrusted mount point")
        err.winerror = safe_fs.UNTRUSTED_MOUNT
        with mock.patch.object(safe_fs, "_warned", set()), self.assertLogs("cartshelf.safe_fs", "INFO") as said:
            for k in range(5):
                safe_fs.warn(f"C:/Emulation/roms/s{k}/media/labels/.", err)
            safe_fs.warn("C:/x/bad/.", OSError(5, "Input/output error"))
        self.assertEqual([r.levelname for r in said.records], ["INFO", "WARNING"])
        self.assertIn("downloaded_media", said.records[0].getMessage())


class OtherFolders(Temp):
    def test_the_helper_and_rom_tools_move_their_own_once(self):
        from romtools import store as rt
        from scrapehelper import store as sh
        self.put(f"{OLD}Helper/settings.json", b'{"sgdb_key": "made-up"}')
        self.put(f"{OLD}ROMTools/settings.json", b'{"last": 1}')
        for mod, name in ((sh, "CartShelfHelper"), (rt, "CartShelfROMTools")):
            with mock.patch.object(mod, "_MOVED", []), mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": "", "ROMTOOLS_HOME": ""}):
                os.environ.pop("CARTSHELF_HELPER_HOME")
                os.environ.pop("ROMTOOLS_HOME")
                self.assertEqual(mod.home(), self.ad / name)
                self.assertEqual(mod.cache_dir(), self.base / "Local" / name / "cache")
        self.assertEqual(json.loads((self.ad / "CartShelfHelper" / "settings.json").read_text()), {"sgdb_key": "made-up"})
        self.assertTrue((self.ad / f"{OLD}Helper" / "settings.json").is_file())                   # (left as it was)

    def test_the_helper_reads_cartshelf_s_folder_moved_or_not(self):
        from scrapehelper import cards
        with mock.patch.dict(os.environ, {"CARTSHELF_PC_DATA": ""}):
            os.environ.pop("CARTSHELF_PC_DATA")
            self.assertEqual(cards.pc_data(), self.ad / "CartShelf")                             # (neither: a fresh install's)
            self.put(f"{OLD}/config.json", b"{}")
            self.assertEqual(cards.pc_data(), self.ad / OLD)                                     # CartShelf not started since
            (self.ad / "CartShelf").mkdir()
            self.assertEqual(cards.pc_data(), self.ad / "CartShelf")

    @unittest.skip("the private demo builder is not in this repository")
    def test_the_demo(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        self.addCleanup(sys.path.remove, sys.path[0])
        import demo_main
        self.put(f"{OLD}Demo/state.json", b"{}")
        with mock.patch.dict(os.environ, {"CARTSHELF_DEMO_DATA": ""}):
            os.environ.pop("CARTSHELF_DEMO_DATA")
            self.assertEqual(demo_main.data_dir(), self.ad / "CartShelfDemo")
        self.assertTrue((self.ad / "CartShelfDemo" / "state.json").is_file())


class Reg:
    """A made-up registry: {(key, name): value}."""
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self, values=None):
        self.values = dict(values or {})

    class _K:
        def __init__(self, key):
            self.key = key

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, root, key, *a):
        return self._K(key)

    CreateKey = OpenKey

    def QueryValueEx(self, k, name):
        if (k.key, name) not in self.values:
            raise FileNotFoundError(name)
        return self.values[(k.key, name)], 1

    def SetValueEx(self, k, name, _r, _t, value):
        self.values[(k.key, name)] = value

    def DeleteValue(self, k, name):
        if (k.key, name) not in self.values:
            raise FileNotFoundError(name)
        del self.values[(k.key, name)]


class StartWithWindows(unittest.TestCase):
    def test_the_old_value_moves_to_the_new_name(self):
        reg = Reg({(autostart.RUN_KEY, OLD): r'"C:\Old\RetroShelf.exe"'})
        self.assertTrue(autostart.is_on(reg))                                                    # (before the move it counts too)
        self.assertTrue(autostart.migrate(reg, exe=Path(r"C:\New\CartShelf.exe")))
        self.assertEqual(reg.values, {(autostart.RUN_KEY, "CartShelf"): r'"C:\New\CartShelf.exe"'})
        self.assertFalse(autostart.migrate(reg, exe=Path(r"C:\New\CartShelf.exe")))              # once
        self.assertTrue(autostart.is_on(reg))

    def test_off_stays_off_and_a_new_value_isn_t_overwritten(self):
        reg = Reg()
        self.assertFalse(autostart.migrate(reg, exe=Path("C:/x.exe")))
        self.assertEqual(reg.values, {})
        reg = Reg({(autostart.RUN_KEY, OLD): "old", (autostart.RUN_KEY, "CartShelf"): "mine"})
        autostart.migrate(reg, exe=Path("C:/x.exe"))
        self.assertEqual(reg.values, {(autostart.RUN_KEY, "CartShelf"): "mine"})

    def test_off_takes_both_away(self):
        reg = Reg({(autostart.RUN_KEY, OLD): "old", (autostart.RUN_KEY, "CartShelf"): "new"})
        autostart.set_on(False, reg)
        self.assertEqual(reg.values, {})

    def test_only_the_built_program_moves_it(self):
        src = Path(__file__).resolve().parent.parent.joinpath("main.py").read_text(encoding="utf-8")
        self.assertIn("if autostart.exe_path() is not None:", src)
        self.assertIsNone(autostart.exe_path())                                                 # (a test is a Python run)


class Kernel:
    def __init__(self, held=()):
        self.names, self.err, self.made = set(held), 0, []

    def ask(self):
        return self, lambda: self.err

    def CreateMutexW(self, _a, _b, name):
        self.err = 183 if name in self.names else 0
        self.names.add(name)
        self.made.append(name)
        return len(self.made)

    def OpenMutexW(self, _a, _b, name):
        if name in self.names:
            self.err = 0
            return 1
        self.err = 2
        return 0

    def CloseHandle(self, h):
        pass


class Mutex(unittest.TestCase):
    def tearDown(self):
        running._HELD.clear()
        running._SECOND[0] = False

    def test_both_names_held(self):
        k = Kernel()
        self.assertTrue(running.hold(k.ask()))
        self.assertEqual(sorted(k.made), sorted([running.NAME, running.OLD_NAME]))
        self.assertFalse(running.second())

    def test_a_retroshelf_from_before_the_rename_is_seen(self):
        k = Kernel(held=[running.OLD_NAME])
        self.assertTrue(running.is_running(k.ask()))
        running.hold(k.ask())
        self.assertTrue(running.second())
        self.assertFalse(running.is_running(Kernel().ask()))


class Backups(unittest.TestCase):
    def test_one_made_before_the_rename_is_restored(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / f"{OLD.lower()}-backup-x.zip"
            data = json.dumps({"favorites": []}).encode()
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("state.json", data)
                z.writestr(backup.OLD_MANIFEST, json.dumps({"app": OLD, "format": backup.FORMAT, "created": 1, "files": {
                    "state.json": {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}}}))
            manifest, files = backup._read(p)
            self.assertEqual((manifest["app"], list(files)), (OLD, ["state.json"]))

    def test_a_new_one_says_cartshelf(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "state.json").write_text("{}", encoding="utf-8")
            out = backup.make_backup(d, now=1_700_000_000)
            with zipfile.ZipFile(out) as z:
                self.assertEqual(json.loads(z.read(backup.MANIFEST))["app"], "CartShelf")
            self.assertTrue(Path(out).name.startswith("cartshelf-backup-"))


class Trash(unittest.TestCase):
    def test_the_old_trash_becomes_the_new_one(self):
        with tempfile.TemporaryDirectory() as root:
            old = Path(root) / romdelete.OLD_TRASH / "0001"
            old.mkdir(parents=True)
            (old / "manifest.json").write_text("{}", encoding="utf-8")
            d = romdelete._trash_dir(root)
            self.assertEqual(Path(d).name, romdelete.TRASH)
            self.assertTrue((Path(d) / "0001" / "manifest.json").is_file())
            self.assertFalse((Path(root) / romdelete.OLD_TRASH).exists())

    def test_a_file_in_either_is_in_the_trash_already(self):
        with tempfile.TemporaryDirectory() as root:
            for t in (romdelete.TRASH, romdelete.OLD_TRASH):
                f = Path(root) / t / "gba" / "A.gba"
                f.parent.mkdir(parents=True)
                f.write_bytes(b"x")
                with self.assertRaises(romdelete.Refused):
                    romdelete._checked(str(f), root)


class Settings(unittest.TestCase):
    def test_saved_picture_choices_from_before(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "config.json").write_text(json.dumps({"cart_art": OLD.lower(), "console_art": OLD.lower()}), encoding="utf-8")
            cfg = config.load_config(None, d)
            self.assertEqual((cfg.cart_art, cfg.console_art), ("cartshelf", "cartshelf"))


class DevKeys(unittest.TestCase):
    def test_scrambled_before_the_rename_still_read(self):
        from scrapehelper import devkeys
        old = [b ^ devkeys._OLD_MASK[i % len(devkeys._OLD_MASK)] for i, b in enumerate(b"made-up-id")]
        self.assertEqual(devkeys.unscramble(old), "made-up-id")
        self.assertEqual(devkeys.unscramble(devkeys.scramble("made-up-pw")), "made-up-pw")
        self.assertNotEqual(devkeys.scramble("x"), [ord("x") ^ devkeys._OLD_MASK[0]])


class AppIds(unittest.TestCase):
    def test_new_names(self):
        from cartshelf import app_icon
        self.assertEqual(app_icon.APP_ID, "CartShelf.PC")
        src = Path(__file__).resolve().parent.parent.joinpath("scrapehelper", "ui.py").read_text(encoding="utf-8")
        self.assertIn('APP_ID = "CartShelf.ScrapeHelper"', src)



class Handheld(unittest.TestCase):
    """The app side of the SP's move (the device scripts copy system/retroshelf to system/cartshelf once: 83f185a)."""

    def test_its_folder_and_files(self):
        import cartshelf
        from cartshelf import remote_cmd
        self.assertEqual(profiles.RG34XX_SP.data_dir, Path("/userdata/system/cartshelf"))
        self.assertEqual((remote_cmd.REQUEST, remote_cmd.RESULT), ("cartshelf_cmd", "cartshelf_cmd.result"))
        self.assertEqual(cartshelf.LOG_NAME, "cartshelf.log")
        src = Path(__file__).resolve().parent.parent.joinpath("cartshelf", "app.py").read_text(encoding="utf-8")
        self.assertIn('self.remote_dir / "cartshelf_launch"', src)
        main = Path(__file__).resolve().parent.parent.joinpath("main.py").read_text(encoding="utf-8")
        self.assertIn('single_instance(cfg.data_dir / "cartshelf.lock")', main)

    def test_the_brightness_mark_from_an_older_volume_key_script(self):
        from cartshelf import osd
        with tempfile.TemporaryDirectory() as d:
            new, old, up = Path(d) / "new", Path(d) / "old", Path(d) / "uptime"
            up.write_text("100.50 1.0", encoding="utf-8")
            old.write_text("10000", encoding="utf-8")
            with mock.patch.object(osd, "BRIGHTNESS_MARK", new), mock.patch.object(osd, "OLD_BRIGHTNESS_MARK", old):
                self.assertTrue(osd.brightness_marked(osd.BRIGHTNESS_MARK, up))             # only the old one: read
                new.write_text("1", encoding="utf-8")
                self.assertFalse(osd.brightness_marked(osd.BRIGHTNESS_MARK, up))            # the new one there: it counts
                self.assertEqual(osd.mark_kind(new.stat().st_mtime_ns, osd.BRIGHTNESS_MARK), "brightness")
                new.unlink()
                self.assertEqual(osd.mark_kind(old.stat().st_mtime_ns, osd.BRIGHTNESS_MARK), "brightness")

    def test_ports_hides_both_names(self):
        from cartshelf import library, systems
        ports = next(s for s in systems.SYSTEMS if s.id == "ports")
        for name in ("CartShelf.sh", "CartShelf Diagnostics.sh", OLD + ".sh", OLD + " Diagnostics.sh"):
            self.assertFalse(library._accepts(ports, Path(name)), name)
        self.assertTrue(library._accepts(ports, Path("Doom.sh")))

    @unittest.skip("the SP's dev tools are not in this repository")
    def test_the_dev_tools_look_in_both_places(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "dev"))
        self.addCleanup(sys.path.remove, sys.path[0])
        import log_digest
        import sp_status
        self.assertEqual(log_digest._tries("system/cartshelf/cartshelf.log"),
                         ["system/cartshelf/cartshelf.log", "system/cartshelf/retroshelf.log",
                          "system/retroshelf/cartshelf.log", "system/retroshelf/retroshelf.log"])
        self.assertEqual(log_digest._tries("roms/ports/soh/log.txt"), ["roms/ports/soh/log.txt"])
        with tempfile.TemporaryDirectory() as card:
            (Path(card) / "system" / "retroshelf").mkdir(parents=True)
            (Path(card) / "system" / "retroshelf" / "boot.log").write_text("a\nb\n", encoding="utf-8")
            lines, where = log_digest.read("boot.log", "card", card, 5)
            self.assertEqual(lines, ["a", "b"])
            self.assertIn("retroshelf", where)                                                 # (a card not moved yet)
        cmd = sp_status.REMOTE.format(n=5, data=sp_status.SP_DATA, old=sp_status.SP_OLD_DATA)
        self.assertIn("data=/userdata/system/cartshelf; [ -d \"$data\" ] || data=/userdata/system/" + OLD.lower(), cmd)
        self.assertIn("$data/cartshelf.log $data/" + OLD.lower() + ".log", cmd)


class Installer(unittest.TestCase):
    """installer/CartShelf-PC.iss follows the move: the uninstaller asks about both folders in one question, both Run values go."""

    def setUp(self):
        self.iss = Path(__file__).resolve().parent.parent.joinpath("installer", "CartShelf-PC.iss").read_text(encoding="utf-8")

    def test_both_settings_folders_one_question(self):
        body = self.iss[self.iss.index("procedure CurUninstallStepChanged"):]
        for name in ("CartShelf", OLD, "CartShelfHelper", OLD + "Helper"):
            self.assertIn(f"Base(False) + '\\{name}'", body)
        self.assertEqual(body.count("Asked('Remove CartShelf''s settings"), 1)
        self.assertIn("if I = 1 then Dir := OldDir;", body)
        for name in ("cartshelf.log", "cartshelf.lock", OLD.lower() + ".log"):
            self.assertIn(name, self.iss[self.iss.index("OwnFiles ="):self.iss.index("OwnCaches =")])

    def test_both_run_values(self):
        body = self.iss[self.iss.index("procedure CurUninstallStepChanged"):]
        for name in ("CartShelf", OLD):
            self.assertIn(f"CurrentVersion\\Run', '{name}');", body)
        move = self.iss[self.iss.index("procedure MoveAutostart"):self.iss.index("procedure CurStepChanged")]
        self.assertLess(move.index(f"'{OLD}', Value"), move.index("RegWriteStringValue"))
        self.assertIn("CurrentVersion\\Run', 'CartShelf',", move)


if __name__ == "__main__":
    unittest.main()
