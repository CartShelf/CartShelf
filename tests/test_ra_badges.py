"""A game's Achievements page, owner 2026-12-01 (option B): RA's real badge pictures (ra_badges: saved in the data folder,
fetched once, drawn tiles meanwhile), bigger text, X = list / grid, Y = RA order / Locked first / Most points (both
remembered), locked ones ringed in their points' colour (7 bands). A fake media site and made-up games only."""
import json
import logging
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import pygame  # noqa: E402

from cartshelf import art, ra_badges, ra_look, ra_menus, ra_progress as ra, scale  # noqa: E402
from test_ra_menus import Base, detail  # noqa: E402
from test_ra_progress import KEY, FakeRA  # noqa: E402

pygame.init()


def png(colour=(200, 40, 40)) -> bytes:
    tmp = tempfile.TemporaryDirectory()
    try:
        s = pygame.Surface((64, 64))
        s.fill(colour)
        path = Path(tmp.name) / "b.png"
        pygame.image.save(s, str(path))
        return path.read_bytes()
    finally:
        tmp.cleanup()


class FakeMedia:
    """The media site: `files` = file name -> bytes; anything else 404; `down` = no network."""

    def __init__(self, files=None):
        self.files = dict(files or {})
        self.asked = []
        self.down = False

    def __call__(self, address):
        self.asked.append(address)
        if self.down:
            return 0, b""
        name = address.rsplit("/", 1)[-1]
        return (200, self.files[name]) if name in self.files else (404, b"")


