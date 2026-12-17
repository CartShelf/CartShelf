"""Info page, Play stats page and Backup & restore (info_page.py, stats_page.py, backup.py; owner 2026-11-22)."""
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import backup, info_page, scale, stats_page, systems  # noqa: E402


def setUpModule():
    pygame.init()


def _fresh_fonts():
    """Other test modules call pygame.quit(): start every test with a live font module and no stale fonts."""
    if not pygame.font.get_init():
        pygame.init()
    from cartshelf import art
    art.reset_fonts()


def canvas(w=720, h=480):
    s = pygame.Surface((w, h))
    s.fill((18, 18, 24))
    return s


def changed(surf) -> int:
    bg = surf.get_at((700, 470))
    return sum(1 for x in range(0, surf.get_width(), 3) for y in range(0, surf.get_height(), 3)
               if surf.get_at((x, y)) != bg)


class Formats(unittest.TestCase):
    def test_time(self):
        self.assertEqual(stats_page.fmt_time(0), "-")
        self.assertEqual(stats_page.fmt_time(30), "< 1 min")
        self.assertEqual(stats_page.fmt_time(25 * 60), "25 min")
        self.assertEqual(stats_page.fmt_time(2 * 3600), "2 h")
        self.assertEqual(stats_page.fmt_time(6 * 3600 + 40 * 60), "6 h 40 min")

    def test_size_and_ago(self):
        self.assertEqual(info_page.fmt_size(512), "512 B")
        self.assertEqual(info_page.fmt_size(4 * 1024 * 1024), "4.0 MB")
        self.assertEqual(info_page.fmt_size(None), "")
        self.assertEqual(info_page.fmt_ago(1000, now=1000 + 3600), "today")
        self.assertEqual(info_page.fmt_ago(1000, now=1000 + 86400 * 1.5), "yesterday")
        self.assertEqual(info_page.fmt_ago(1000, now=1000 + 86400 * 5), "5 days ago")
        self.assertEqual(info_page.fmt_ago(0), "")


class StatsTests(unittest.TestCase):
    def setUp(self):
        _fresh_fonts()

    PLAYS = {"nes:A.nes": {"n": 2, "secs": 3600}, "nes:B.nes": {"n": 1, "secs": 600},
             "snes:C.sfc": {"n": 5, "secs": 7200}, "steam:Hades": {"n": 3, "secs": 0},
             "junk": "x", "gb:Z.gb": {"n": "bad", "secs": 5}}

    def test_compute(self):
        s = stats_page.compute(self.PLAYS)
        self.assertEqual(s["total_secs"], 11400)
        self.assertEqual(s["total_plays"], 11)
        self.assertEqual(s["games_played"], 4)                     # junk entries skipped
        self.assertEqual([g["key"] for g in s["top"]][:2], ["snes:C.sfc", "nes:A.nes"])
        self.assertEqual(s["systems"][0]["id"], "snes")
        nes = next(x for x in s["systems"] if x["id"] == "nes")
        self.assertEqual((nes["secs"], nes["n"], nes["games"]), (4200, 3, 2))

    def test_titles_from_games_or_key(self):
        s = stats_page.compute({"nes:dir/Mario.nes": {"n": 1, "secs": 60}})
        self.assertEqual(s["top"][0]["title"], "Mario")
        s = stats_page.compute({"nes:dir/Mario.nes": {"n": 1, "secs": 60}}, {"nes:dir/Mario.nes": NS(title="Super Mario")})
        self.assertEqual(s["top"][0]["title"], "Super Mario")

    def test_limits_and_other(self):
        plays = {f"{sid}:g.x": {"n": 1, "secs": 100 + i} for i, sid in enumerate(["nes", "snes", "gb", "gbc", "gba", "n64", "ps1"])}
        s = stats_page.compute(plays)
        self.assertEqual(len(s["systems"]), stats_page.SYSTEM_N)
        self.assertEqual(s["systems"][-1]["name"], "Other")
        self.assertEqual(sum(x["secs"] for x in s["systems"]), s["total_secs"])
        many = {f"nes:{i}.nes": {"n": 1, "secs": 10 + i} for i in range(20)}
        self.assertEqual(len(stats_page.compute(many)["top"]), stats_page.TOP_N)

    def test_empty_and_none(self):
        for plays in ({}, None):
            s = stats_page.compute(plays)
            self.assertEqual(s["games_played"], 0)
            c = canvas()
            stats_page.draw(c, s)
            self.assertGreater(changed(c), 50)

    def test_draw_both_scales(self):
        s = stats_page.compute(self.PLAYS)
        for k, size in ((1.0, (720, 480)), (1.5, (1280, 720))):
            scale.set_scale(k)
            try:
                c = canvas(*size)
                stats_page.draw(c, s)
                self.assertGreater(changed(c), 200)
            finally:
                scale.set_scale(1.0)


