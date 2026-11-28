"""Settings files that can't be read or written, drives that are gone (2026-11-23): nothing is lost, nothing ends CartShelf, the person is told."""
import errno
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import backup, config, desk, folders, launcher, moonlight, newgames, pc, rom_setup, safe_fs  # noqa: E402
from cartshelf.pc import pads, steam  # noqa: E402
from cartshelf.scraper import Accounts  # noqa: E402
from cartshelf.state import State  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

LOCKED = -2144272384          # Windows: a drive BitLocker has locked; Path.exists / is_dir raise it


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for x in (safe_fs._lost, safe_fs._blocked, safe_fs._damaged, safe_fs._failing):
            x.clear()
            self.addCleanup(x.clear)
        safe_fs.SAYS.clear()
        self.addCleanup(safe_fs.SAYS.clear)
        safe_fs.TELL[0] = False
        self.naps, main, sleep = [], threading.current_thread(), time.sleep
        p = mock.patch("time.sleep", lambda s: self.naps.append(s) if threading.current_thread() is main else sleep(s))     # other tests' threads
        p.start()
        self.addCleanup(p.stop)

    def put(self, name, data) -> Path:
        path = self.data / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def saved(self, name):
        return json.loads((self.data / name).read_text(encoding="utf-8"))

    def cfg(self, **kw):
        c = config.load_config(str(self.data / "roms"), str(self.data), dry_run=True)
        for k, v in kw.items():
            setattr(c, k, v)
        return c

    def unreadable(self, name, times=None, error=PermissionError):
        """Reading `name` fails (the first `times` times)."""
        real, left = Path.read_text, [times]

        def read(path, *a, **k):
            if path.name == name and (left[0] is None or left[0] > 0):
                if left[0] is not None:
                    left[0] -= 1
                raise error(errno.EACCES if error is PermissionError else errno.EIO, "held")
            return real(path, *a, **k)
        return mock.patch.object(Path, "read_text", read)

    def copies(self, name):
        return safe_fs.copies(self.data / name)


