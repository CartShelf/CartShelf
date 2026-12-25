"""Download art for one game (This game) or one system (This system), and ArtFetch: one game's pictures on demand (posters).
Owner 2026-12-21. Fake network only."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import add_system, art_menus, menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf import port_origins  # noqa: E402
from cartshelf import art_kinds, scraper  # noqa: E402
from cartshelf.looks import Looks  # noqa: E402
from cartshelf.scraper import PORT_ASKED, Accounts, ArtFetch, ScrapeJob  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402
from tests.test_scraper import JPG, PNG, FakeNet, ss_game  # noqa: E402

LR = "https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/"


class ArtFetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels, self.dest = root / "roms", root / "data" / "labels", root / "data" / "posters" / "x"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "Anguna (USA).gba").write_bytes(b"rom-bytes")
        self.game = scan_system(BY_ID["gba"], self.roms, self.labels)[0]

    def tearDown(self):
        self.tmp.cleanup()

    def test_signed_in_only_the_kinds_asked_then_libretro_for_the_rest(self):
        acc = Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")
        net = FakeNet([
            ("https://api.screenscraper.fr/api2/jeuInfos.php",
             ss_game([{"type": "fanart", "region": "wor", "url": "https://img/fan"},
                      {"type": "box-2D", "region": "us", "url": "https://img/box"},
                      {"type": "support-texture", "region": "us", "url": "https://img/tex"}])),
            ("https://img/fan", (200, JPG)), ("https://img/box", (200, PNG)), ("https://img/tex", (200, PNG)),
            (LR + "Named_Titles/", (200, PNG)),
        ])
        job = ArtFetch(self.game, ["fanart", "box-2D", "sstitle", "wheel"], self.dest, acc, get=net)
        job.run()
        self.assertTrue(job.finished)
        self.assertEqual(sorted(job.found), ["box-2D", "fanart", "sstitle"])
        self.assertEqual(job.found["fanart"], self.dest / "fanart.jpg")
        self.assertTrue((self.dest / "sstitle.png").is_file())
        self.assertNotIn("https://img/tex", net.calls)                  # never a picture nobody asked for
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), ["box-2D.png", "fanart.jpg", "sstitle.png"])
        self.assertEqual(list(self.labels.parent.glob("labels/**/*")), [])     # the cart's own art is untouched

    def test_no_account_is_libretro_and_nothing_found_says_so(self):
        net = FakeNet([(LR + "Named_Boxarts/Anguna%20%28USA%29.png", (200, PNG))])
        done = []
        job = ArtFetch(self.game, ["box-2D", "fanart"], self.dest, Accounts(), get=net, on_done=done.append)
        job.run()
        self.assertEqual(list(job.found), ["box-2D"])
        self.assertEqual(done, [job])
        self.assertFalse(any("screenscraper" in c for c in net.calls))
        job2 = ArtFetch(self.game, ["fanart"], self.dest / "y", Accounts(), get=FakeNet([]))
        job2.run()
        self.assertEqual(job2.found, {})
        self.assertIn("No pictures", job2.message)

    def test_a_refusal_still_tries_libretro(self):
        acc = Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")
        net = FakeNet([("https://api.screenscraper.fr", (403, b"no")), (LR + "Named_Logos/", (200, PNG))])
        job = ArtFetch(self.game, ["wheel"], self.dest, acc, get=net)
        job.run()
        self.assertEqual(list(job.found), ["wheel"])
        self.assertIn("refused", job.message)


def solid(colour, size=(60, 80), half=None):
    """A real PNG: one colour, the left half another one with `half`."""
    import io
    s = pygame.Surface(size)
    s.fill(colour)
    if half:
        s.fill(half, (0, 0, size[0] // 2, size[1]))
    out = io.BytesIO()
    pygame.image.save(s, out, "x.png")
    return out.getvalue()


class MoreArtTests(unittest.TestCase):
    """The poster picker's fetch (`more`, 2026-12-22): every region's and version's box art and background, each named."""

    setUp, tearDown = ArtFetchTests.setUp, ArtFetchTests.tearDown

    def fetch(self, game, net, acc=None):
        job = ArtFetch(game, art_kinds.FETCHED, self.dest, acc or Accounts(), get=net, more=True)
        job.run()
        self.assertTrue(job.finished)
        return job

    def signed_in(self):
        return Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")

    def port(self):
        (self.roms / "ports" / "skysquest").mkdir(parents=True)
        (self.roms / "ports" / "Skys Quest.sh").write_text("x")
        return scan_system(BY_ID["ports"], self.roms, self.labels)[0]

    def test_a_site_that_does_not_answer_is_named_without_its_address(self):
        from unittest import mock
        from cartshelf import scraper
        with mock.patch("cartshelf.net_open.urlopen", side_effect=OSError("no route")):
            with self.assertRaises(scraper.ScrapeError) as got:
                scraper.http_get("https://pictures.example/some/game.png?user=someone")
        self.assertEqual(str(got.exception), "network error at pictures.example: no route")
        self.assertEqual(scraper._where(scraper.LIBRETRO_GITHUB + "Some_System/master/x.png"), "libretro on GitHub")

    def test_every_region_and_version_and_nothing_but_boxes_and_backgrounds(self):
        medias = [{"type": "box-2D", "region": r, "url": f"https://img/box-{r}"} for r in ("jp", "eu", "us")]
        medias += [{"type": "fanart", "url": "https://img/fan1"}, {"type": "fanart", "region": "../x", "url": "https://img/fan2"}]
        medias += [{"type": k, "region": "us", "url": "https://img/no-" + k} for k in ("ss", "sstitle", "wheel", "box-2D-back", "box-3D", "steamgrid")]
        net = FakeNet([("https://api.screenscraper.fr/api2/jeuInfos.php", ss_game(medias)), ("https://img/box-us", (200, solid((200, 0, 0)))),
                       ("https://img/box-eu", (200, solid((203, 2, 0)))),          # the same box, a shade apart: not twice
                       ("https://img/box-jp", (200, solid((0, 0, 200)))), ("https://img/fan1", (200, solid((0, 90, 0), (80, 45)))),
                       ("https://img/fan2", (200, solid((0, 90, 0), (80, 45), (240, 240, 0))))])
        job = self.fetch(self.game, net, self.signed_in())
        self.assertEqual([art_kinds.label(k) for k in sorted(job.found, key=art_kinds.order)],
                         ["Box art, USA", "Box art, Japan", "Background", "Background 2"])
        self.assertFalse([c for c in net.calls if "https://img/no-" in c])
        self.assertTrue(all(p.parent == self.dest for p in job.found.values()))

    def test_dark_pictures_with_different_drawings_both_stay(self):
        looks = Looks()
        self.assertTrue(looks.new(solid((6, 6, 12), half=(12, 12, 20))))
        self.assertFalse(looks.new(solid((7, 6, 12), half=(12, 13, 20))))
        s = pygame.Surface((60, 80))
        for y in range(0, 80, 5):
            for x in range(0, 60, 4):
                s.fill((14, 12, 20) if (x // 4 + y // 5) % 2 else (3, 3, 6), (x, y, 4, 5))
        import io
        out = io.BytesIO()
        pygame.image.save(s, out, "x.png")
        self.assertTrue(looks.new(out.getvalue()))

    def test_no_account_gets_the_other_regions_boxes(self):
        net = FakeNet([(LR + "Named_Boxarts/Anguna%20%28USA%29.png", (200, solid((200, 0, 0)))),
                       (LR + "Named_Boxarts/Anguna%20%28Japan%29.png", (200, solid((0, 0, 200))))])
        self.assertEqual(sorted(self.fetch(self.game, net).found), ["box-2D~jp", "box-2D~us"])
        self.assertFalse([c for c in net.calls if "screenscraper" in c or "Named_Boxarts" not in c])

    def test_a_region_whose_name_ends_in_languages(self):
        europe = "Anguna%20%28Europe%29"
        long = "%20%28En%2CFr%2CDe%29.png"
        us = (LR + "Named_Boxarts/Anguna%20%28USA%29.png", (200, solid((200, 0, 0))))
        net = FakeNet([us, (LR + "Named_Boxarts/" + europe + long, (200, solid((0, 0, 200))))])
        self.assertEqual(sorted(self.fetch(self.game, net).found), ["box-2D~eu", "box-2D~us"])
        self.assertEqual(len(net.calls), len(set(net.calls)))              # (an address that had nothing isn't asked again)
        self.dest = self.dest / "y"
        net = FakeNet([us, (LR + "Named_Boxarts/" + europe + ".png", (200, solid((0, 0, 200))))])
        self.assertEqual(sorted(self.fetch(self.game, net).found), ["box-2D~eu", "box-2D~us"])
        self.assertFalse([c for c in net.calls if europe + "%20" in c])   # Europe's plain name had it: no longer one asked

    def slow_site(self, medias, then=lambda job: None):
        """A ScreenScraper that answers only once libretro's box is there: (job, net)."""
        import threading
        first = threading.Event()
        net = FakeNet([(SS + "jeuInfos.php", ss_game(medias)), (LR + "Named_Boxarts/Anguna%20%28USA%29.png", (200, solid((200, 0, 0)))),
                       ("https://img/same", (200, solid((203, 2, 0)))), ("https://img/fan", (200, solid((0, 90, 0), (80, 45))))])

        def get(url):
            if "jeuInfos" in url:
                self.assertTrue(first.wait(10), "libretro's box waited for ScreenScraper")
            return net(url)
        job = ArtFetch(self.game, art_kinds.FETCHED, self.dest, self.signed_in(), get=get, more=True)
        was = job._write

        def write(*a):
            was(*a)
            then(job)
            first.set()
        job._write = write
        return job, net

    def test_libretros_box_shows_while_screenscraper_is_still_searching_and_a_cover_of_both_once(self):
        medias = [{"type": "box-2D", "region": "us", "url": "https://img/same"}, {"type": "fanart", "url": "https://img/fan"}]
        job, _net = self.slow_site(medias)
        job.run()
        self.assertEqual(list(job.found), ["box-2D~us", "fanart"])

    def with_steamgriddb(self, game, ss_answer, pictures):
        """A fetch with a key whose ScreenScraper answers only once SteamGridDB's first picture is there."""
        import json
        import threading
        from cartshelf import sgdb_art
        first = threading.Event()

        def site(url, headers):
            if "search/" in url:
                return 200, json.dumps({"data": [{"id": 1, "name": "Anguna"}, {"id": 2, "name": "Skys Quest"}]}).encode()
            if "/api/" in url:
                data = [{"id": n, "score": 9 - n, "mime": "image/png", "url": f"https://cdn2.steamgriddb.com/{n}.png"} for n in range(len(pictures))]
                return 200, json.dumps({"data": data if "600x900" in url else []}).encode()
            return 200, pictures[int(url.rsplit("/", 1)[1][0])]

        def get(url):
            if "api.screenscraper" in url:
                self.assertTrue(first.wait(10), "SteamGridDB's pictures waited for ScreenScraper")
            return FakeNet(ss_answer)(url)
        for name, value in (("http_get", site), ("API_GAP", 0), ("IMAGE_GAP", 0)):
            patch = mock.patch.object(sgdb_art, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        acc = self.signed_in()
        acc.sgdb_key = "not-a-real-key"
        job = ArtFetch(game, art_kinds.FETCHED, self.dest, acc, get=get, more=True)
        was = job._write

        def write(*a):
            was(*a)
            first.set()
        job._write = write
        job.run()
        return job

    def test_steamgriddb_shows_while_screenscraper_searches_and_the_official_one_of_two_stays(self):
        box, other = solid((200, 0, 0), half=(0, 0, 90)), solid((0, 90, 0))
        medias = [{"type": "box-2D", "region": "us", "url": "https://img/box"}]
        for game, answer in ((self.game, (SS + "jeuInfos.php", ss_game(medias))),
                             (self.port(), (SS + "jeuRecherche.php", ss_search((225, "Skys Quest", medias))))):
            job = self.with_steamgriddb(game, [answer, ("https://img/box", (200, box))], [box, other])
            self.assertEqual(sorted(art_kinds.base(n) for n in job.found), ["box-2D", "sgdb-grid", "sgdb-grid"])
            self.assertEqual(job.gone, {"sgdb-grid"})
            shutil.rmtree(self.dest)

    def test_closing_the_picker_does_not_wait_for_a_slow_screenscraper(self):
        import threading
        never = threading.Event()
        self.addCleanup(never.set)
        job = ArtFetch(self.game, art_kinds.FETCHED, self.dest, self.signed_in(), more=True,
                       get=lambda url: (never.wait(20) and None) or (404, b"") if "jeuInfos" in url else (404, b""))
        job.start()
        job.cancel()
        job.join(5)
        self.assertFalse(job.is_alive())

    def test_the_box_the_game_already_has_is_not_offered_twice(self):
        mine = Path(self.tmp.name) / "mine.png"
        mine.write_bytes(solid((200, 0, 0)))
        self.game.choices = (("art", mine),)
        net = FakeNet([(LR + "Named_Boxarts/Anguna%20%28USA%29.png", (200, solid((200, 0, 0))))])
        self.assertEqual(self.fetch(self.game, net).found, {})

    def test_a_port_gets_every_version_of_its_whole_name_each_with_its_system(self):
        def box(n):
            return [{"type": "box-2D", "region": "us", "url": f"https://img/{n}"}]
        net = FakeNet([(SS + "jeuRecherche.php", ss_search((225, "Sky's Quest", box(1)), (scraper.SS_PC, "Skys Quest", box(2)),
                                                           (scraper.SS_PC, "Skys Quest Deluxe", box(3)), (99999, "Skys Quest", box(4)))),
                       ("https://img/1", (200, solid((200, 0, 0)))), ("https://img/2", (200, solid((0, 0, 200)))),
                       ("https://img/", (200, solid((0, 200, 0))))])
        found = self.fetch(self.port(), net, self.signed_in()).found
        self.assertEqual(sorted(art_kinds.label(k) for k in found), ["Box art, PC, USA", "Box art, Switch, USA"])

    def test_a_port_nothing_can_be_asked_about_says_what_helps(self):
        job = self.fetch(self.port(), FakeNet([]))
        self.assertEqual(job.needs, "To get art for this port, add a free ScreenScraper account or a SteamGridDB key in Accounts")
        self.assertEqual(self.fetch(self.port_again(), FakeNet([(SS, ss_search())]), self.signed_in()).needs, "")     # signed in: it was asked
        self.assertEqual(self.fetch(self.game, FakeNet([])).needs, "")                                      # a console game was too

    def port_again(self):
        return scan_system(BY_ID["ports"], self.roms, self.labels)[0]

    def test_a_pc_game_never_gives_a_port_its_cart(self):
        from cartshelf import port_origins
        self.assertIsNone(port_origins.pick([("pc", {"names": ["Skys Quest"], "medias": []})], "Skys Quest", set()))

    def test_one_failed_picture_or_site_never_costs_the_rest(self):
        from cartshelf.scraper import ScrapeError
        net = FakeNet([(LR + "Named_Boxarts/Anguna%20%28Japan%29.png", (200, solid((0, 0, 200))))])

        def get(url):
            if "%28USA%29" in url or "screenscraper" in url:
                raise ScrapeError("network error at a site")
            return net(url)
        self.assertEqual(list(self.fetch(self.game, get, self.signed_in()).found), ["box-2D~jp"])

    def test_screenscraper_without_a_sign_in_is_off_unless_the_setting_is_on(self):
        import unittest.mock
        from types import SimpleNamespace as N
        from cartshelf.config import Config
        self.assertFalse(Config.__dataclass_fields__["poster_guest_art"].default if hasattr(Config, "__dataclass_fields__")
                         else Config.poster_guest_art)
        with unittest.mock.patch.object(Accounts, "builtin", staticmethod(lambda: ("dev", "devpw"))), \
                unittest.mock.patch.object(ArtFetch, "start", lambda self: None):
            for on in (False, True):
                app = N(accounts=Accounts(), cfg=N(poster_guest_art=on))
                self.assertEqual(scraper.fetch_art(app, self.game, art_kinds.FETCHED, self.dest, more=True).ss is not None, on)
            # the downloads' own test setting never makes the picker ask as a guest
            app = N(accounts=Accounts(), cfg=N(ss_id_only=True, poster_guest_art=False))
            self.assertIsNone(scraper.fetch_art(app, self.game, art_kinds.FETCHED, self.dest, more=True).ss)

    def test_nothing_is_written_once_cancelled(self):
        job = ArtFetch(self.game, art_kinds.FETCHED, self.dest, Accounts(), more=True, get=lambda url: (404, b""))

        def get(url):
            job.cancel()                                    # the picker closed while this one was coming in
            return 200, solid((200, 0, 0))
        job.get = job.libretro.get = get
        job.run()
        self.assertFalse(self.dest.exists())

    def test_never_more_than_the_most(self):
        medias = [{"type": "fanart", "region": "us", "url": f"https://img/{n}"} for n in range(60)]
        import random
        rnd = random.Random(1)

        def noise(url):
            import io
            s = pygame.Surface((64, 64))
            for i in range(256):
                s.fill([rnd.randrange(256) for _ in range(3)], (i % 16 * 4, i // 16 * 4, 4, 4))
            out = io.BytesIO()
            pygame.image.save(s, out, "x.png")
            return 200, out.getvalue()
        net = FakeNet([("https://api.screenscraper.fr/", ss_game(medias)), ("https://img/", noise)])
        self.assertEqual(len(self.fetch(self.game, net, self.signed_in()).found), scraper.MAX_PICTURES)

    def test_screenscraper_is_asked_for_small_pictures(self):
        self.assertIn("&maxwidth=800", scraper._smaller("https://x/api2/mediaJeu.php?a=1"))
        self.assertEqual(scraper._smaller("https://img/box"), "https://img/box")


class RowsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, name in (("nes", "Alpha.nes"), ("nes", "Beta.nes"), ("gba", "Gamma.gba"), ("ports", "Delta.sh")):
            (roms / sid).mkdir(parents=True, exist_ok=True)
            (roms / sid / name).write_text("x")
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)
        self.app.mode = "home"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def this_game(self, sid):
        app = self.app
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        return app.game, menus.this_game(app, app.game)

    def art_page(self, page):
        return next(i for i in page.items if i.label == "Download art").action()

    def test_download_arts_first_row_looks_the_game_up_again(self):
        game, page = self.this_game("nes")
        row = self.art_page(page).items[0]
        self.assertTrue(row.close)
        with mock.patch("cartshelf.scraper.ScrapeJob.start") as start:
            row.action()
        start.assert_called_once()
        job = self.app.job
        self.assertEqual((job.games, job.force, job.one), ([game], True, game))
        self.assertIn("Download art", [i.label for i in self.this_game("ports")[1].items])   # a port: looked up by its name

    def test_a_port_named_as_a_console_game_has_the_row_and_the_ports_system_row(self):
        roms = Path(self.tmp.name) / "roms" / "ports"
        (roms / "Skys Quest v017.sh").write_text("x")
        self.app.rescan()
        while self.app.scanning is not None:
            self.app._finish_scan(time.monotonic())
            time.sleep(0.01)
        ports = self.app.library["ports"]
        sky = next(g for g in ports if g.title.startswith("Skys"))
        labels = [i.label for i in menus.this_game(self.app, sky).items]
        self.assertIn("Download art", labels)
        row = self.art_page(menus.this_game(self.app, sky)).items[0]
        self.assertIn("console game", row.help)
        page = add_system.this_hideable(self.app, BY_ID["ports"])
        with mock.patch("cartshelf.scraper.ScrapeJob.start"):
            next(i for i in page.items if i.label == "Download art").action()
        self.assertEqual(sorted(g.title for g in self.app.job.games), sorted(g.title for g in ports))      # every port, by name

        self.app.job = None
        self.app._remember_asked(["one:key"])     # kept on disk at once: the next start carries on from there
        again = App(self.app.cfg, headless=True)
        self.assertIn("one:key", again._art_asked())

        self.app.job = None                       # Download art by itself: a port asked before (nothing found) once more
        self.app._art_asked_keys = {g.key for g in self.app.all_games()}
        self.app._auto_art_at, self.app.cfg.dry_run = 0, False
        self.app._store_sweep = "done"            # (saved store cards checked: test_store_cards)
        with mock.patch("cartshelf.scraper.ScrapeJob.start"):
            self.app._auto_art(1.0)
        self.assertEqual(sorted(g.title for g in self.app.job.games), sorted(g.title for g in ports))      # every port, by name

    def test_this_system_row_takes_the_systems_games_without_forcing(self):
        system = BY_ID["nes"]
        page = add_system.this_hideable(self.app, system)
        labels = [i.label for i in page.items]
        self.assertEqual(labels[-2:], ["Download art", "Hide this system"])
        with mock.patch("cartshelf.scraper.ScrapeJob.start"):
            page.items[labels.index("Download art")].action()
        self.assertEqual(sorted(g.title for g in self.app.job.games), ["Alpha", "Beta"])
        self.assertFalse(self.app.job.force)
        self.assertIsNone(self.app.job.one)

    def test_one_game_with_nothing_says_why(self):
        game, _ = self.this_game("nes")
        for errors, why, words in ((0, "no console game of that name", "No art found: no console game of that name"),
                                   (1, "", "No art found: couldn't reach the art sites"), (0, "", f"No art found for {game.title}")):
            with mock.patch("cartshelf.scraper.ScrapeJob.start"):
                art_menus.start_art(self.app, [game], True, one=game)
            p = self.app.job.progress
            p.missing, p.errors, p.why, p.finished, p.message = 1, errors, why, True, "Art: 0 new, 1 not found"
            with mock.patch.object(self.app, "notify") as notify:
                self.app._poll_background()
            self.assertEqual(notify.call_args[0][0], words)

    def test_one_game_finished_names_it_and_swaps_quietly(self):
        game, _ = self.this_game("nes")
        with mock.patch("cartshelf.scraper.ScrapeJob.start"):
            art_menus.start_art(self.app, [game], True, one=game)
        job = self.app.job
        job.progress.found, job.progress.changed, job.progress.finished, job.progress.message = 1, True, True, "Art: 1 new, 0 not found"
        with mock.patch.object(self.app, "rescan") as rescan, mock.patch.object(self.app, "_start_quiet_scan") as quiet, \
                mock.patch.object(self.app.renderer.art, "forget") as forget, mock.patch.object(self.app, "notify") as notify:
            self.app._poll_background()
        rescan.assert_not_called()
        quiet.assert_called_once()
        forget.assert_called_once_with(game.key)
        self.assertEqual(notify.call_args[0][0], f"New art for {game.title}")
        self.assertIsNone(self.app.job)


SS = "https://api.screenscraper.fr/api2/"
GC = "https://thumbnails.libretro.com/Nintendo%20-%20GameCube/Named_Boxarts/"


def ss_search(*games):
    """A jeuRecherche answer: (ScreenScraper system id, name, medias) per game."""
    import json
    return 200, json.dumps({"header": {}, "response": {"ssuser": {"id": "me"}, "jeux": [
        {"id": str(i + 1), "systeme": {"id": str(sys_id), "text": "x"}, "noms": [{"region": "us", "text": name}],
         "medias": medias} for i, (sys_id, name, medias) in enumerate(games)]}}).encode()


DISC = [{"type": "support-2D", "region": "us", "url": "https://img/disc"},
        {"type": "box-2D", "region": "us", "url": "https://img/box"}]


class PortOriginTests(unittest.TestCase):
    """Ports scrape by name, as the console game they are named after (owner 2026-12-22). Made-up game names only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        ports = self.roms / "ports"
        ports.mkdir(parents=True)
        (ports / "Skys Quest v017 (Own Port).sh").write_text('#!/bin/bash\nGAMEDIR="/$directory/ports/skyquest"\n')
        (ports / "skyquest").mkdir()
        (ports / "skyquest" / "game.iso").write_bytes(b"x" * 20000)         # its game file: a disc image
        (ports / "Moon Racer.sh").write_text("#!/bin/sh\n")                 # no game file of its own
        self.acc = Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")

    def tearDown(self):
        self.tmp.cleanup()

    def port(self, title):
        return next(g for g in scan_system(BY_ID["ports"], self.roms, self.labels) if g.title.startswith(title))

    def test_names_are_cleaned_and_compared_whole(self):
        k = port_origins.key
        self.assertEqual(port_origins.clean("Skys Quest v017 (Own Port)"), "Skys Quest")
        self.assertEqual(k("Sky's Quest"), k("Skys Quest v0.1.7 PC"))
        self.assertEqual(k("Moon Racer 64 Decomp"), "moon racer 64")
        self.assertEqual(k("Moon Racer 2 [native]"), "moon racer 2")
        games = [("gc", {"names": ["Sky's Quest Deluxe"], "medias": []}), ("n64", {"names": ["Quest"], "medias": []})]
        self.assertIsNone(port_origins.pick(games, "Skys Quest", set()))                   # never part of a name
        self.assertEqual(port_origins.hints(self.port("Skys")), {"gc", "wii", "ps2", "psp"})
        self.assertEqual(port_origins.hints(self.port("Moon")), set())

    def test_one_system_wins_the_hint_decides_between_two_and_none_means_no_guess(self):
        both = ss_search((13, "Sky's Quest", DISC), (14, "Sky's Quest", []), (16, "Sky's Quest 2", []))
        net = FakeNet([(SS + "jeuRecherche.php", both), ("https://img/disc", (200, PNG)), ("https://img/box", (200, PNG))])
        game = self.port("Skys")
        job = ScrapeJob([game], self.labels, self.acc, get=net, pause=0)
        job.run()
        self.assertEqual(job.progress.found, 1, job.progress.message)
        self.assertIn("recherche=Skys+Quest", next(c for c in net.calls if "jeuRecherche" in c))
        data = self.labels.parent
        self.assertTrue((data / "cartphotos" / "ports" / game.path.stem / "shape-gcdisc.png").is_file())   # its .iso: GameCube
        self.assertTrue((data / "boxart" / "ports" / (game.path.stem + ".png")).is_file())
        self.assertIn(PORT_ASKED + game.key, job.asked)
        self.assertTrue(any(k == "shapecart" for k, _ in self.port("Skys").choices))   # the port can show as that disc

        net2 = FakeNet([(SS + "jeuRecherche.php", ss_search((13, "Moon Racer", DISC), (14, "Moon Racer", DISC)))])
        job2 = ScrapeJob([self.port("Moon")], self.labels, self.acc, get=net2, pause=0)
        job2.run()                                                   # two systems, no game file to tell: left alone
        self.assertEqual((job2.progress.found, job2.progress.missing), (0, 1))
        self.assertFalse(any(c.startswith("https://img/") for c in net2.calls))
        self.assertFalse((data / "boxart" / "ports" / "Moon Racer.png").exists())

        net3 = FakeNet([(SS + "jeuRecherche.php", ss_search((14, "Moon Racer", [DISC[1]]))),
                        ("https://img/box", (200, JPG))])
        job3 = ScrapeJob([self.port("Moon")], self.labels, self.acc, get=net3, pause=0)
        job3.run()                                                   # one system: no hint needed
        self.assertTrue((data / "boxart" / "ports" / "Moon Racer.jpg").is_file())

    def test_the_users_own_shape_picture_stays_even_when_forced(self):
        game = self.port("Skys")
        own = self.labels.parent / "cartphotos" / "ports" / game.path.stem / "shape-disc.png"
        own.parent.mkdir(parents=True)
        own.write_bytes(PNG + b"mine")
        net = FakeNet([(SS + "jeuRecherche.php", ss_search((13, "Sky's Quest", DISC))),
                       ("https://img/disc", (200, PNG)), ("https://img/box", (200, PNG))])
        ScrapeJob([game], self.labels, self.acc, get=net, pause=0, force=True).run()
        self.assertEqual(own.read_bytes(), PNG + b"mine")
        self.assertEqual(sorted(p.name for p in own.parent.iterdir()), ["shape-disc.png"])
        self.assertNotIn("https://img/disc", net.calls)
        self.assertTrue((self.labels.parent / "boxart" / "ports" / (game.path.stem + ".png")).is_file())
        net2 = FakeNet([])
        job = ScrapeJob([game], self.labels, self.acc, get=net2, pause=0)       # not forced, both there: nothing asked
        job.run()
        self.assertEqual((net2.calls, job.progress.skipped), ([], 1))

    def test_no_account_libretro_only_on_the_hinted_systems_and_only_one(self):
        game = self.port("Skys")
        net = FakeNet([(GC + "Skys%20Quest%20%28USA%29.png", (200, JPG))])
        job = ScrapeJob([game], self.labels, Accounts(), get=net, pause=0)
        job.run()
        self.assertEqual(job.progress.found, 1, net.calls)
        self.assertTrue((self.labels.parent / "boxart" / "ports" / (game.path.stem + ".jpg")).is_file())
        self.assertFalse(any("Nintendo%2064" in c or "Nintendo_-_Nintendo_64" in c for c in net.calls))   # not hinted
        net2 = FakeNet([])
        ScrapeJob([self.port("Moon")], self.labels, Accounts(), get=net2, pause=0, auto=True).run()
        self.assertEqual(net2.calls, [])                             # by itself with no hint, no sign-in: not even asked

    def by_hand(self, title, net, one=True, acc=None):
        job = ScrapeJob([self.port(title)], self.labels, acc or Accounts(), get=net, pause=0, force=True)
        job.one = job.games[0] if one else None
        job.run()
        return job

    def test_no_hint_asked_for_by_hand_searches_every_console_by_name(self):
        """A port whose disc was unpacked and removed, and no sign-in: nothing used to be asked at all."""
        net = FakeNet([(GC + "Moon%20Racer%20%28Europe%29.png", (200, JPG))])
        job = self.by_hand("Moon", net)
        self.assertEqual((job.progress.found, job.progress.why), (1, ""), net.calls)
        self.assertTrue((self.labels.parent / "boxart" / "ports" / "Moon Racer.jpg").is_file())
        n64 = GC.replace("GameCube", "Nintendo%2064")
        both = self.by_hand("Moon", FakeNet([(GC + "Moon%20Racer%20%28USA%29.png", (200, JPG)),
                                             (n64 + "Moon%20Racer%20%28USA%29.png", (200, JPG))]))
        self.assertEqual(both.progress.found, 0)                     # two consoles: never a guess
        self.assertIn("several consoles", both.progress.why)

    def test_a_search_without_a_hint_ends_and_says_what_helps(self):
        net = FakeNet([])
        job = self.by_hand("Moon", net)
        self.assertLessEqual(len(net.calls), 2 * port_origins.WIDE_ONE)
        self.assertIn("add ScreenScraper in Accounts", job.progress.why)
        shelf = FakeNet([])
        self.by_hand("Moon", shelf, one=False)
        self.assertLessEqual(len(shelf.calls), 2 * port_origins.WIDE_SHELF)
        signed = self.by_hand("Moon", FakeNet([(SS + "jeuRecherche.php", ss_search())]), acc=self.acc)
        self.assertIn("no console game of that name", signed.progress.why)
        two = ss_search((13, "Moon Racer", DISC), (14, "Moon Racer", DISC))
        self.assertIn("several", self.by_hand("Moon", FakeNet([(SS + "jeuRecherche.php", two)]), acc=self.acc).progress.why)

    def test_an_unpacked_disc_still_names_its_console(self):
        inside = self.roms / "ports" / "moonracer" / "gamedata" / "files"
        inside.mkdir(parents=True)
        (inside / "opening.bnr").write_bytes(b"BNR1" * 1600)
        self.assertEqual(port_origins.hints(self.port("Moon")), {"gc", "wii"})
        self.assertEqual(port_origins.names_of(self.port("Moon")), ["Moon Racer"])

    def test_sp6_layout_without_a_sign_in(self):
        """SP 6 t4 (2026-12-22): title without its apostrophe, GAMEDIR="/$directory/ports/<folder>", the disc image in a
        gamefiles/ subfolder named as the dump, a gameinfo.xml and a README.md (that README once made it look like a Mega Drive
        game, and with five consoles nothing was asked)."""
        ports = self.roms / "ports"
        (ports / "Skys Quest.sh").write_text('#!/bin/bash\nGAMEDIR="/$directory/ports/skysquest"\ncd $GAMEDIR\n')
        folder = ports / "skysquest"
        (folder / "gamefiles").mkdir(parents=True)
        (folder / "gamefiles" / "Sky's Quest (USA).iso").write_bytes(b"x" * 300000)
        (folder / "gameinfo.xml").write_text("<gameList><game><path>./Skys Quest.sh</path><name>Sky&apos;s Quest</name>"
                                             "</game></gameList>")
        (folder / "README.md").write_text("# notes\n")
        game = next(g for g in scan_system(BY_ID["ports"], self.roms, self.labels) if g.path.name == "Skys Quest.sh")
        self.assertEqual(port_origins.hints(game), {"gc", "wii", "ps2", "psp"})
        self.assertEqual(port_origins.names_of(game), ["Skys Quest", "Sky's Quest"])
        net = FakeNet([(GC + "Sky%27s%20Quest%20%28USA%29.png", (200, PNG))])
        with self.assertLogs("cartshelf.port_origins", "INFO") as logs:
            job = ScrapeJob([game], self.labels, Accounts(), get=net, pause=0, force=True)
            job.run()
        self.assertEqual(job.progress.found, 1, net.calls)
        self.assertTrue((self.labels.parent / "boxart" / "ports" / "Skys Quest.png").is_file())
        line = " ".join(logs.output)
        self.assertIn("Sky's Quest (USA)", line)
        self.assertIn("1 found", line)
        self.assertNotIn("http", line)

    def sp_layout_port(self):
        """The SP 6 / SP 5 port layout: the title without its apostrophe, the name in gameinfo.xml and the dump with it."""
        ports = self.roms / "ports"
        (ports / "Skys Quest.sh").write_text('#!/bin/bash\nGAMEDIR="/$directory/ports/skysquest"\ncd $GAMEDIR\n')
        folder = ports / "skysquest"
        (folder / "gamefiles").mkdir(parents=True)
        (folder / "gamefiles" / "Sky's Quest (USA).iso").write_bytes(b"x" * 300000)
        (folder / "gameinfo.xml").write_text("<gameList><game><path>./Skys Quest.sh</path><name>Sky&apos;s Quest</name>"
                                             "</game></gameList>")
        return next(g for g in scan_system(BY_ID["ports"], self.roms, self.labels) if g.path.name == "Skys Quest.sh")

    def test_signed_in_every_spelling_is_searched(self):
        """SP 5 (2026-12-22, signed in): "0 found". Only the title was searched, the spelling with the apostrophe counted as
        the same name and skipped, and ScreenScraper's search doesn't find a name without its apostrophe."""
        game = self.sp_layout_port()
        searched = []

        def search(url):
            from urllib.parse import parse_qs, urlsplit
            name = parse_qs(urlsplit(url).query).get("recherche", [""])[0]
            searched.append(name)
            return ss_search((13, "Sky's Quest", DISC)) if "'" in name else ss_search()
        net = FakeNet([(SS + "jeuRecherche.php", search), ("https://img/", (200, PNG))])
        with self.assertLogs("cartshelf.port_origins", "INFO") as logs:
            job = ScrapeJob([game], self.labels, self.acc, get=net, pause=0, force=True)
            job.run()
        self.assertEqual(searched, ["Sky's Quest"])                          # the spelled one first: one slow search, not two
        self.assertEqual(job.progress.found, 1, net.calls)
        self.assertIn("https://img/disc", net.calls)                       # the console game's own disc scan
        self.assertNotIn("http", " ".join(logs.output))
        self.assertNotIn("pw", " ".join(logs.output))

    def test_the_poster_picker_searches_every_spelling_too(self):
        game, asked = self.sp_layout_port(), []

        class Site:
            def search(self, name):
                asked.append(name)
                return [("gc", {"names": ["Sky's Quest"], "medias": DISC})] if "'" in name else []
        self.assertEqual(port_origins.every(game, Site()), [("gc", DISC)])
        self.assertEqual(asked, ["Sky's Quest"])                            # the spelled one first: one slow search, not two

        class Plain(Site):
            def search(self, name):
                asked.append(name)
                return [("gc", {"names": ["Skys Quest"], "medias": DISC})] if "'" not in name else []
        asked.clear()
        self.assertEqual(port_origins.every(game, Plain()), [("gc", DISC)])
        self.assertEqual(asked, ["Sky's Quest", "Skys Quest"])              # and still every spelling

    def test_the_pickers_libretro_boxes_for_a_port_name_their_system(self):
        def boxes(which):
            return [(GC + f"Sky%27s%20Quest%20%28{r}%29.png", (200, solid(c, half=h))) for r, c, h in which]
        net = FakeNet(boxes((("USA", (200, 0, 0), None), ("Japan", (0, 0, 200), None))))
        with self.assertLogs("cartshelf.port_origins", "INFO"):
            job = ArtFetch(self.sp_layout_port(), art_kinds.FETCHED, self.labels.parent / "fetched", Accounts(), get=net, more=True)
            job.run()
        self.assertEqual(sorted(art_kinds.label(k) for k in job.found), ["Box art, GameCube, Japan", "Box art, GameCube, USA"])

    def test_the_log_never_says_no_sign_in_when_screenscraper_was_asked(self):
        class Bare:
            key, title, path = "ports:x.sh", "Moon Racer", Path("/nowhere/Moon Racer.sh")
        for asked in (False, True):
            with self.assertLogs("cartshelf.port_origins", "INFO") as logs:
                self.assertIsNone(port_origins.find(Bare(), None, None, asked=asked))
            self.assertEqual("no sign-in" in logs.output[0], not asked)

    def test_signed_in_with_no_match_there_libretro_still_looks(self):
        game = self.sp_layout_port()
        net = FakeNet([(SS + "jeuRecherche.php", ss_search()), (GC + "Sky%27s%20Quest%20%28USA%29.png", (200, PNG))])
        job = ScrapeJob([game], self.labels, self.acc, get=net, pause=0, force=True)
        job.run()
        self.assertEqual(job.progress.found, 1, net.calls)
        self.assertTrue((self.labels.parent / "boxart" / "ports" / "Skys Quest.png").is_file())

    def test_name_forms_for_libretro(self):
        self.assertEqual(port_origins.libretro_forms("The Sky Quest: Deep Blue"),
                         ["The Sky Quest: Deep Blue", "Sky Quest, The - Deep Blue", "The Sky Quest - Deep Blue"])
        self.assertEqual(port_origins.libretro_forms("Moon Racer"), ["Moon Racer"])

    def test_each_answer_is_kept_as_it_comes_and_a_failed_connection_is_not(self):
        """SP 6 2026-12-22: a restart mid-run asked every port again from the first."""
        from cartshelf.scraper import ScrapeError
        game, other = self.port("Skys"), self.port("Moon")
        net = FakeNet([(SS + "jeuRecherche.php", ss_search((13, "Sky's Quest", [])))])
        seen = []

        def get(url):
            if "Moon" in url:
                raise ScrapeError("network error at a site")
            return net(url)
        job = ScrapeJob([game, other], self.labels, self.acc, get=get, pause=0)
        job.on_asked = lambda keys: seen.append(list(keys))
        job.run()
        self.assertEqual(seen, [[game.key, PORT_ASKED + game.key, "ss2:" + game.key]])     # the first, as soon as it was answered
        self.assertEqual(job.progress.errors, 1)                                          # the second: asked again next time

    def test_poster_fetch_for_a_port_is_the_console_games(self):
        net = FakeNet([(SS + "jeuRecherche.php", ss_search((13, "Sky's Quest", DISC))), ("https://img/box", (200, PNG))])
        job = ArtFetch(self.port("Skys"), ["box-2D"], Path(self.tmp.name) / "poster", self.acc, get=net)
        job.run()
        self.assertEqual(list(job.found), ["box-2D"])

class DownloadNeverLooksWorse(unittest.TestCase):
    """SP 6 t5 (2026-12-22): a port's new box art (.png) replaced its old one (.jpg); until the library was scanned again the cart
    was drawn as a plain printed one, the .jpg it still pointed to being gone."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        roms, self.data = root / "roms", root / "data"
        (roms / "ports").mkdir(parents=True)
        (roms / "ports" / "Skys Quest.sh").write_text("x")
        pygame.init()
        self.old = self.picture(self.data / "boxart" / "ports" / "Skys Quest.jpg", (200, 40, 40))
        cfg = load_config(str(roms), str(self.data), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)
        self.game = next(g for g in self.app.all_games() if g.system.id == "ports")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    @staticmethod
    def picture(path, colour):
        s = pygame.Surface((512, 720))
        s.fill(colour)
        path.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(s, str(path))
        return path

    def middle(self, game):
        art = self.app.renderer.art
        art.forget(game.key)
        for _ in range(300):                      # (the label may come from the loading thread)
            surf = art._base(game)
            if not art.loader.pending():
                break
            time.sleep(0.01)
        art.forget(game.key)
        surf = art._base(game)
        return tuple(surf.get_at((surf.get_width() // 2, surf.get_height() // 2)))[:3]

    def test_old_jpg_and_new_png_side_by_side_and_the_jpg_gone_before_a_rescan(self):
        from cartshelf.scraper import save_label
        self.assertEqual(self.game.label, self.old)
        old = self.middle(self.game)
        self.assertGreater(old[0], 150)                                       # the old picture (red)
        new = self.picture(self.data / "new.png", (40, 200, 40)).read_bytes()
        shutil.copy(self.old, self.data / "kept.jpg")
        save_label(self.app.cfg.labels_dir, self.game, new, "art")           # the download: .png in, .jpg out
        self.assertFalse(self.old.exists())
        got = self.middle(self.game)                                         # the library still says .jpg
        self.assertGreater(got[1], 150, got)                                 # the new picture (green), never a plain cart
        self.after_the_rescan()
        shutil.copy(self.data / "kept.jpg", self.old)                        # both side by side, the library on the .png
        self.game.label = self.old.with_suffix(".png")
        self.assertGreater(self.middle(self.game)[1], 150)

    def after_the_rescan(self):
        """The rescan's own path (SP 6 t5: the plain cart still showed 14 s after "background rescan: 1 games changed"): that line
        comes when the library is swapped and the game's picture forgotten, but the shelves keep the old game (the .jpg) until
        their own step, a quiet moment or more later, so the picture is drawn again from the old game first; nothing forgets it
        after the shelves step. Every draw on the way must be the new picture."""
        app, art = self.app, self.app.renderer.art
        app._quiet_ok = lambda: True
        app._start_quiet_scan()
        for _ in range(500):
            if app._quiet["done"]:
                break
            time.sleep(0.01)
        app._finish_quiet_scan()                                           # the library swapped in, the shelves not yet
        self.assertTrue(app._quiet_steps)
        self.assertEqual(self.game.label.suffix, ".jpg")                   # the shelf's old game
        self.assertGreater(self.drawn(self.game)[1], 150)
        while app._quiet_steps:
            app._finish_quiet_scan()
        game = next(g for s in app.shelves for g in s.games if g.key == self.game.key)
        self.assertEqual(game.label.suffix, ".png")                        # the shelves' new game
        self.assertGreater(self.drawn(game)[1], 150)                       # not a plain cart kept from before

    def drawn(self, game):
        """The picture as the shelf gets it next (no forget)."""
        art = self.app.renderer.art
        for _ in range(300):
            surf = art._base(game)
            if not art.loader.pending():
                break
            time.sleep(0.01)
        surf = art._base(game)
        return tuple(surf.get_at((surf.get_width() // 2, surf.get_height() // 2)))[:3]


class FirstArtShowsAtOnce(unittest.TestCase):
    """SP 5 s5 (2026-12-22): a port with no picture at all (its printed card) got its first box art and a first disc scan; the
    printed card stayed for 80 s after "New art", scrolling away and back too, until a restart. The shelf must draw what a restart
    draws once the rescan is in: a first picture, a first shape, or both; a port or a console game."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.data = root / "roms", root / "data"
        (self.roms / "ports").mkdir(parents=True)
        (self.roms / "ports" / "Skys Quest.sh").write_text("x")
        (self.roms / "nes").mkdir()
        (self.roms / "nes" / "Moon Racer (USA).nes").write_bytes(b"x" * 64)
        pygame.init()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self):
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        return App(cfg, headless=True)

    @staticmethod
    def png(colour, size=(512, 720)):
        s = pygame.Surface(size)
        s.fill(colour)
        import io
        out = io.BytesIO()
        pygame.image.save(s, out, "png")
        return out.getvalue()

    @staticmethod
    def drawn(app, key):
        art = app.renderer.art
        game = next(g for sh in app.shelves for g in sh.games if g.key == key)
        for _ in range(300):
            art._base(game)
            if not art.loader.pending():
                break
            time.sleep(0.01)
        surf = art._base(game)
        return surf.get_size(), pygame.image.tostring(surf, "RGBA")

    def check(self, system, box, shape):
        from cartshelf.scraper import save_label, kind_dir
        from cartshelf.library import rom_stem
        app = self.app()
        game = next(g for g in app.all_games() if g.system.id == system)
        key = game.key
        before = self.drawn(app, key)                                    # its printed card, kept by the art cache
        labels = app.cfg.labels_dir
        if box:
            save_label(labels, game, self.png((40, 200, 40)), "art")
        if shape:
            folder = kind_dir(labels, "cart") / system / rom_stem(game.path)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "shape-gcdisc.png").write_bytes(self.png((40, 40, 200), (512, 512)))
        app.renderer.art.forget(key)                                     # as the one-game job's end does
        app._quiet_ok = lambda: True
        app._start_quiet_scan()
        for _ in range(500):
            if app._quiet["done"]:
                break
            time.sleep(0.01)
        app._finish_quiet_scan()
        self.drawn(app, key)                                             # drawn between the swap and the shelves step
        while app._quiet_steps:
            app._finish_quiet_scan()
            self.drawn(app, key)
        now = self.drawn(app, key)
        restart = self.drawn(self.app(), key)
        self.assertNotEqual(restart, before)                             # (the download did change what a restart shows)
        self.assertEqual(now[0], restart[0])
        self.assertTrue(now[1] == restart[1], "the shelf still draws the old picture")

    def test_port_first_picture(self):
        self.check("ports", box=True, shape=False)

    def test_port_first_shape(self):
        self.check("ports", box=False, shape=True)

    def test_port_first_picture_and_shape(self):
        self.check("ports", box=True, shape=True)

    def test_console_game_first_picture(self):
        self.check("nes", box=True, shape=False)


if __name__ == "__main__":
    unittest.main()