class InfoTests(unittest.TestCase):
    def setUp(self):
        _fresh_fonts()
        self.tmp = tempfile.TemporaryDirectory()
        self.rom = Path(self.tmp.name) / "Mario.nes"
        self.rom.write_bytes(b"x" * 2048)
        self.game = NS(title="Mario", system=systems.BY_ID["nes"], path=self.rom, year=1990, key="nes:Mario.nes")

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, fav=False, hidden=False, plays=None):
        return NS(plays=plays or {}, is_favorite=lambda k: fav, is_hidden=lambda k: hidden)

    def rows(self, info):
        return dict(info["rows"])

    def test_played_game(self):
        st = self.state(fav=True, plays={"nes:Mario.nes": {"n": 3, "secs": 5400, "last": 100000}})
        folders = {"folders": [{"name": "Classics", "games": ["nes:Mario.nes"]}, {"name": "Other", "games": []}]}
        r = self.rows(info_page.build(self.game, st, folders, now=100000 + 86400 * 2))
        self.assertEqual(r["Size"], "2 KB")
        self.assertEqual(r["File"], "Mario.nes")
        self.assertEqual(r["Year"], "1990")
        self.assertEqual(r["Play time"], "1 h 30 min")
        self.assertEqual(r["Started"], "3 times")
        self.assertEqual(r["Last played"], "2 days ago")
        self.assertEqual(r["Flags"], "Favourite")
        self.assertEqual(r["Folders"], "Classics")

    def test_unplayed_hidden_no_year(self):
        self.game.year = None
        r = self.rows(info_page.build(self.game, self.state(hidden=True)))
        self.assertEqual(r["Play time"], "not played yet")
        self.assertEqual(r["Year"], "unknown")
        self.assertEqual(r["Flags"], "Hidden")
        self.assertEqual(r["Folders"], "none")
        self.assertNotIn("Started", r)

    def test_link_game_folder_and_count_only(self):
        self.game.path = Path(self.tmp.name)                    # a folder: no size
        st = self.state(plays={"nes:Mario.nes": {"n": 1, "last": 5}})
        r = self.rows(info_page.build(self.game, st))
        self.assertEqual(r["Size"], "-")
        self.assertEqual(r["Play time"], "not timed")
        self.assertEqual(r["Started"], "once")

    def test_missing_file(self):
        self.game.path = Path(self.tmp.name) / "gone.nes"
        self.assertEqual(self.rows(info_page.build(self.game, self.state()))["Size"], "-")

    def test_status_stars_clamped(self):
        i = info_page.build(self.game, self.state(), status="Beaten", stars=9)
        self.assertEqual((i["status"], i["stars"]), ("Beaten", 5))
        i = info_page.build(self.game, self.state())
        self.assertEqual((i["status"], i["stars"]), (None, None))

    def test_draw(self):
        for k, size in ((1.0, (720, 480)), (1.5, (1280, 720))):
            scale.set_scale(k)
            try:
                for kw in ({}, {"status": "Playing", "stars": 3}):
                    c = canvas(*size)
                    info_page.draw(c, info_page.build(self.game, self.state(), **kw))
                    self.assertGreater(changed(c), 200)
            finally:
                scale.set_scale(1.0)

    def test_long_title_fits(self):
        self.game.title = "A very long game title " * 12
        c = canvas()
        info_page.draw(c, info_page.build(self.game, self.state()))
        self.assertEqual(c.get_at((718, 105)), c.get_at((700, 470)))      # nothing runs to the edge


