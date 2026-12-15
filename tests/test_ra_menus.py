"""Accounts > RetroAchievements page + job owner (ra_menus.py), with a fake app and the fake RA API."""
import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import pygame  # noqa: E402

from cartshelf import menus, ra_look, ra_menus, ra_progress as ra, scale  # noqa: E402
from test_ra_progress import KEY, FakeRA, md5, prog  # noqa: E402


class Conf(dict):
    def get(self, key, default=None):
        return super().get(key, default)

    def set(self, key, value):
        self[key] = value


class FakeApp:
    def __init__(self, data: Path, profile="desktop-dev", games=()):
        self.cfg = SimpleNamespace(data_dir=data, profile=profile)
        self.device = SimpleNamespace(conf=Conf())
        self.toasts = []
        self.games = list(games)
        self.bg_busy = False

    def notify(self, text, seconds=2.2):
        self.toasts.append(text)

    def background(self, label, work, done=None):
        if self.bg_busy:
            return False
        self.toasts.append(label)
        result = work()
        if done:
            done(result)
        return True

    def all_games(self):
        return self.games


def game(key, path, sid):
    return SimpleNamespace(key=key, path=path, system=SimpleNamespace(id=sid))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        ra.activate(None)
        ra_menus._controllers.clear()
        from cartshelf import ra_badges
        ra_badges.forget()
        self.badge_asks = []                  # the badge prefetch after a job (ra_menus.prefetch): never the real media site
        self._badge_get, self._badge_pauses = ra_badges.GET, (ra_badges.PAUSE, ra_badges.BG_PAUSE)
        ra_badges.GET = lambda address: self.badge_asks.append(address) or (404, b"")
        ra_badges.PAUSE = ra_badges.BG_PAUSE = 0
        self._prefetch = ra_menus.prefetch    # off here: these test the page's own download (Prefetch, test_ra_badges, turns it on)
        ra_menus.prefetch = lambda app, job=None: 0
        rom = self.dir / "roms" / "A.nes"
        rom.parent.mkdir(parents=True)
        rom.write_bytes(b"\x01" * 4096)
        other = self.dir / "roms" / "B.nes"
        other.write_bytes(b"\x09" * 4096)
        self.games = [game("nes:A.nes", rom, "nes"), game("nes:B.nes", other, "nes"),
                      game("ports:x.sh", self.dir / "roms" / "A.nes", "ports")]
        self.net = FakeRA(progress=[prog(100, 7, 10, "beaten-softcore")],
                          lists={7: [{"ID": 100, "NumAchievements": 10, "Hashes": [md5(b"\x01" * 4096)]}]})

    def tearDown(self):
        ctl = ra_menus._controllers.values()
        for c in ctl:
            c.cancel()
            c.wait(5)
        ra.activate(None)
        ra_menus._controllers.clear()
        from cartshelf import ra_badges
        ra_badges.forget()
        ra_badges.GET, (ra_badges.PAUSE, ra_badges.BG_PAUSE) = self._badge_get, self._badge_pauses
        ra_menus.prefetch = self._prefetch
        self.tmp.cleanup()

    def app(self, profile="desktop-dev"):
        app = FakeApp(self.dir, profile, self.games)
        ctl = ra_menus.controller(app)
        ctl.get = self.net
        return app

    def item(self, menu, label):
        """The row by its name; the handheld's page names its key and test rows by what they are for (2026-11-30)."""
        names = {label, {"Web API key": ra_menus.HANDHELD_KEY, "Test sign-in": ra_menus.HANDHELD_TEST}.get(label, label)}
        return next(i for i in menu.items if i.label in names)