class Quiet(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        ra_badges.forget()
        self.media = FakeMedia()
        self._get, self._pause = ra_badges.GET, ra_badges.PAUSE
        ra_badges.GET, ra_badges.PAUSE = self.media, 0

    def tearDown(self):
        ra_badges.forget()
        ra_badges.GET, ra_badges.PAUSE = self._get, self._pause
        self.tmp.cleanup()


class Names(unittest.TestCase):
    def test_only_plain_names_become_files(self):
        for good in ("250336", "85541", "abc_D-9"):
            self.assertTrue(ra_badges.ok_name(good), good)
        for bad in ("", "../x", "a/b", "a\\b", "x.png", "a" * 41, None, 5, "a b"):
            self.assertFalse(ra_badges.ok_name(bad), bad)

    def test_media_addresses(self):
        self.assertEqual(ra_badges.url("250336", False), "https://media.retroachievements.org/Badge/250336.png")
        self.assertEqual(ra_badges.url("250336", True), "https://media.retroachievements.org/Badge/250336_lock.png")

    def test_the_game_detail_keeps_the_badge_name(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        net = FakeRA()
        net.details[5] = {"Title": "G", "Achievements": {
            "1": {"ID": 1, "Title": "A", "Points": 5, "DisplayOrder": 1, "BadgeName": "250336"},
            "2": {"ID": 2, "Title": "B", "Points": 10, "DisplayOrder": 2, "badgeName": "85541"},
            "3": {"ID": 3, "Title": "C", "Points": 1, "DisplayOrder": 3}}}
        rows = ra.fetch_game_detail(ra.RAClient("Player1", KEY, get=net, sleep=lambda s: None), ra.RAStore(Path(tmp.name)), 5)
        self.assertEqual([r["badge"] for r in rows], ["250336", "85541", ""])


class Downloads(Quiet):
    def test_fetched_once_into_the_data_folder(self):
        self.media.files = {"11.png": png(), "11_lock.png": png((90, 90, 90)), "12.png": png()}
        d = ra_badges.downloader(self.dir)
        self.assertEqual(d.want(["11", "12", "11", "../bad", ""]), 4)     # each once; a bad name never asked for
        d.wait(10)
        there = sorted(p.name for p in ra_badges.folder(self.dir).iterdir())
        self.assertEqual(there, ["11.png", "11_lock.png", "12.png"])     # 12_lock: 404, not saved
        self.assertEqual(ra_badges.folder(self.dir), self.dir / "achievements" / "badges")
        self.assertTrue(all(a.startswith("https://media.retroachievements.org/Badge/") for a in self.media.asked))
        self.media.asked.clear()
        self.assertEqual(d.want(["11"]), 0)                                   # saved: never fetched again
        d.wait(10)
        self.assertEqual(self.media.asked, [])
        ra_badges.forget()                                                    # a restart reads the folder
        self.assertEqual(ra_badges.missing(self.dir, ["11", "12"]), [("12", True)])

    def test_only_a_png_is_kept(self):
        self.media.files = {"21.png": b"<html>not a picture</html>", "21_lock.png": b"\x89PNG\r\n\x1a\n" + b"x" * (ra_badges.MAX_BYTES + 1)}
        d = ra_badges.downloader(self.dir)
        d.want(["21"])
        d.wait(10)
        self.assertFalse(ra_badges.folder(self.dir).exists() and any(ra_badges.folder(self.dir).iterdir()))
        self.assertEqual(d.failed, 2)

    def test_offline_gives_up_after_a_few(self):
        self.media.down = True
        d = ra_badges.downloader(self.dir)
        d.want([str(n) for n in range(10)])
        d.wait(10)
        self.assertEqual(len(self.media.asked), ra_badges.GIVE_UP)

    def test_cancel_stops_it(self):
        import threading
        gate = threading.Event()
        media = self.media

        def slow(address):
            gate.wait(5)
            return media(address)
        ra_badges.GET = slow
        d = ra_badges.downloader(self.dir)
        d.want([str(n) for n in range(10)])
        ra_badges.cancel_all()
        gate.set()
        d.wait(10)
        self.assertLessEqual(len(media.asked), 1)

    def test_no_address_in_the_log(self):
        self.media.files = {"31.png": png()}
        with self.assertLogs("cartshelf.ra_badges", "INFO") as said:
            d = ra_badges.downloader(self.dir)
            d.want(["31"])
            d.wait(10)
        self.assertFalse(any("http" in line or "media." in line for line in said.output))
        self.assertTrue(any("1 saved" in line for line in said.output))

    def test_pictures(self):
        pygame.init()
        self.media.files = {"41.png": png((200, 40, 40)), "41_lock.png": png((80, 80, 80)), "42.png": png((40, 200, 40))}
        d = ra_badges.downloader(self.dir)
        d.want(["41", "42"])
        d.wait(10)
        colour = ra_badges.picture(self.dir, "41", False, 48)
        self.assertEqual(colour.get_size(), (48, 48))
        self.assertLess(sum(abs(a - b) for a, b in zip(colour.get_at((24, 24))[:3], (200, 40, 40))), 12)
        self.assertLess(sum(abs(a - 80) for a in ra_badges.picture(self.dir, "41", True, 48).get_at((24, 24))[:3]), 12)   # RA's own greyed one
        grey = ra_badges.picture(self.dir, "42", True, 48).get_at((24, 24))[:3]                           # no _lock: greyed here
        self.assertEqual(grey[0], grey[1])
        self.assertIsNone(ra_badges.picture(self.dir, "43", False, 48))
        (ra_badges.folder(self.dir) / "44.png").write_bytes(b"\x89PNG\r\n\x1a\nbroken")
        ra_badges.forget()
        self.assertIsNone(ra_badges.picture(self.dir, "44", False, 48))                                    # unreadable: drawn


class Look(unittest.TestCase):
    def setUp(self):
        pygame.init()                 # another module may have called pygame.quit()
        art.reset_fonts()
        scale.set_scale(1.0)
        ra_look.clear()

    def test_bands_for_ra_s_values(self):
        want = {1: "#4E96F5", 4: "#4E96F5", 5: "#40C8EC", 10: "#E8DE48", 15: "#F6B228", 20: "#F6B228",
                25: "#F7802C", 50: "#F04840", 100: "#E84AB2", 0: "#4E96F5", None: "#4E96F5"}
        for points, hexa in want.items():
            self.assertEqual("#%02X%02X%02X" % ra_look.band_colour(points), hexa, points)
        self.assertEqual(len(ra_look.BANDS), 7)

    def test_bands_readable_on_their_plate(self):
        def lum(c):
            ch = [v / 255 for v in c]
            ch = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
            return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
        for _, col in ra_look.BANDS:
            ratio = (lum(col) + 0.05) / (lum(ra_look.PLATE) + 0.05)
            self.assertGreaterEqual(ratio, 3.0, col)

    def test_sorts(self):
        rows = [{"title": t, "points": p, "earned": e} for t, p, e in (("a", 5, "x"), ("b", 25, ""), ("c", 10, ""), ("d", 25, "x"))]
        titles = lambda s: [r["title"] for r in ra_look.sorted_rows(rows, s)]
        self.assertEqual(titles("ra"), ["a", "b", "c", "d"])
        self.assertEqual(titles("locked"), ["b", "c", "a", "d"])
        self.assertEqual(titles("points"), ["b", "d", "c", "a"])           # equal points: RA's order
        self.assertEqual([k for k, _ in ra_look.SORTS], ["ra", "locked", "points"])

    def test_grid_moves(self):
        m = ra_look.grid_move
        self.assertEqual((m(22, 0, "left"), m(22, 0, "right"), m(22, 8, "right"), m(22, 9, "left")), (0, 1, 8, 9))
        self.assertEqual((m(22, 3, "down"), m(22, 12, "down"), m(22, 20, "down"), m(22, 3, "up"), m(22, 12, "up")), (12, 21, 20, 3, 3))
        self.assertEqual((m(22, 21, "right"), m(22, 5, "r"), m(40, 5, "r"), m(40, 30, "l")), (21, 21, 32, 3))

    def _page(self, rows, view, sel=0, badge=None):
        c = pygame.Surface((720, 480))
        top = ra_look.achievement_page(c, rows, sel, 0, "", view, badge)
        return c, top

    def test_grid_draws_and_keeps_the_chosen_one_in_view(self):
        rows = [{"title": f"A{i}", "description": "d", "points": (1, 5, 10, 25, 50, 100)[i % 6], "earned": "", "hardcore": False}
                for i in range(40)]
        self.assertEqual(self._page(rows, "grid", 39)[1], 2)              # row 4 of 5 at the bottom of 3 shown
        self.assertEqual(self._page(rows, "grid", 0)[1], 0)
        self.assertEqual(self._page(rows, "list", 39)[1], 35)
        for s, size in ((1.5, (1280, 720)),):
            scale.set_scale(s)
            ra_look.clear()
            ra_look.achievement_page(pygame.Surface(size), rows, 5, 0, "", "grid")
        scale.set_scale(1.0)

    def test_a_locked_badge_is_ringed_in_its_band(self):
        pic = pygame.Surface((48, 48))
        pic.fill((90, 90, 90))
        asked = []

        def badge(name, locked, size):
            asked.append((name, locked, size))
            return pygame.transform.smoothscale(pic, (size, size))
        for points in (5, 50):
            ra_look.clear()
            a = {"title": "T", "points": points, "earned": "", "badge": "77"}
            out = ra_look._badge(a, 58, badge, True)
            col = ra_look.band_colour(points)
            ring = [out.get_at((x, 29))[:3] for x in range(0, 8)]
            self.assertTrue(any(sum(abs(p - q) for p, q in zip(px, col)) < 60 for px in ring), (points, ring))
        self.assertEqual(asked[0], ("77", True, 48))

    def test_earned_glows_fainter_than_locked(self):
        """Owner's pick C (2026-12-01): earned badges glow too, in their band, about half as strong as locked ones."""
        pic = pygame.Surface((48, 48))
        pic.fill((90, 90, 90))
        badge = lambda name, locked, size: pygame.transform.smoothscale(pic, (size, size))
        col = ra_look.band_colour(50)
        seen = {}
        for earned in ("2026-12-01", ""):
            ra_look.clear()
            out = ra_look._badge({"title": "T", "points": 50, "earned": earned, "badge": "77"}, 58, badge, False)
            back = pygame.Surface((58, 58))
            back.blit(out, (0, 0))
            seen[bool(earned)] = back.get_at((4, 29))[:3]                  # on the ring
        self.assertTrue(all(seen[True][i] <= seen[False][i] for i in range(3)), seen)
        self.assertGreater(seen[True][0], ra_look.PLATE[0] + 40)             # still red, plainly (50 points)
        self.assertLess(sum(abs(p - q) for p, q in zip(seen[False], col)), 120)
        self.assertEqual((ra_look.GLOW_LOCKED, ra_look.GLOW_EARNED), (((18, 34, 50), 230), ((9, 17, 25), 150)))
        tile = ra_look._drawn_tile({"title": "T", "points": 50, "earned": "x", "hardcore": True}, 58)
        self.assertEqual(tile.get_at((1, 29))[3], 255)                       # the drawn stand-in: on its plate too

    def test_no_picture_no_badge(self):
        badge = lambda name, locked, size: pygame.Surface((size, size))
        self.assertIsNone(ra_look._badge({"title": "T", "points": 5, "earned": "", "badge": "77"}, 58, lambda *a: None, True))
        self.assertIsNone(ra_look._badge({"title": "T", "points": 5, "earned": ""}, 58, badge, True))

    def test_framed_takes_a_colour_of_its_own(self):
        """The port page (no points: rarity bands, silver when unknown) reuses _framed with its own colour."""
        silver = (176, 182, 196)
        for earned in (True, False):
            out = ra_look._framed(58, None, earned, colour=silver)
            back = pygame.Surface((58, 58))
            back.blit(out, (0, 0))
            px = back.get_at((4, 29))[:3]                                      # on the ring
            self.assertTrue(px[2] > px[0] and px[2] > ra_look.PLATE[2] + 30, (earned, px))
        self.assertEqual(ra_look._framed(58, 50, False).get_at((4, 29)),
                         ra_look._framed(58, 50, False, colour=None).get_at((4, 29)))

    def test_drawn_stand_ins_without_pictures(self):
        rows = [{"title": "T", "description": "", "points": 50, "earned": "", "hardcore": False, "badge": "9"}]
        c, _ = self._page(rows, "grid", 0, lambda *a: None)
        tile = ra_look._drawn_tile(rows[0], 58)
        self.assertEqual(tile.get_size(), (58, 58))
        found = any(sum(abs(p - q) for p, q in zip(tile.get_at((x, y))[:3], ra_look.band_colour(50))) < 30
                    for x in range(58) for y in range(58))
        self.assertTrue(found)                                               # the padlock in its band's colour


class PageSetup(Base):
    """A made-up game with 20 achievements on the fake RA; two badges on the fake media site."""

    def setUp(self):
        super().setUp()
        pygame.init()                 # another module may have called pygame.quit()
        art.reset_fonts()
        ra_badges.forget()
        self.media = FakeMedia({"501.png": png(), "501_lock.png": png((80, 80, 80))})
        self._get, self._pause = ra_badges.GET, ra_badges.PAUSE
        ra_badges.GET, ra_badges.PAUSE = self.media, 0
        rows = [(f"A{i}", (5, 10, 25)[i % 3], i, "", "") for i in range(20)]
        rows[0] = ("A0", 5, 0, "2026-11-20 10:00:00", "")
        self.net.details[100] = detail(*rows)
        self.net.details[100]["Achievements"]["1"]["BadgeName"] = "501"
        self.net.details[100]["Achievements"]["2"]["BadgeName"] = "502"
        self.ga = self.games[0]
        self.ga.title = "Game A"

    def tearDown(self):
        ra_badges.forget()
        ra_badges.GET, ra_badges.PAUSE = self._get, self._pause
        super().tearDown()

    def page(self):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        ra.save_credentials(self.dir / "accounts.json", "", KEY)
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        return app, ra_menus.game_page(app, self.ga)


class Page(PageSetup):
    """ra_menus: X / Y / the grid's keys on the real page (fake RA, fake media site; no prefetch)."""

    def test_opening_fetches_the_missing_badges(self):
        app, menu = self.page()
        ra_badges.downloader(self.dir).wait(10)
        names = sorted(a.rsplit("/", 1)[-1] for a in self.media.asked)
        self.assertEqual(names, ["501.png", "501_lock.png", "502.png", "502_lock.png"])
        self.assertIsNotNone(ra_badges.picture(self.dir, "501", False, 48))
        c = pygame.Surface((720, 480))
        menu.custom_draw(c, menu)                                          # with the saved pictures
        self.media.asked.clear()
        ra_menus.game_page(app, self.ga)
        ra_badges.downloader(self.dir).wait(10)
        self.assertEqual(sorted(a.rsplit("/", 1)[-1] for a in self.media.asked), ["502.png", "502_lock.png"])   # 404s: asked again next time only

    def test_x_switches_list_and_grid_and_is_remembered(self):
        app, menu = self.page()
        self.assertEqual(menu.on_press("x"), "select")
        self.assertEqual(app.cfg.ra_view, "grid")
        self.assertEqual(json.loads((self.dir / "config.json").read_text(encoding="utf-8"))["ra_view"], "grid")
        self.assertEqual((menu.on_press("right"), menu.sel), ("move", 1))
        self.assertEqual((menu.on_press("down"), menu.sel), ("move", 10))
        self.assertEqual((menu.on_press("up"), menu.on_press("up"), menu.sel), ("move", "", 1))
        self.assertIsNone(menu.on_press("a"))
        self.assertIsNone(menu.on_press("b"))
        again = ra_menus.game_page(app, self.ga)
        self.assertEqual(again.on_press("left"), "")                      # opens in the grid; at the first badge: taken quietly
        menu.on_press("x")
        self.assertEqual(app.cfg.ra_view, "list")
        self.assertIsNone(menu.on_press("down"))                          # the list: the app's own up / down

    def test_y_keeps_the_chosen_achievement(self):
        app, menu = self.page()
        menu.sel = 3
        chosen = menu.ra_rows[3]
        menu.items[0].alt()                                               # Locked first
        self.assertIs(menu.ra_rows[menu.sel], chosen)

    def test_hints_name_x_and_the_order(self):
        app, menu = self.page()
        said = []
        from cartshelf import menu_look
        real = menu_look.hints
        menu_look.hints = lambda c, pairs, y=None: said.append(pairs)
        try:
            for view in ("list", "grid"):
                app.cfg.ra_view = view
                menu.custom_draw(pygame.Surface((720, 480)), menu)
        finally:
            menu_look.hints = real
        self.assertEqual(said, [[("B", "Back"), ("X", "Grid"), ("Y", "Sort: RA order")],
                                [("B", "Back"), ("X", "List"), ("Y", "Sort: RA order")]])

    def test_a_game_starting_stops_the_downloads(self):
        app, menu = self.page()
        ra_menus.cancel(app)
        self.assertEqual(ra_badges.downloader(self.dir)._queue, [])

    def test_a_second_open_asks_nothing_and_reads_each_picture_once(self):
        """Owner 2026-12-01 ("load kinda slow"): only the first open downloads; after it the page draws from the folder."""
        app, menu = self.page()
        ra_badges.downloader(self.dir).wait(10)
        self.media.files["502.png"] = png((40, 200, 40))                  # (now every picture is there)
        self.media.files["502_lock.png"] = png((60, 60, 60))
        ra_badges.downloader(self.dir).want(["502"])
        ra_badges.downloader(self.dir).wait(10)
        self.media.asked.clear()
        loads = []
        real = pygame.image.load
        with mock.patch.object(pygame.image, "load", side_effect=lambda p: loads.append(p) or real(p)):
            again = ra_menus.game_page(app, self.ga)
            for _ in range(3):
                again.custom_draw(pygame.Surface((720, 480)), again)
        ra_badges.downloader(self.dir).wait(10)
        self.assertEqual(self.media.asked, [])                              # nothing downloaded
        self.assertFalse(ra_badges.downloader(self.dir).busy())
        self.assertEqual(len(loads), len(set(loads)))                       # each file read once, then kept

    def test_the_drawn_tile_shows_at_once_then_the_badge_swaps_in(self):
        """No picture yet: the page draws its own tile straight away; once the file lands, the next frame shows it,
        no key press needed (the handheld redraws a still page 15 times a second)."""
        import threading
        gate = threading.Event()
        media = self.media

        def slow(address):
            gate.wait(10)
            return media(address)
        ra_badges.GET = slow
        app, menu = self.page()
        app.cfg.ra_view = "grid"
        before = pygame.Surface((720, 480))
        menu.custom_draw(before, menu)                                      # at once: drawn tiles, nothing waited for
        self.assertTrue(ra_badges.downloader(self.dir).busy())
        gate.set()
        ra_badges.downloader(self.dir).wait(10)
        after = pygame.Surface((720, 480))
        menu.custom_draw(after, menu)
        x0 = (720 - ra_look.GRID_COLS * scale.px(ra_look.GRID_CELL)) // 2
        cell = pygame.Rect(x0, scale.px(ra_look.GRID_TOP), scale.px(ra_look.GRID_CELL), scale.px(ra_look.GRID_CELL))
        self.assertNotEqual(pygame.image.tobytes(before.subsurface(cell), "RGB"),
                            pygame.image.tobytes(after.subsurface(cell), "RGB"))    # the first badge: now RA's picture


class Order(Quiet):
    def test_every_colour_picture_comes_before_the_locked_ones(self):
        self.assertEqual(ra_badges.missing(self.dir, ["1", "2", "3"]),
                         [("1", False), ("2", False), ("3", False), ("1", True), ("2", True), ("3", True)])

    def test_a_page_goes_ahead_of_the_prefetch(self):
        import threading
        gate = threading.Event()
        media = self.media

        def slow(address):
            gate.wait(10)
            return media(address)
        ra_badges.GET = slow
        d = ra_badges.downloader(self.dir)
        self.assertEqual(d.want(["1", "2", "3", "4"], background=True, cap=5), 5)    # capped
        self.assertEqual(d.want(["3", "9"]), 4)                             # the page's: 3 moves up, 9 is new
        with d._mu:
            queue = list(d._queue)
        self.assertEqual([(n, lk) for n, lk, _ in queue[:4]], [("3", False), ("9", False), ("3", True), ("9", True)])
        self.assertEqual([bg for _, _, bg in queue], [False] * 4 + [True] * (len(queue) - 4))
        self.assertNotIn(("3", False), [(n, lk) for n, lk, _ in queue[4:]])
        ra_badges.cancel_all()
        gate.set()
        d.wait(10)


class Prefetch(PageSetup):
    """After a progress update (ra_menus.prefetch, manager 2026-12-01): recently played / in-progress games' badges ahead
    of time; paced, capped, Wi-Fi only on the handheld, never while a game runs."""

    def setUp(self):
        super().setUp()
        ra_menus.prefetch = self._prefetch                                  # (the Base turns it off for the page tests)
        ra_badges.BG_PAUSE = 0

    def signed(self, live=False, wifi="1"):
        app = self.app()
        app.device.conf.set("global.retroachievements.username", "Player1")
        app.device.live = live
        app.device.conf.set("wifi.enabled", wifi)
        app.device.wifi_enabled = lambda: app.device.conf.get("wifi.enabled") == "1"
        ra.save_credentials(self.dir / "accounts.json", "", KEY)
        return app

    def asked(self):
        return sorted(a.rsplit("/", 1)[-1] for a in self.media.asked)

    def test_an_update_fetches_the_game_in_progress_badges(self):
        app = self.signed()
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        ra_badges.downloader(self.dir).wait(10)
        self.assertEqual(self.asked(), ["501.png", "501_lock.png", "502.png", "502_lock.png"])
        self.assertEqual(sum("GetGameInfoAndUserProgress" in c for c in map(str, self.net.calls)), 1)
        self.media.asked.clear()
        menu = ra_menus.game_page(app, self.ga)                             # the page: the list and pictures are there
        ra_badges.downloader(self.dir).wait(10)
        self.assertEqual(menu.ra_rows[0]["badge"], "501")
        self.assertEqual(self.asked(), ["502.png", "502_lock.png"])          # (502 isn't on the made-up site: asked again)
        self.assertIsNotNone(ra_badges.picture(self.dir, "501", False, 48))

    def test_nothing_while_a_game_runs_off_wifi_or_once_stopped(self):
        app = self.signed()
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        ra_badges.forget()
        self.media.asked.clear()
        app.game_running = True
        self.assertEqual(ra_menus.prefetch(app), 0)
        app.game_running = False
        handheld = self.signed(live=True, wifi="0")
        self.assertEqual(ra_menus.prefetch(handheld), 0)                    # the handheld with Wi-Fi off
        stopped = SimpleNamespace(stopped=True)
        self.assertEqual(ra_menus.prefetch(app, stopped), 0)
        self.assertEqual(self.media.asked, [])
        self.assertGreater(ra_menus.prefetch(self.signed(live=True, wifi="1")), 0)   # Wi-Fi on: it goes

    def test_capped_per_update(self):
        app = self.signed()
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        ra_badges.forget()
        names = [str(1000 + i) for i in range(200)]
        store = ra.RAStore(self.dir)
        store.save_game("Player1", 100, "Game A", [{"badge": n} for n in names])
        with mock.patch.object(ra_badges.Downloader, "_run", lambda self: None):     # (count only, no thread work)
            self.assertEqual(ra_menus.prefetch(app), ra_menus.PREFETCH_FILES)

    def test_recently_played_first(self):
        app = self.signed()
        ra_menus.start(app)
        ra_menus.controller(app).wait(10)
        progress = ra.progress_for.__globals__["_active"]
        app.state = SimpleNamespace(recents=["nes:B.nes", "nes:A.nes"])
        self.assertEqual(ra_menus.prefetch_games(app, progress), [progress.ra_id("nes:A.nes")])   # B isn't matched
        with mock.patch.object(progress, "progress_for", lambda key: (10, 10, "mastered")):
            self.assertEqual(ra_menus.prefetch_games(app, progress), [100])           # played lately: even when finished
        app.state = SimpleNamespace(recents=[])
        with mock.patch.object(progress, "progress_for", lambda key: (10, 10, "mastered")):
            self.assertEqual(ra_menus.prefetch_games(app, progress), [])              # not lately and finished: no


class AppKeys(unittest.TestCase):
    """app.menu_action asks a page with `on_press` first (X on the Achievements page, its grid's d-pad)."""

    def run_action(self, a, answer):
        from cartshelf.app import App
        from cartshelf.menus import Item, Menu
        menu = Menu("Page", [Item("row", "info", value="1")])
        asked = []
        menu.on_press = lambda key: asked.append(key) or answer
        played = []
        fake = SimpleNamespace(menu=menu, renderer=SimpleNamespace(_backdrop=1), sounds=SimpleNamespace(play=played.append),
                               _menu_place=None, cfg=SimpleNamespace(animations=False), open_submenu=lambda m: None)
        App.menu_action(fake, a)
        return fake, asked, played

    def test_a_page_s_own_keys_come_first(self):
        fake, asked, played = self.run_action("x", "select")
        self.assertEqual((asked, played, fake.menu.title), (["x"], ["select"], "Page"))
        fake, asked, played = self.run_action("left", "")
        self.assertEqual(played, [])                                       # taken, quietly
        fake, asked, played = self.run_action("b", None)
        self.assertEqual((asked, fake.menu), (["b"], None))               # not the page's: B still goes back


if __name__ == "__main__":
    unittest.main()