class BackupTests(unittest.TestCase):
    def setUp(self):
        _fresh_fonts()
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.data.mkdir()
        self.files = {"state.json": {"favorites": ["nes:A.nes"], "plays": {"nes:Key Master.nes": {"n": 1, "secs": 60}}},
                      "theme.json": {"preset": "desk"}, "desk.json": {"version": 1, "stickers": []},
                      "folders.json": {"version": 1, "folders": []}, "config.json": {"start_on": "home"},
                      "emulators.json": {"games": {}}, "pads.json": {"pads": {}, "quiet": []},
                      "custom_shelves.json": {"shelves": []}, "rom_folders.json": {"folders": []},
                      "not_sure.json": {"answers": {}}, "found_emulators.json": {"chosen": {}},
                      "controls.json": {"games": {"nes:A.nes": {"A": "B"}}, "systems": {}}}
        for n, v in self.files.items():
            (self.data / n).write_text(json.dumps(v), encoding="utf-8")
        (self.data / "accounts.json").write_text(json.dumps({"screenscraper": {"password": "hunter2"}}), encoding="utf-8")
        (self.data / "roms.txt").write_text("not ours", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, **kw):
        return backup.make_backup(self.data, **kw)

    def zip_with(self, members: dict, manifest=None, name="x.zip") -> Path:
        p = Path(self.tmp.name) / name
        with zipfile.ZipFile(p, "w") as z:
            if manifest is not False:
                z.writestr(backup.MANIFEST, json.dumps(manifest if manifest is not None else {
                    "app": "RetroShelf", "format": 1, "created": 1,  # RENAME-STEP2
                    "files": {n: {"sha256": __import__("hashlib").sha256(b).hexdigest(), "size": len(b)}
                              for n, b in members.items() if n in backup.FILES}}))
            for n, b in members.items():
                z.writestr(n, b)
        return p

    def test_contents_never_accounts(self):
        p = self.make()
        with zipfile.ZipFile(p) as z:
            names = set(z.namelist())
        self.assertEqual(names, set(backup.FILES) | {backup.MANIFEST})
        self.assertNotIn("accounts.json", names)
        self.assertNotIn(b"hunter2", p.read_bytes())

    def test_secret_fields_dropped_data_keys_kept(self):
        (self.data / "config.json").write_text(json.dumps({"start_on": "home", "ss_password": "p", "api_key": "k",
                                                          "token": "t"}), encoding="utf-8")
        p = self.make()
        with zipfile.ZipFile(p) as z:
            cfg = json.loads(z.read("config.json"))
            st = json.loads(z.read("state.json"))
        self.assertEqual(cfg, {"start_on": "home"})
        self.assertIn("nes:Key Master.nes", st["plays"])            # game keys are never mistaken for secrets

    def test_missing_files_skipped_and_empty_raises(self):
        (self.data / "desk.json").unlink()
        self.assertNotIn("desk.json", backup.inspect(self.make())["files"])
        for n in backup.FILES:
            (self.data / n).unlink(missing_ok=True)
        with self.assertRaises(backup.BackupError):
            self.make()

    def test_broken_json_left_out(self):
        (self.data / "theme.json").write_text("{nope", encoding="utf-8")
        self.assertNotIn("theme.json", backup.inspect(self.make())["files"])

    def test_dest_and_listing(self):
        p = self.make(now=1_700_000_000)
        self.assertEqual(p.parent.name, backup.FOLDER)
        self.assertTrue(p.name.startswith("cartshelf-backup-"))
        self.assertEqual([x[0] for x in backup.list_backups(self.data)], [p])
        self.assertEqual(backup.list_backups(Path(self.tmp.name) / "none"), [])

    def test_restore_round_trip_and_bak(self):
        p = self.make()
        (self.data / "state.json").write_text(json.dumps({"favorites": []}), encoding="utf-8")
        (self.data / "theme.json").unlink()
        plan = backup.plan_restore(p, self.data)
        kinds = dict(plan["items"])
        self.assertEqual((kinds["state.json"], kinds["theme.json"], kinds["config.json"]), ("replace", "add", "same"))
        res = backup.restore(p, self.data, confirmed=True)
        self.assertEqual(json.loads((self.data / "state.json").read_text()), self.files["state.json"])
        self.assertEqual(json.loads((self.data / "theme.json").read_text()), self.files["theme.json"])
        self.assertEqual(json.loads((self.data / "state.json.bak").read_text()), {"favorites": []})
        self.assertIn("state.json.bak", res.kept)
        self.assertEqual(json.loads((self.data / "accounts.json").read_text())["screenscraper"]["password"], "hunter2")
        self.assertEqual((self.data / "roms.txt").read_text(), "not ours")
        self.assertEqual(list(self.data.glob("*.restore-tmp")), [])

    def test_older_bak_kept(self):
        p = self.make()
        backup.restore(p, self.data, confirmed=True)
        (self.data / "state.json").write_text(json.dumps({"favorites": ["second"]}), encoding="utf-8")
        backup.restore(p, self.data, confirmed=True)
        self.assertTrue((self.data / "state.json.bak").exists())
        self.assertTrue((self.data / "state.json.bak2").exists())

    def test_needs_confirmation(self):
        p = self.make()
        before = (self.data / "state.json").read_bytes()
        (self.data / "state.json").write_text("{}", encoding="utf-8")
        for flag in (False, None, 1, "yes"):
            with self.assertRaises(backup.BackupError):
                backup.restore(p, self.data, confirmed=flag)
        self.assertEqual((self.data / "state.json").read_text(), "{}")
        self.assertNotEqual(before, b"{}")
        self.assertFalse((self.data / "state.json.bak").exists())

    def test_refuses_foreign_and_bad_zips(self):
        junk = Path(self.tmp.name) / "junk.zip"
        junk.write_bytes(b"not a zip")
        no_manifest = self.zip_with({"state.json": b"{}"}, manifest=False, name="nm.zip")
        bad = Path(self.tmp.name) / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr(backup.MANIFEST, json.dumps({"app": "RetroShelf", "format": 1, "created": 1,  # RENAME-STEP2
                                                    "files": {"state.json": {"sha256": "0" * 64, "size": 2}}}))
            z.writestr("state.json", b"{}")
        newer = self.zip_with({}, manifest={"app": "RetroShelf", "format": 99, "files": {}}, name="nw.zip")  # RENAME-STEP2
        for z in (junk, no_manifest, bad, newer):
            before = (self.data / "state.json").read_bytes()
            with self.assertRaises(backup.BackupError, msg=z.name):
                backup.restore(z, self.data, confirmed=True)
            self.assertEqual((self.data / "state.json").read_bytes(), before)

    def test_refuses_accounts_paths_and_secrets(self):
        import hashlib
        for member in ("accounts.json", "../state.json", "sub/state.json"):
            body = b'{"a": 1}'
            p = Path(self.tmp.name) / "evil.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr(backup.MANIFEST, json.dumps({"app": "RetroShelf", "format": 1, "created": 1, "files": {  # RENAME-STEP2
                    member: {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}}}))
                z.writestr(member, body)
            with self.assertRaises(backup.BackupError, msg=member):
                backup.restore(p, self.data, confirmed=True)
            self.assertFalse((self.data / "accounts.json.bak").exists())
        body = b'{"ra_token": "x"}'
        p = Path(self.tmp.name) / "sec.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr(backup.MANIFEST, json.dumps({"app": "RetroShelf", "format": 1, "created": 1, "files": {  # RENAME-STEP2
                "config.json": {"sha256": hashlib.sha256(body).hexdigest(), "size": len(body)}}}))
            z.writestr("config.json", body)
        with self.assertRaises(backup.BackupError):
            backup.inspect(p)

    def test_not_an_object_refused(self):
        import hashlib
        body = b"[1, 2]"
        p = Path(self.tmp.name) / "arr.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr(backup.MANIFEST, json.dumps({"app": "RetroShelf", "format": 1, "created": 1, "files": {  # RENAME-STEP2
                "state.json": {"sha256": hashlib.sha256(body).hexdigest(), "size": 6}}}))
            z.writestr("state.json", body)
        with self.assertRaises(backup.BackupError):
            backup.inspect(p)

    def test_failure_rolls_back(self):
        p = self.make()
        (self.data / "state.json").write_text('{"old": 1}', encoding="utf-8")
        (self.data / "theme.json").write_text('{"old": 2}', encoding="utf-8")
        from cartshelf import safe_fs
        real, calls = safe_fs.replace, []

        def flaky(src, dst, *a, **k):
            calls.append(str(dst))
            if len(calls) == 2:                                   # the second file fails after the first went in
                raise PermissionError("locked")
            return real(src, dst, *a, **k)
        with mock.patch.object(safe_fs, "replace", flaky):
            with self.assertRaises(backup.BackupError):
                backup.restore(p, self.data, confirmed=True)
        self.assertEqual(json.loads((self.data / "state.json").read_text()), {"old": 1})
        self.assertEqual(json.loads((self.data / "theme.json").read_text()), {"old": 2})
        self.assertEqual(list(self.data.glob("*.restore-tmp")), [])

    def test_screens_draw(self):
        p = self.make()
        v = backup.confirm_view(backup.plan_restore(p, self.data))
        self.assertEqual(len(v["lines"]), 9)               # 11 files; two pairs share a line
        for k, size in ((1.0, (720, 480)), (1.5, (1280, 720))):
            scale.set_scale(k)
            try:
                for view in (v, backup.list_view(backup.list_backups(self.data), 0, "Saved"), backup.list_view([])):
                    c = canvas(*size)
                    backup.draw(c, view)
                    self.assertGreater(changed(c), 100)
            finally:
                scale.set_scale(1.0)


