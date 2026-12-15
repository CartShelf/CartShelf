"""Guard: every settings file CartShelf names is either in a backup (backup.FILES) or left out on purpose
(backup.LEFT_OUT, with the reason). A new data file fails here until someone decides which (2026-11-28)."""
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import backup  # noqa: E402

# a quoted file name ending in .json anywhere in the app's code (a quoted name in a comment counts too: naming it is cheap)
NAMED = re.compile(r"""["']([A-Za-z0-9_.-]+\.json)["']""")


def named_in_code() -> dict:
    found: dict = {}
    for path in sorted((ROOT / "cartshelf").rglob("*.py")):
        for name in NAMED.findall(path.read_text(encoding="utf-8")):
            found.setdefault(name, set()).add(path.relative_to(ROOT).as_posix())
    return found


class Covered(unittest.TestCase):
    def test_every_json_file_is_decided(self):
        undecided = {n: sorted(w) for n, w in named_in_code().items()
                     if n not in backup.FILES and n not in backup.LEFT_OUT}
        self.assertEqual(undecided, {}, "New data file(s): add each to backup.FILES (and NAMES) or to backup.LEFT_OUT "
                                        "with the reason")

    def test_no_file_is_both(self):
        self.assertEqual(sorted(set(backup.FILES) & set(backup.LEFT_OUT)), [])

    @unittest.skip("needs the Android files, not in this repository")
    def test_no_stale_entries(self):
        named = named_in_code()
        # backup.py's own lists don't count: something else must still use the name
        for name in (*backup.FILES, *backup.LEFT_OUT):
            self.assertTrue(named.get(name, set()) - {"cartshelf/backup.py"} or name in (backup.MANIFEST, backup.OLD_MANIFEST),
                            f"{name} is listed in backup.py but nothing else names it")

    def test_every_backed_up_file_has_words_and_no_reason_is_empty(self):
        self.assertEqual([n for n in backup.FILES if n not in backup.NAMES], [])
        self.assertEqual([n for n, why in backup.LEFT_OUT.items() if not why.strip()], [])
        self.assertLessEqual(set(backup.NEEDS_RESCAN), set(backup.FILES))

    def test_private_files_are_never_in(self):
        from cartshelf import safe_fs
        for name in safe_fs.NO_BACKUP:
            self.assertNotIn(name, backup.FILES)

    def test_no_setting_is_mistaken_for_a_secret(self):
        """A config key or a state field that looked like a secret would silently be missing from every backup."""
        from cartshelf import record
        from cartshelf import config, state
        keys = list(config._JSON_KEYS) + [f.name for f in record.fields(state.State)]
        self.assertEqual([k for k in keys if backup.SECRET.search(k)], [])