class Page(Base):
    def test_handheld_page_rows(self):
        menu = ra_menus.page(self.app()).load()
        self.assertEqual([i.label for i in menu.items],
                         ["Enable", "Username (for games)", "Password (for games)", "Hardcore mode", "Web API key (progress here)",
                          "Test the key", "Update achievements"])           # each sign-in says what it is for (owner's pick A, 2026-11-30)
        self.assertLessEqual(len(menu.items), 7)                 # START menu rule: nothing scrolls
        self.assertEqual(menu.ra_status["test"], "Test the key")         # the card under the rows names it so too

    def test_pc_page_never_touches_emulator_settings(self):
        app = self.app("pc")
        menu = ra_menus.page(app).load()
        self.assertEqual([i.label for i in menu.items],
                         ["RetroAchievements user", "Web API key", "Test sign-in", "Update achievements"])
        self.item(menu, "RetroAchievements user").change("PcPlayer")
        self.item(menu, "Web API key").change(KEY)
        self.assertEqual(app.device.conf, {})
        self.assertEqual(ra.load_credentials(self.dir / "accounts.json"), ("PcPlayer", KEY))

    def test_android_gets_the_read_only_page_too(self):
        """Android (Android session 2026-11-23): RetroArch keeps its own RA sign-in; knulli.conf means nothing."""
        app = self.app("android")
        app.device.conf.set("global.retroachievements.username", "Player1")
        menu = ra_menus.page(app).load()
        self.assertEqual([i.label for i in menu.items],
                         ["RetroAchievements user", "Web API key", "Test sign-in", "Update achievements"])
        self.assertEqual(ra_menus.web_user(app), "")              # no Knulli fallback either
        self.assertFalse(ra_menus.on_knulli(app))
        self.assertTrue(ra_menus.on_knulli(self.app("rg34xx-sp")))
        self.assertTrue(ra_menus.on_knulli(self.app("desktop-dev")))

    def test_key_is_secret_and_saving_keeps_other_accounts(self):
        acc = self.dir / "accounts.json"
        acc.write_text(json.dumps({"ss_user": "someone"}), encoding="utf-8")
        app = self.app()
        menu = ra_menus.page(app).load()
        key_item = self.item(menu, "Web API key")
        self.assertTrue(key_item.secret)
        self.assertEqual(key_item.shown(), "not set")
        key_item.change(KEY + " ")
        menu.load()
        self.assertEqual(key_item.shown(), "set")
        data = json.loads(acc.read_text(encoding="utf-8"))
        self.assertEqual((data["ss_user"], data["ra_key"]), ("someone", KEY))
        self.assertNotIn("ra_user", data)                       # handheld: still follows Knulli's user name

    def test_web_user_falls_back_to_knulli_on_the_handheld_only(self):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        self.assertEqual(ra_menus.web_user(app), "Player1")
        ra.save_credentials(self.dir / "accounts.json", "Other", "")
        self.assertEqual(ra_menus.web_user(app), "Other")
        pc = self.app("pc")
        pc.device.conf.set("global.retroachievements.username", "Player1")
        ra.save_credentials(self.dir / "accounts.json", "", "")
        self.assertEqual(ra_menus.web_user(pc), "")


class Secrets(Base):
    def test_accounts_in_secrets_dir_when_set_cache_stays_in_data_dir(self):
        """Android (owner 2026-11-22): log-ins in the app's private folder, never the shared data folder."""
        private = self.dir / "private"
        private.mkdir()
        app = self.app()
        app.cfg.secrets_dir = private
        ra_menus._controllers.clear()
        ra_menus.controller(app).get = self.net
        app.device.conf.set("global.retroachievements.username", "Player1")
        menu = ra_menus.page(app).load()
        self.item(menu, "Web API key").change(KEY)
        self.assertTrue((private / "accounts.json").is_file())
        self.assertFalse((self.dir / "accounts.json").exists())
        ctl = ra_menus.controller(app)
        self.assertIsNotNone(ctl.job)                            # the job read the key from the private folder
        ctl.wait(10)
        self.assertTrue((self.dir / "achievements" / "progress.json").is_file())
        self.assertFalse((private / "achievements").exists())
        self.assertEqual(ra.progress_for("nes:A.nes"), (7, 10, "beaten"))

    def test_no_secrets_dir_means_data_dir(self):
        app = self.app()
        self.assertEqual(ra_menus.accounts_path(app), self.dir / "accounts.json")
        app.cfg.secrets_dir = None
        self.assertEqual(ra_menus.accounts_path(app), self.dir / "accounts.json")