class HeldForAMoment(Base):
    """Windows: another program has the file for an instant while we read."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(safe_fs, "READS", 8)
        p.start()
        self.addCleanup(p.stop)

    def test_settings_stay_when_one_is_changed(self):
        cfg = self.cfg()
        self.put("config.json", {"show_hints": False, "games_zoom": "large"})
        with self.unreadable("config.json", 3):
            config.save_setting(cfg, "clock_24h", True)
        self.assertEqual(self.saved("config.json"), {"show_hints": False, "games_zoom": "large", "clock_24h": True})
        self.assertEqual(safe_fs.SAYS, [])

    def test_the_rom_folder(self):
        self.put("config.json", {"show_hints": False})
        with self.unreadable("config.json", 3):
            rom_setup.save_roms_dir(self.cfg(), self.data / "other")
        self.assertEqual(self.saved("config.json"), {"show_hints": False, "roms_dir": str(self.data / "other")})

    def test_favourites_and_look_are_there(self):
        self.put("state.json", {"favorites": ["gba:A.gba"]})
        self.put("theme.json", {"bar_sat": 61})
        with self.unreadable("state.json", 2), self.unreadable("theme.json", 2):
            state, theme = State.load(self.data / "state.json"), Theme.load(self.data / "theme.json")
        self.assertEqual((state.favorites, theme.bar_sat), (["gba:A.gba"], 61))

    def test_folders_accounts_streaming(self):
        self.put("folders.json", {"version": 1, "folders": [{"id": "f1", "name": "Mine", "games": ["a"]}]})
        self.put("accounts.json", {"ss_user": "me", "ra_user": "you", "ra_key": "made-up"})
        self.put("moonlight.json", {"host": "192.168.1.5", "paired": True})
        with self.unreadable("folders.json", 2):
            folders.new(self.data, "Other", None, [])
        self.assertEqual([f["name"] for f in self.saved("folders.json")["folders"]], ["Mine", "Other"])
        acc = Accounts.load(self.data / "accounts.json")
        with self.unreadable("accounts.json", 2):
            acc.save()
        self.assertEqual(self.saved("accounts.json")["ra_key"], "made-up")
        with self.unreadable("moonlight.json", 2):
            moonlight.update(self.data, bitrate=20000)
        self.assertEqual((self.saved("moonlight.json")["host"], self.saved("moonlight.json")["paired"]), ("192.168.1.5", True))

    def test_the_wait_is_short_and_only_on_windows(self):
        self.put("state.json", {})
        with self.unreadable("state.json"):
            State.load(self.data / "state.json")
        self.assertLessEqual(sum(self.naps), 0.2)
        self.naps.clear()
        with mock.patch.object(safe_fs, "READS", 1), self.unreadable("state.json"):
            State.load(self.data / "state.json")
        self.assertEqual(self.naps, [])


class StaysUnreadable(Base):
    """Nothing is ever written over a file that couldn't be read."""

    def test_state_theme_stickers_pads(self):
        files = {"state.json": {"favorites": ["gba:A.gba"]}, "theme.json": {"bar_sat": 61}, "pads.json": {"pads": {}, "quiet": ["g"]},
                 "desk.json": {"version": 1, "stickers": []}}
        for error in (PermissionError, OSError):
            for name, data in files.items():
                with self.subTest(name=name, error=error):
                    safe_fs._lost.clear()
                    safe_fs.SAYS.clear()
                    safe_fs._failing.clear()
                    path = self.put(name, data)
                    before = path.read_bytes()
                    with self.unreadable(name, error=error):
                        if name == "desk.json":
                            thing = desk.load(path)
                        else:
                            thing = pads.Pads(self.data) if name == "pads.json" else {"state.json": State, "theme.json": Theme}[name].load(path)
                    self.assertEqual(len(safe_fs.SAYS), 2)
                    self.assertTrue(safe_fs.SAYS[0].startswith("Can't read: "))
                    self.assertIn("Restart to try again", safe_fs.SAYS[1])
                    self.assertIn("Backup & restore", safe_fs.SAYS[1])
                    safe_fs.TELL[0] = False
                    # readable again, but what is in memory isn't what it holds: still not written over
                    desk.save(path, []) if name == "desk.json" else thing.save()
                    self.assertEqual(path.read_bytes(), before)
                    self.assertTrue(safe_fs.tell_once())
                    self.assertEqual(self.copies(name), [])

    def test_read_again_is_saved_again(self):
        path = self.put("state.json", {"favorites": ["a"]})
        with self.unreadable("state.json"):
            State.load(path)
        state = State.load(path)                   # a restart, or reload_settings after a restore
        state.favorites.append("b")
        state.save()
        self.assertEqual(self.saved("state.json")["favorites"], ["a", "b"])

    def test_settings_folders_accounts(self):
        cfg = self.cfg()
        for name, data, change in (
                ("config.json", {"show_hints": False}, lambda: config.save_setting(cfg, "clock_24h", True)),
                ("folders.json", {"version": 1, "folders": [{"id": "f1", "name": "Mine", "games": ["a"]}]}, lambda: folders.new(self.data, "B", None, [])),
                ("accounts.json", {"ra_user": "x", "ra_key": "made-up"}, lambda: Accounts(path=self.data / "accounts.json").save()),
                ("moonlight.json", {"host": "192.168.1.5"}, lambda: moonlight.update(self.data, bitrate=1)),
                ("known_games.json", {"version": 1, "keys": ["a"]}, lambda: newgames.update(self.data, ["b"]))):
            with self.subTest(name):
                before = self.put(name, data).read_bytes()
                with self.unreadable(name):
                    change()
                self.assertEqual((self.data / name).read_bytes(), before)
        self.assertTrue(cfg.clock_24h)             # for this run
        config.save_setting(cfg, "clock_24h", True)       # readable again: all of it
        self.assertEqual(self.saved("config.json"), {"show_hints": False, "clock_24h": True})

    def test_accounts_unreadable_at_the_start_readable_at_the_save(self):
        path = self.put("accounts.json", {"ss_user": "me", "ra_key": "made-up"})
        before = path.read_bytes()
        with self.unreadable("accounts.json"):
            acc = Accounts.load(path)
        acc.save()
        self.assertEqual(path.read_bytes(), before)

    def test_the_rom_folder_says_so(self):
        self.put("config.json", {"show_hints": False})
        app = SimpleNamespace(cfg=self.cfg(), said=[], rescan_now=mock.Mock(), menu=None)
        app.notify = lambda text, *a: app.said.append(text)
        with self.unreadable("config.json"):
            rom_setup.use_folder(app, self.data / "other")
        self.assertIn("Couldn't save", app.said[0])
        self.assertFalse(app.rescan_now.called)

    def test_a_restore_puts_the_backup_in_place(self):
        path = self.put("state.json", {"favorites": ["a"]})
        zp = backup.make_backup(self.data)
        self.put("state.json", {"favorites": ["b"]})
        with self.unreadable("state.json"):
            State.load(path)
        backup.restore(zp, self.data, confirmed=True)
        self.assertEqual(self.saved("state.json")["favorites"], ["a"])