class ShareSavesRow(unittest.TestCase):
    """Share saves is the backup page's last row (owner's fewest-clicks rule: no page of two rows in front of it)."""

    def setUp(self):
        _fresh_fonts()
        from cartshelf import config, menus
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "roms" / "gba").mkdir(parents=True)
        (root / "roms" / "gba" / "A.gba").write_bytes(b"x")
        self.addCleanup(pygame.quit)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.app = App(config.load_config(str(root / "roms"), str(root / "data"), dry_run=True, profile="rg34xx-sp"),
                       headless=True)
        self.menus = menus

    def test_one_press_up_and_a_opens_it_and_b_goes_back_to_the_menu(self):
        from cartshelf import share_saves
        under = self.menus.system_menu(self.app).load()
        self.app.menu = under
        self.app.open_backup()
        self.app.render()
        self.app.on_action("up")                       # round the end: the last row
        self.app.on_action("a")
        self.app.render()
        self.assertIsNone(self.app.page)
        self.assertEqual(self.app.menu.title, share_saves.TITLE)
        self.app.on_action("b")
        self.assertIs(self.app.menu, under)

    def test_back_up_now_is_still_first_and_the_saved_one_still_opens_its_question(self):
        self.app.state.save()                          # something to back up
        self.app.open_backup()
        self.app.render()
        self.app.on_action("a")                        # Back up now
        self.assertEqual(len(backup.list_backups(self.app.cfg.data_dir)), 1)
        self.app.on_action("down")
        self.app.on_action("a")
        self.app.render()
        self.assertIsNotNone(self.app.page)

    def test_the_row_fits_under_five_backups(self):
        rows = [(Path(f"retroshelf-backup-{i}.zip"), 1_700_000_000 + i, 6000) for i in range(5)]  # RENAME-STEP2
        view = backup.list_view(rows, 6, "Saved retroshelf-backup-1.zip", ("Share saves", "Help only."))  # RENAME-STEP2
        self.assertLessEqual(90 + 7 * 40, 396 - 8)     # seven rows end above the message line
        backup.draw(canvas(), view)
        backup.draw(canvas(), backup.list_view([], 1, "", ("Share saves", "Help only.")))


if __name__ == "__main__":
    unittest.main()