class Actions(Base):
    def signed_in(self):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        ra.save_credentials(self.dir / "accounts.json", "", KEY)
        return app

    def test_test_sign_in_ok_starts_a_fetch_and_fills_the_card(self):
        app = self.signed_in()
        menu = ra_menus.page(app).load()
        self.item(menu, "Test sign-in").action()
        self.assertIn("Signed in as Player1 (1234 points)", app.toasts)
        ra_menus.controller(app).wait(10)
        ra_menus._refresh(app, menu)
        st = menu.ra_status
        self.assertEqual((st["state"], st["games"], st["matched"]), ("ok", 2, 1))   # the port isn't an RA game
        self.assertEqual(st["updated"], "just now")
        self.assertEqual(ra.progress_for("nes:A.nes"), (7, 10, "beaten"))

    def test_bad_key_and_missing_details(self):
        app = self.app()
        menu = ra_menus.page(app).load()
        self.item(menu, "Test sign-in").action()
        self.assertEqual(menu.ra_status["state"], "error")
        self.assertIn("Add your user name and Web API key first", app.toasts)
        app.device.conf.set("global.retroachievements.username", "Player1")
        ra.save_credentials(self.dir / "accounts.json", "", "wrong")
        self.item(menu, "Test sign-in").action()
        self.assertEqual(menu.ra_status["state"], "error")
        self.assertIn("not accepted", menu.ra_status["message"])
        self.assertIsNone(ra_menus.controller(app).job)          # nothing fetched with a bad key

    def test_busy_background_leaves_the_card_untested(self):
        app = self.signed_in()
        app.bg_busy = True
        menu = ra_menus.page(app).load()
        self.item(menu, "Test sign-in").action()
        self.assertEqual(menu.ra_status["state"], "untested")

    def test_update_forces_and_refuses_a_second_run(self):
        app = self.signed_in()
        menu = ra_menus.page(app).load()
        ctl = ra_menus.controller(app)
        ctl.start(self.games, user="Player1")
        ctl.wait(10)
        calls = len(self.net.calls)
        self.item(menu, "Update achievements").action()
        self.assertIn("Updating achievements...", app.toasts)
        self.assertTrue(ctl.job.force)
        ctl.job.join(10)
        self.assertGreater(len(self.net.calls), calls)           # forced: fetched again despite fresh caches
        ctl.job.done = False                                     # pretend it's still running
        self.item(menu, "Update achievements").action()
        self.assertIn("Already updating achievements", app.toasts)
        ctl.job.done = True

    def test_no_key_means_no_job_and_saving_one_starts_it(self):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        self.assertFalse(ra_menus.start(app))                    # user but no key: nothing hashes
        self.assertIsNone(ra_menus.controller(app).job)
        menu = ra_menus.page(app).load()
        self.item(menu, "Web API key").change(KEY)
        ctl = ra_menus.controller(app)
        self.assertIsNotNone(ctl.job)                            # saving the key starts it
        ctl.wait(10)
        self.assertEqual(ra.progress_for("nes:A.nes"), (7, 10, "beaten"))

    def test_pc_user_then_key(self):
        app = self.app("pc")
        menu = ra_menus.page(app).load()
        self.item(menu, "RetroAchievements user").change("PcPlayer")
        self.assertIsNone(ra_menus.controller(app).job)          # no key yet
        self.item(menu, "Web API key").change(KEY)
        self.assertIsNotNone(ra_menus.controller(app).job)

    def test_cancel_hook(self):
        app = self.signed_in()
        big = self.dir / "roms" / "Big.gba"
        big.write_bytes(b"\x02" * (ra.CHUNK * 60))
        app.games = [game("gba:Big.gba", big, "gba")]
        ctl = ra_menus.controller(app)
        self.assertTrue(ra_menus.start(app))
        ctl.job.pause_s = 0.01
        ra_menus.cancel(app)
        ctl.wait(5)
        self.assertTrue(ctl.job.done)
        self.assertIn(ctl.job.status, ("stopped", "up to date"))

    def test_the_key_never_reaches_toasts_logs_or_the_card(self):
        app = self.signed_in()
        with self.assertLogs("cartshelf", logging.DEBUG) as logs:
            logging.getLogger("cartshelf").debug("start")
            menu = ra_menus.page(app).load()
            self.item(menu, "Web API key").change(KEY)
            self.item(menu, "Test sign-in").action()
            self.item(menu, "Update achievements").action()
            ra_menus.controller(app).wait(10)
            ra_menus._refresh(app, menu)
        for text in [*app.toasts, *logs.output, json.dumps(menu.ra_status)]:
            self.assertNotIn(KEY, text)