class Stickers(Base):
    def test_said_once(self):
        path = self.put("desk.json", {"version": 1, "stickers": []})
        with self.unreadable("desk.json"):
            desk.refresh(path)
            desk.load(path)
            desk.load_upright(path)
        self.assertEqual([x for x in safe_fs.SAYS if ": " in x], ["Can't read: desk stickers"])
        before = path.read_bytes()
        desk.save(path, [])
        self.assertEqual(path.read_bytes(), before)

    def test_a_copy_that_cant_be_read_stops_nothing(self):
        path = self.put("desk.json", {"version": 1, "stickers": [], "more": {"upright": []}})
        copy = self.put("desk_more.json", {"upright": []})
        before = copy.read_bytes()
        with self.unreadable("desk_more.json"):
            desk.refresh(path)
            desk.load(path)
            desk.save(path, [], upright=[])
        self.assertFalse(safe_fs.tell_once())
        self.assertIn("more", self.saved("desk.json"))
        self.assertEqual(copy.read_bytes(), before)


class LeftToThePerson(Base):
    """emulators.json and the user's own shelves are edited by hand too: a broken one is never touched."""

    def test_a_games_emulator(self):
        game = SimpleNamespace(key="gba:A.gba")
        for bad in ("{broken", '{"games": ["x"]}', "[]"):
            with self.subTest(bad), mock.patch.object(pc, "emulator_table"):
                path = self.put("emulators.json", bad)
                safe_fs._failing.clear()
                pc.set_game_emulator(self.cfg(), game, "B")
                self.assertEqual(path.read_text(encoding="utf-8"), bad)
                self.assertTrue(safe_fs.tell_once())
                self.assertEqual(pc.game_emulator(self.cfg(), game), "")
        self.put("emulators.json", {"systems": {"gba": "A"}})
        with mock.patch.object(safe_fs, "READS", 8), mock.patch.object(pc, "emulator_table"), self.unreadable("emulators.json", 3):
            pc.set_game_emulator(self.cfg(), game, "B")
        self.assertEqual(self.saved("emulators.json"), {"systems": {"gba": "A"}, "games": {"gba:A.gba": "B"}})

    def test_own_shelves(self):
        from cartshelf.pc import custom
        for bad in ("[]", "{broken"):
            path = custom.path_for(self.data)
            path.write_text(bad, encoding="utf-8")
            data = custom.load(self.data)
            self.assertTrue(data["broken"])
            with self.assertRaises(ValueError):
                custom.save(self.data, data)
            self.assertEqual(path.read_text(encoding="utf-8"), bad)