class NewFilesRoundTrip(unittest.TestCase):
    NEW = {"custom_shelves.json": {"shelves": [{"id": "programs", "name": "Programs", "programs": [
               {"id": "p1", "name": "Notepad", "target": "C:/Windows/notepad.exe", "picture": None}]}],
               "folders_done": True},
           "rom_folders.json": {"folders": ["D:/Games/ISOs"]},
           "not_sure.json": {"answers": {"d:/games/x.iso": {"size": 1, "time": 2, "is": "gc"}}},
           "found_emulators.json": {"chosen": {"DOLPHIN": "D:/x/Dolphin.exe"}, "asked": {}}}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.data.mkdir()
        for name, body in {**self.NEW, "state.json": {"favorites": []}}.items():
            (self.data / name).write_text(json.dumps(body), encoding="utf-8")
        (self.data / "known_games.json").write_text('{"keys": []}', encoding="utf-8")
        (self.data / "moonlight.json").write_text('{"host": "example"}', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_in_the_zip_and_back_again(self):
        zp = backup.make_backup(self.data)
        with zipfile.ZipFile(zp) as z:
            names = set(z.namelist())
        self.assertEqual(names, set(self.NEW) | {"state.json", backup.MANIFEST})
        for name in self.NEW:
            (self.data / name).unlink()
        res = backup.restore(zp, self.data, confirmed=True)
        for name, body in self.NEW.items():
            self.assertEqual(json.loads((self.data / name).read_text(encoding="utf-8")), body, name)
        self.assertEqual(set(res.changed), set(self.NEW))
        self.assertNotIn("Restart", res.summary)

    def test_only_what_differs_counts_as_changed(self):
        zp = backup.make_backup(self.data)
        (self.data / "state.json").write_text('{"favorites": ["a"]}', encoding="utf-8")
        res = backup.restore(zp, self.data, confirmed=True)
        self.assertEqual(res.changed, ["state.json"])

    def test_the_restored_files_are_read_by_their_owners(self):
        zp = backup.make_backup(self.data)
        fresh = Path(self.tmp.name) / "other"
        backup.restore(zp, fresh, confirmed=True)
        from cartshelf.pc import custom, rom_places
        self.assertEqual(custom.load(fresh)["shelves"][0]["programs"][0]["name"], "Notepad")
        self.assertEqual([p.as_posix() for p in rom_places.extra_folders(fresh)], ["D:/Games/ISOs"])
        self.assertEqual(rom_places.answers(fresh)["d:/games/x.iso"]["is"], "gc")

    def test_shared_lines_on_the_confirm_card(self):
        zp = backup.make_backup(self.data)
        (self.data / "rom_folders.json").write_text('{"folders": []}', encoding="utf-8")
        lines = {label: kind for label, _, kind in backup.confirm_view(backup.plan_restore(zp, self.data))["lines"]}
        self.assertEqual(lines["Game folders and your answers"], "replace")     # one of the two changed
        self.assertEqual(lines["Emulator choices"], "same")
        self.assertEqual(lines["Added programs"], "same")

    def test_the_longest_list_fits_above_the_note(self):
        labels = list(dict.fromkeys(backup.NAMES[n] for n in backup.FILES))
        pitch = min(28.0, backup.LINES_H / len(labels))
        last_top = 76 + int((len(labels) - 1) * pitch)
        self.assertLessEqual(last_top + 18, 296 - 30)                # card height 296, the note 30 above its foot
        self.assertGreaterEqual(pitch, 20)                           # still readable


class AfterRestoreOnThePC(unittest.TestCase):
    """The whole way on a PC App: after a restore the four files are in use with no restart and no press (owner,
    2026-11-28). This PC is kept out: no stores, no ES-DE, no dialog, nothing started."""

    def setUp(self):
        import os
        from unittest import mock
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        from cartshelf import config, pc
        from cartshelf.pc import custom, custom_menus, emulator_places, emulators, epic, epic_covers, icons, minecraft, riot, rom_places, steam
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for p in (mock.patch("subprocess.Popen", side_effect=AssertionError("started")),
                  mock.patch("os.startfile", create=True, side_effect=AssertionError("started")),
                  mock.patch.object(emulator_places, "Windows", side_effect=AssertionError("this PC")),
                  mock.patch.object(emulator_places, "find", lambda i: []),
                  mock.patch.object(emulators, "_registry", lambda *a: None), mock.patch("shutil.which", lambda n: None),
                  mock.patch.dict(os.environ, {"APPDATA": str(self.base / "ad"), "USERPROFILE": str(self.base / "home"),
                                               "ProgramFiles": str(self.base / "pf")}),
                  mock.patch.object(custom_menus, "pick_folder", side_effect=AssertionError("a dialog")),
                  mock.patch.object(pc, "esde_install", lambda: None),
                  mock.patch.object(pc, "installed_launchers", lambda: set()),
                  mock.patch.object(steam, "games", lambda: {}), mock.patch.object(epic, "games", lambda: {}),
                  mock.patch.object(minecraft, "games", lambda: {}), mock.patch.object(riot, "games", lambda: {}),
                  mock.patch.object(epic_covers, "configure", lambda cfg: None),
                  mock.patch.object(epic_covers, "with_covers", lambda f, d: f),
                  mock.patch.object(epic_covers, "poll", lambda *a: None),
                  mock.patch.object(icons, "refresh", lambda *a, **k: {}),
                  mock.patch.object(custom, "program_icon", lambda path: None)):
            p.start()
            self.addCleanup(p.stop)
        pc._TABLES.clear()
        self.addCleanup(pc._TABLES.clear)
        # a PC App changes things every later test would see: the draw scale (1.5), the extra systems and sources
        from cartshelf import library, scale, systems
        self.addCleanup(scale.set_scale, 1.0)
        for table in (systems.EXTRA,):
            kept = dict(table)
            self.addCleanup(lambda t=table, k=kept: (t.clear(), t.update(k)))
        for places in (library.EXTRA_MEDIA, library.EXTRA_GAMELISTS):
            self.addCleanup(places.__setitem__, slice(None), list(places))
        for holder in (pc._DATA, pc._CFG):
            self.addCleanup(holder.__setitem__, 0, holder[0])
        import pygame
        self.addCleanup(pygame.quit)
        from cartshelf import menus
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        (self.base / "roms" / "nes").mkdir(parents=True)
        (self.base / "roms" / "nes" / "A.nes").write_bytes(b"x")
        from cartshelf.app import App
        self.app = App(config.load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True,
                                          windowed=True, profile="pc"), headless=True)
        self.pc = pc

    def finish_scan(self):
        import time
        end = time.monotonic() + 20
        while self.app.scanning is not None and time.monotonic() < end:
            time.sleep(0.02)
            self.app._finish_scan(time.monotonic() + 60)
        self.assertIsNone(self.app.scanning, "the rescan didn't finish")
        from cartshelf.pc import scan_report
        scan_report.settle()

    def titles(self):
        return {g.title for g in self.app.all_games()}

    def make_zip(self):
        source = self.base / "source"
        source.mkdir()
        more = self.base / "more"
        (more / "snes").mkdir(parents=True)
        (more / "snes" / "Extra.sfc").write_bytes(b"x" * 64)
        said_file = self.base / "more" / "Odd Folder Of Mine" / "Mystery.bin"
        said_file.parent.mkdir()
        said_file.write_bytes(b"x" * 64)
        program = self.base / "Editor.exe"
        program.write_bytes(b"MZ")
        st = said_file.stat()
        from cartshelf.pc import rom_places
        files = {"custom_shelves.json": {"folders_done": True, "shelves": [{"id": "programs", "name": "Programs",
                     "programs": [{"id": "p1", "name": "My Editor", "target": str(program), "picture": None}]}]},
                 "rom_folders.json": {"folders": [str(more)]},
                 "not_sure.json": {"answers": {rom_places._norm(said_file): {"size": st.st_size, "time": st.st_mtime,
                                                                           "is": "megadrive"}}},
                 "found_emulators.json": {"chosen": {"DOLPHIN": str(self.base / "Dolphin.exe")}}}
        for name, body in files.items():
            (source / name).write_text(json.dumps(body), encoding="utf-8")
        return backup.make_backup(source, dest=self.base / "b.zip")

    def test_all_four_are_in_use_without_a_restart(self):
        self.assertEqual(self.titles(), {"A"})
        table, _ = self.pc.emulator_table(self.app.cfg)                 # now kept in memory
        self.assertNotIn(str(self.base / "Dolphin.exe"), table.find.get("DOLPHIN", []))
        zp = self.make_zip()
        res = backup.restore(zp, self.app.cfg.data_dir, confirmed=True)
        self.app.reload_settings()
        backup.after_restore(self.app, res)
        self.finish_scan()
        self.assertEqual(self.titles(), {"A", "My Editor",              # added programs
                                         "Extra",                      # the extra game folder
                                         "Mystery"})                   # the answer about an unclear file
        table, _ = self.pc.emulator_table(self.app.cfg)
        self.assertEqual(table.find["DOLPHIN"][0], str(self.base / "Dolphin.exe"))       # the chosen emulator

    def test_a_scan_under_way_is_replaced_by_one_that_sees_the_files(self):
        zp = self.make_zip()
        self.app.rescan_now()
        old = self.app.scanning
        res = backup.restore(zp, self.app.cfg.data_dir, confirmed=True)
        self.app.reload_settings()
        backup.after_restore(self.app, res)
        self.assertIsNot(self.app.scanning, old)
        self.finish_scan()
        self.assertIn("My Editor", self.titles())

    def test_nothing_to_reload_means_no_rescan(self):
        from unittest import mock
        with mock.patch.object(self.app, "rescan_now") as rescan:
            backup.after_restore(self.app, backup.Result(changed=["state.json", "theme.json"]))
            rescan.assert_not_called()
            self.app.build = "lite"
            backup.after_restore(self.app, backup.Result(changed=["rom_folders.json"]))
            rescan.assert_not_called()

    def test_restored_controller_set_ups_are_loaded_not_saved_over(self):
        (self.app.cfg.data_dir / "pads.json").write_text(
            json.dumps({"pads": {"abc": {"name": "Pad", "map": {"b0": "a"}}}, "quiet": ["zzz"]}), encoding="utf-8")
        backup.after_restore(self.app, backup.Result(changed=["pads.json"]))
        self.assertEqual(self.app.pads.quiet, ["zzz"])
        self.assertIs(self.app.input.pads, self.app.pads)


if __name__ == "__main__":
    unittest.main()