class Drawing(Base):
    def setUp(self):
        super().setUp()
        from cartshelf import art
        pygame.init()                 # another module may have called pygame.quit()
        art.reset_fonts()
        scale.set_scale(1.0)
        ra_look.clear()

    def test_card_only_on_the_ra_page_and_under_the_rows(self):
        from cartshelf.menus import Item, Menu
        c = pygame.Surface((720, 480))
        c.fill((0, 0, 0))
        ra_menus.draw_extra(c, Menu("Other", [Item("x")]))
        self.assertEqual(pygame.transform.average_color(c)[:3], (0, 0, 0))
        hand = ra_menus.page(self.app()).load()
        ra_menus.draw_extra(c, hand)
        self.assertEqual(c.get_at((60, ra_menus.PANEL_TOP + 50))[:3], ra_look.PANEL)
        self.assertEqual(c.get_at((60, ra_menus.PANEL_TOP - 4))[:3], (0, 0, 0))
        c.fill((0, 0, 0))
        pc = ra_menus.page(self.app("pc")).load()
        ra_menus.draw_extra(c, pc)                                # 4 rows: the card moves up
        self.assertEqual(c.get_at((60, ra_menus.PANEL_TOP + 50))[:3], (0, 0, 0))
        self.assertEqual(c.get_at((60, 280))[:3], ra_look.PANEL)

    def test_pc_scale(self):
        scale.set_scale(1.5)
        ra_look.clear()
        try:
            c = pygame.Surface((1280, 720))
            c.fill((0, 0, 0))
            ra_menus.draw_extra(c, ra_menus.page(self.app()).load())
            y = int(ra_menus.PANEL_TOP * 1.5)
            self.assertEqual(c.get_at((90, y + 60))[:3], ra_look.PANEL)
            self.assertEqual(c.get_at((90, y - 4))[:3], (0, 0, 0))
        finally:
            scale.set_scale(1.0)
            ra_look.clear()


class GameRow(Base):
    """This game > Achievements (route R1, 2026-11-28): only for games with achievements, the count on the row."""

    def test_row_only_for_matched_games_with_achievements(self):
        known = {"nes:A.nes": (15, 40, "none"), "nes:M.nes": (40, 40, "mastered"), "nes:B.nes": (12, 18, "beaten"),
                 "nes:Z.nes": (0, 0, "none")}
        ra.activate(SimpleNamespace(progress_for=known.get))
        app = self.app()

        def row(key):
            return ra_menus.game_row(app, SimpleNamespace(key=key, title="G"))
        self.assertIsNone(row("nes:Unknown.nes"))                # not matched: no row to press past
        self.assertIsNone(row("nes:Z.nes"))                      # a game without achievements
        labels = {k: row(k).label for k in ("nes:A.nes", "nes:M.nes", "nes:B.nes")}
        self.assertEqual(labels, {"nes:A.nes": "Achievements   15 / 40", "nes:M.nes": "Achievements   Mastered",
                                  "nes:B.nes": "Achievements   Beaten  12 / 18"})
        item = row("nes:A.nes")
        self.assertEqual(item.kind, "submenu")                   # A opens the page: START, A, Down, A
        self.assertTrue(menus.choosable(item))

    def test_no_row_without_ra(self):
        ra.activate(None)
        self.assertIsNone(ra_menus.game_row(self.app(), SimpleNamespace(key="nes:A.nes")))


def detail(*rows):
    return {"ID": 100, "Title": "Game A", "Achievements": {
        str(i): {"ID": i, "Title": t, "Description": f"Do {t}", "Points": p, "DisplayOrder": o,
                 "DateEarned": d, "DateEarnedHardcore": h} for i, (t, p, o, d, h) in enumerate(rows, 1)}}