class Damaged(Base):
    def test_a_copy_first_then_new_ones(self):
        for name, make in (("state.json", State.load), ("theme.json", Theme.load)):
            for bad in ('{"favorites": ["gba', "[1, 2]", "\x00\x00"):
                with self.subTest(name=name, bad=bad):
                    shutil.rmtree(self.data / safe_fs.UNREADABLE, ignore_errors=True)
                    path = self.put(name, bad)
                    thing = make(path)
                    self.assertEqual(path.read_text(encoding="utf-8"), bad)        # only reading changes nothing
                    thing.save()
                    self.assertIsInstance(self.saved(name), dict)
                    self.assertEqual([c.read_text(encoding="utf-8") for c in self.copies(name)], [bad])
                    self.assertTrue(any(x.startswith("Damaged: ") for x in safe_fs.SAYS))
                    safe_fs.SAYS.clear()

    def test_settings(self):
        cfg = self.cfg()
        self.put("config.json", "{broken")
        config.save_setting(cfg, "clock_24h", True)
        self.assertEqual(self.saved("config.json"), {"clock_24h": True})
        self.assertEqual([c.read_text(encoding="utf-8") for c in self.copies("config.json")], ["{broken"])

    def test_at_most_three_copies_the_newest(self):
        for n in range(5):
            path = self.put("state.json", f"{{broken {n}")
            with mock.patch("time.strftime", return_value=f"20261123-00000{n}"):
                State.load(path).save()
        self.assertEqual([c.read_text(encoding="utf-8") for c in self.copies("state.json")], ["{broken 2", "{broken 3", "{broken 4"])

    def test_no_copy_no_save(self):
        path = self.put("state.json", "{broken")
        state = State.load(path)
        with mock.patch("shutil.copyfile", side_effect=OSError(errno.ENOSPC, "full")):
            state.save()
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")
        self.assertTrue(safe_fs.tell_once())

    def test_an_empty_file_needs_no_copy(self):
        State.load(self.put("state.json", "")).save()
        self.assertEqual(self.copies("state.json"), [])
        self.assertIn("favorites", self.saved("state.json"))

    def test_never_in_a_backup(self):
        import zipfile
        State.load(self.put("state.json", "{broken")).save()
        self.assertEqual(len(self.copies("state.json")), 1)
        with zipfile.ZipFile(backup.make_backup(self.data)) as z:
            self.assertFalse([n for n in z.namelist() if "unreadable" in n])

    def test_log_ins_never_get_a_copy(self):
        """No name for them that .gitignore, push_check and the builders don't know."""
        bad = '{"ss_user": "me", "ra_key": "made-up", broken'
        path = self.put("accounts.json", bad)
        acc = Accounts.load(path)
        acc.save()
        self.assertEqual([p.name for p in self.data.rglob("*") if p.is_file() and "made-up" in p.read_text(encoding="utf-8", errors="replace")],
                         ["accounts.json"])
        self.assertEqual(path.read_text(encoding="utf-8"), bad)               # left as it is
        self.assertFalse((self.data / safe_fs.UNREADABLE).exists())
        self.assertTrue(safe_fs.tell_once())
        self.assertEqual(safe_fs.SAYS, ["Damaged: accounts", safe_fs.SIGN_OUT])

    def test_a_failed_save_leaves_no_log_ins_behind(self):
        path = self.put("accounts.json", {"ss_user": "me"})
        acc = Accounts.load(path)
        acc.ss_password = "made-up"
        with mock.patch("os.replace", side_effect=PermissionError(errno.EACCES, "sharing violation")):
            acc.save()
        safe_fs._lost.add(str(path))
        acc.save()
        self.assertEqual([p.name for p in self.data.rglob("*") if p.is_file()], ["accounts.json"])

    def test_a_retroachievements_key_that_cant_be_saved_ends_nothing(self):
        from cartshelf import ra_menus, ra_progress
        path = self.data / "accounts.json"
        app = SimpleNamespace()
        with mock.patch.object(ra_menus, "accounts_path", return_value=path), mock.patch.object(ra_menus, "controller") as ctl, \
                mock.patch.object(ra_menus, "start") as start, mock.patch.object(ra_menus, "_key", return_value=""):
            for bad in ("{broken", "[]"):
                path.write_text(bad, encoding="utf-8")
                for item in (ra_menus._key_item(app, []), ra_menus._user_item(app, [])):
                    safe_fs._failing.clear()
                    item.set("made-up")
                    self.assertTrue(safe_fs.tell_once())
                    self.assertEqual(path.read_text(encoding="utf-8"), bad)
            safe_fs.forget(path)
            self.put("accounts.json", {"ss_user": "me", "ra_user": "you"})
            safe_fs._failing.clear()
            with mock.patch("os.replace", side_effect=PermissionError(errno.EACCES, "sharing violation")):
                ra_menus._key_item(app, []).set("made-up")
            self.assertTrue(safe_fs.tell_once())
            self.assertEqual([p.name for p in self.data.rglob("*") if p.is_file()], ["accounts.json"])
            self.assertFalse(start.called or ctl.called)
            # a user name that couldn't be read a moment before isn't lost
            with mock.patch.object(ra_progress, "load_credentials", return_value=("", "")):
                ra_menus._key_item(app, []).set("made-up")
            self.assertEqual(self.saved("accounts.json"), {"ss_user": "me", "ra_user": "you", "ra_key": "made-up"})
            self.assertTrue(start.called)

    def test_signing_out_starts_a_new_accounts_file(self):
        from cartshelf.app import App
        path = self.put("accounts.json", "{broken")
        app = SimpleNamespace(accounts=Accounts.load(path), notify=mock.Mock(), menu=None)
        safe_fs.SAYS.clear()
        App.sign_out(app)
        self.assertEqual(self.saved("accounts.json")["ss_user"], "")
        self.assertEqual(safe_fs.SAYS, [])
        app.notify.assert_called_once_with("Accounts forgotten")
        app.notify.reset_mock()
        Accounts.load(path).save()                                       # and from now on as ever
        self.assertFalse(safe_fs.tell_once())
        self.assertFalse((self.data / safe_fs.UNREADABLE).exists())
        # one that can't be READ stays, also then
        before = self.put("accounts.json", {"ra_key": "made-up"}).read_bytes()
        with self.unreadable("accounts.json"):
            app.accounts = Accounts.load(path)
            App.sign_out(app)
        self.assertEqual(path.read_bytes(), before)
        app.notify.assert_not_called()                                   # never "forgotten" when it wasn't
        self.assertTrue(safe_fs.tell_once())

    def test_signing_out_of_a_damaged_file_that_cant_be_written(self):
        from cartshelf.app import App
        path = self.put("accounts.json", "{broken")
        app = SimpleNamespace(accounts=Accounts.load(path), notify=mock.Mock(), menu=None)
        with mock.patch("os.replace", side_effect=PermissionError(errno.EACCES, "sharing violation")):
            App.sign_out(app)
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")
        app.notify.assert_not_called()
        self.assertTrue(safe_fs.tell_once())

    def test_signing_out_keeps_retroachievements(self):
        from cartshelf.app import App
        path = self.put("accounts.json", {"ss_user": "me", "ra_key": "made-up"})
        App.sign_out(SimpleNamespace(accounts=Accounts.load(path), notify=mock.Mock(), menu=None))
        self.assertEqual((self.saved("accounts.json")["ra_key"], self.saved("accounts.json")["ss_user"]), ("made-up", ""))

    def test_a_place_that_refuses_the_mode_still_gets_one_copy(self):
        path = self.put("state.json", "{broken")
        with mock.patch("shutil.copymode", side_effect=PermissionError(1, "refused")):
            state = State.load(path)
            state.save()
            state.save()
        self.assertEqual(len(self.copies("state.json")), 1)
        self.assertIn("favorites", self.saved("state.json"))

    def test_half_a_copy_is_none(self):
        path = self.put("state.json", "{broken")

        def half(a, b):
            Path(b).write_bytes(b"{")
            raise OSError(errno.ENOSPC, "full")
        with mock.patch("shutil.copyfile", half):
            State.load(path).save()
        self.assertEqual(self.copies("state.json"), [])
        self.assertEqual(safe_fs.listdir(self.data / safe_fs.UNREADABLE), [])
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")

    def test_copies_of_others_stay(self):
        self.put("theme.json", "{broken theme")
        with mock.patch("time.strftime", return_value="20261123-000000"):
            Theme.load(self.data / "theme.json").save()
        for n in range(4):
            path = self.put("state.json", f"{{broken {n}")
            with mock.patch("time.strftime", return_value=f"20261123-00000{n}"):
                State.load(path).save()
        self.assertEqual(len(self.copies("state.json")), 3)
        self.assertEqual(len(self.copies("theme.json")), 1)

    def test_the_old_file_is_there_until_the_new_one_is(self):
        path = self.put("state.json", "{broken")
        state, real, seen = State.load(path), os.replace, []
        with mock.patch("os.replace", side_effect=lambda a, b: (seen.append(Path(b).exists()), real(a, b))[1]):
            state.save()
        self.assertEqual(seen, [True])