class GamePage(Base):
    """The per-game page (owner's pick A, 2026-11-28): a list; saved at once, refreshed in the background."""

    def setUp(self):
        super().setUp()
        self.net.details[100] = detail(("Third", 25, 3, "", ""), ("First", 5, 1, "2026-11-20 10:00:00", ""),
                                       ("Second", 10, 2, "2026-11-21 09:00:00", "2026-11-21 09:00:00"))
        self.ga = self.games[0]
        self.ga.title = "Game A"

    def signed_in(self):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        ra.save_credentials(self.dir / "accounts.json", "", KEY)
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        return app

    def test_opens_downloads_and_lists_in_ra_order(self):
        app = self.signed_in()
        row = ra_menus.game_row(app, self.ga)
        menu = row.action().load()
        self.assertTrue(menu.ra_game_page)
        self.assertIn("Loading achievements...", app.toasts)      # fake background runs at once
        self.assertEqual([i.label for i in menu.items], ["First", "Second", "Third"])
        self.assertEqual([i.shown() for i in menu.items], ["5", "10", "25"])
        self.assertTrue(all(menus.choosable(i) for i in menu.items))
        rows = menu.ra_rows
        self.assertEqual([(r["earned"], r["hardcore"]) for r in rows],
                         [("2026-11-20", False), ("2026-11-21", True), ("", False)])
        calls = [c for c in self.net.calls if c[0] == "GetGameInfoAndUserProgress"]
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0][1]["g"], calls[0][1]["u"]), ("100", "Player1"))

    def test_fresh_cache_means_no_call_and_offline_keeps_it(self):
        app = self.signed_in()
        ra_menus.game_page(app, self.ga)
        self.net.calls.clear()
        menu = ra_menus.game_page(app, self.ga)
        self.assertEqual(self.net.calls, [])                       # fresh: no request, no extra press either
        self.assertEqual(len(menu.items), 3)
        store = ra.RAStore(self.dir)
        data = store.load_game("Player1", 100)
        data["fetched_at"] = 0
        store._game_path(100).write_text(json.dumps(data), encoding="utf-8")
        self.net.offline = True
        menu = ra_menus.game_page(app, self.ga)
        self.assertEqual([i.label for i in menu.items], ["First", "Second", "Third"])   # stale but shown
        self.assertEqual(menu.paragraph, ())

    def test_y_cycles_ra_order_locked_first_most_points(self):
        """Owner 2026-12-01: Y = RA order > Locked first > Most points, said in its hint, remembered for every game."""
        app = self.signed_in()
        menu = ra_menus.game_page(app, self.ga)
        self.assertEqual(menu.items[0].alt_words, "Sort: RA order")
        for labels, words in ((["Third", "First", "Second"], "Sort: Locked first"),
                              (["Third", "Second", "First"], "Sort: Most points"),          # 25, 10, 5 points
                              (["First", "Second", "Third"], "Sort: RA order")):
            menu.items[0].alt()
            self.assertEqual(([i.label for i in menu.items], menu.items[0].alt_words), (labels, words))
        menu.items[0].alt()
        self.assertEqual(app.cfg.ra_sort, "locked")
        self.assertEqual(json.loads((self.dir / "config.json").read_text(encoding="utf-8"))["ra_sort"], "locked")
        again = ra_menus.game_page(app, self.ga)                                            # the next page opens in it
        self.assertEqual([i.label for i in again.items], ["Third", "First", "Second"])

    def test_words_when_there_is_nothing_to_list(self):
        app = self.app()                                           # no key
        ra.activate(SimpleNamespace(progress_for=lambda k: (1, 3, "none"), ra_id=lambda k: 100))
        menu = ra_menus.game_page(app, self.ga)
        self.assertEqual(menu.items, [])
        self.assertIn("Web API key", menu.paragraph[0])
        ra.activate(SimpleNamespace(progress_for=lambda k: None, ra_id=lambda k: None))
        self.assertIn("isn't matched", ra_menus.game_page(app, self.ga).paragraph[0])
        app = self.signed_in()
        self.net.offline = True
        menu = ra_menus.game_page(app, self.ga)
        self.assertIn("Couldn't download", menu.paragraph[0])

    def test_the_key_is_never_logged(self):
        app = self.signed_in()
        self.net.offline = True
        with self.assertLogs("cartshelf", level="DEBUG") as logs:
            logging.getLogger("cartshelf").debug("start")
            ra_menus.game_page(app, self.ga)
        self.assertFalse(any(KEY in line for line in logs.output))

    def test_draws_at_both_scales(self):
        app = self.signed_in()
        menu = ra_menus.game_page(app, self.ga)
        for s, size in ((1.0, (720, 480)), (1.5, (1280, 720))):
            scale.set_scale(s)
            ra_look.clear()
            c = pygame.Surface(size)
            for sel in range(3):
                menu.sel = sel
                menu.custom_draw(c, menu)
            self.assertEqual(menu.ra_top, 0)
        scale.set_scale(1.0)
        ra_look.clear()
        many = [{"title": f"A{i}", "description": "d", "points": 5, "earned": "", "hardcore": False} for i in range(40)]
        c = pygame.Surface((720, 480))
        self.assertEqual(ra_look.achievement_page(c, many, 39, 0), 35)     # the chosen row stays on screen (5 rows: bigger text)
        self.assertEqual(ra_look.achievement_page(c, many, 3, 34), 3)
        self.assertEqual(ra_look.achievement_page(c, [], 0, 0, "Nothing yet"), 0)


class Ago(unittest.TestCase):
    def test_words(self):
        self.assertEqual(ra_menus._ago(None), "")
        self.assertEqual(ra_menus._ago(30), "just now")
        self.assertEqual(ra_menus._ago(600), "10 min ago")
        self.assertEqual(ra_menus._ago(3 * 3600), "3 h ago")
        self.assertEqual(ra_menus._ago(5 * 86400), "5 days ago")


if __name__ == "__main__":
    unittest.main()