class CantBeWritten(Base):
    """Disk full, or another program never lets go: no setting ends CartShelf, the person is told, the old file stays."""

    def changes(self):
        cfg = self.cfg()
        game = SimpleNamespace(key="gba:A.gba")
        return (("config.json", {"show_hints": False}, lambda: config.save_setting(cfg, "clock_24h", True)),
                ("folders.json", {"version": 1, "folders": []}, lambda: folders.new(self.data, "B", None, [])),
                ("accounts.json", {"ra_key": "made-up"}, lambda: Accounts(path=self.data / "accounts.json").save()),
                ("moonlight.json", {"host": ""}, lambda: moonlight.update(self.data, bitrate=1)),
                ("emulators.json", {"games": {}}, lambda: pc.set_game_emulator(cfg, game, "Some emulator")))

    def check(self, *patches):
        for name, data, change in self.changes():
            with self.subTest(name):
                before = self.put(name, data).read_bytes()
                safe_fs.TELL[0] = False
                with mock.patch.object(pc, "emulator_table"):
                    for p in patches:
                        p.start()
                    try:
                        change()
                    finally:
                        for p in patches:
                            p.stop()
                self.assertEqual((self.data / name).read_bytes(), before)
                self.assertTrue(safe_fs.tell_once())

    def test_disk_full(self):
        self.check(mock.patch.object(Path, "write_text", side_effect=OSError(errno.ENOSPC, "no space left")))

    def test_held_by_another_program(self):
        self.check(mock.patch("os.replace", side_effect=PermissionError(errno.EACCES, "sharing violation")))


class DriveGone(Base):
    """Errors Python doesn't turn into "not there" (a locked drive, a share that dropped, an I/O error)."""

    def gone(self):
        real = Path.stat
        error = OSError(errno.EINVAL, "locked")
        error.winerror = LOCKED

        def stat(path, *a, **k):
            if "gone" in path.parts:
                raise error
            return real(path, *a, **k)
        return mock.patch.object(Path, "stat", stat)

    def test_start(self):
        cfg = self.cfg(roms_dir=Path("gone") / "roms")
        with self.gone():
            self.assertEqual(len(pc.start_notices(cfg)), 1)
            self.assertFalse(safe_fs.exists(Path("gone") / "x"))

    def test_start_with_es_de(self):
        from cartshelf import library
        inst = SimpleNamespace(data=self.data / "esde")
        was = list(library.EXTRA_MEDIA), list(library.EXTRA_GAMELISTS)
        self.addCleanup(lambda: (library.EXTRA_MEDIA.__setitem__(slice(None), was[0]), library.EXTRA_GAMELISTS.__setitem__(slice(None), was[1])))
        from cartshelf.pc import epic_covers, esde, icons, steam_trailers
        with self.gone(), mock.patch.object(pc, "esde_install", return_value=inst), mock.patch.object(icons, "refresh"), \
                mock.patch.object(epic_covers, "configure"), mock.patch.object(steam_trailers, "configure"), mock.patch.object(pc, "_DATA", [None]), \
                mock.patch.object(esde, "folders", return_value=(Path("gone") / "roms", Path("gone") / "media")):
            pc.setup(self.cfg())
        self.assertEqual(library.EXTRA_MEDIA, [])

    def test_a_game_on_it(self):
        game = SimpleNamespace(title="A", path=Path("gone") / "A.gba", system=SimpleNamespace(id="gba"), key="gba:A.gba")
        with self.gone():
            self.assertEqual(pc.rom_command(self.cfg(), game)[0], launcher.NO_EMULATOR)
            link = SimpleNamespace(title="B", uri="C:/gone/b.exe", system=SimpleNamespace(id="mine"))
            with mock.patch.object(safe_fs, "warn"):
                self.assertEqual(launcher.plan(self.cfg(), link)[0], launcher.NO_EMULATOR)

    def test_a_steam_library_on_it(self):
        root = self.data / "steam"
        (root / "steamapps").mkdir(parents=True)
        (root / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n "0"\n {\n  "path" "gone/lib"\n }\n}\n', encoding="utf-8")
        with self.gone():
            self.assertEqual(steam.library_paths(root), [root])

    def test_a_typed_folder_on_it(self):
        done = []
        app = SimpleNamespace(cfg=self.cfg(), said=[], open_keyboard=lambda title, value, then: done.append(then))
        app.notify = lambda text, *a: app.said.append(text)
        rom_setup.type_folder(app)
        with self.gone():
            done[0]("gone/roms")
        self.assertIn("not found", app.said[0])


class Told(Base):
    def test_not_what_another_folder_had(self):
        """test_motion found it: a message left by another App in this process kept a toast up, so the carts were never at rest."""
        State.load(self.put("state.json", "{broken"))
        self.assertEqual(len(safe_fs.SAYS), 2)
        safe_fs.only_for(self.data)
        self.assertEqual(len(safe_fs.SAYS), 2)
        safe_fs.only_for(self.data / "other", None)
        self.assertEqual(safe_fs.SAYS, [])

    def test_on_the_screen_one_after_another(self):
        from cartshelf.app import App
        self.addCleanup(pygame.quit)
        (self.data / "roms" / "gba").mkdir(parents=True)
        (self.data / "roms" / "gba" / "A.gba").write_bytes(b"x")
        for name in ("state.json", "theme.json"):
            self.put(name, "{broken")
        app = App(config.load_config(str(self.data / "roms"), str(self.data), dry_run=True, profile="rg34xx-sp"), headless=True)
        app.toast = None
        said = []
        with mock.patch.object(app, "notify", lambda text, s=2: (said.append(text), setattr(app, "toast", (text, app.t + s)))):
            app.update(0.01, 1.0)
            app.update(0.01, 1.1)
            self.assertEqual(len(said), 1)
            for _ in range(5):
                app.toast = None
                app.update(0.01, 1.2)
        self.assertEqual([x for x in said if ": " in x], ["Damaged: favourites and play time", "Damaged: look and colours"][::1 if "fav" in said[0] else -1])
        self.assertEqual(len(said), 3)                                     # what helps: once, last
        self.assertIn("Backup & restore", said[-1])

    def test_every_message_fits_its_line(self):
        from cartshelf import ui
        from cartshelf.app import App
        self.addCleanup(pygame.quit)
        (self.data / "roms" / "gba").mkdir(parents=True)
        (self.data / "roms" / "gba" / "A.gba").write_bytes(b"x")
        app = App(config.load_config(str(self.data / "roms"), str(self.data), dry_run=True, profile="rg34xx-sp"), headless=True)
        for words in (safe_fs.CANT_READ, safe_fs.DAMAGED):
            for name in safe_fs.NAMES:
                safe_fs._say(self.data / name, set(), words)
        self.assertIn(safe_fs.SIGN_OUT, safe_fs.SAYS)
        with mock.patch.object(ui, "ellipsize", wraps=ui.ellipsize) as cut:
            for words in safe_fs.SAYS:
                app.renderer._toast_card(words)
                text, f, room = cut.call_args.args
                self.assertLessEqual(f.size(text)[0], room, words)

    def test_no_backup_row_for_what_is_in_no_backup(self):
        self.assertFalse(set(safe_fs.NO_BACKUP) & set(backup.FILES))
        self.assertEqual(set(safe_fs.NAMES) - set(safe_fs.NO_BACKUP), set(backup.FILES) - {"emulators.json"})


if __name__ == "__main__":
    unittest.main()
