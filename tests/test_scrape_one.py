"""Download art for one game (This game) or one system (This system), and ArtFetch: one game's pictures on demand (posters).
Owner 2026-12-21. Fake network only."""
import os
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
from cartshelf.scraper import Accounts, ArtFetch  # noqa: E402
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

    def test_this_game_has_one_press_download_art_that_looks_the_game_up_again(self):
        game, page = self.this_game("nes")
        row = next(i for i in page.items if i.label == "Download art")
        self.assertTrue(row.close)
        with mock.patch("cartshelf.scraper.ScrapeJob.start") as start:
            row.action()
        start.assert_called_once()
        job = self.app.job
        self.assertEqual((job.games, job.force, job.one), ([game], True, game))
        self.assertNotIn("Download art", [i.label for i in self.this_game("ports")[1].items])   # ports keep their own art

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

    def test_one_game_finished_names_it_and_swaps_quietly(self):
        game, _ = self.this_game("nes")
        with mock.patch("cartshelf.scraper.ScrapeJob.start"):
            art_menus.start_art(self.app, [game], True, one=game)
        job = self.app.job
        job.progress.found, job.progress.finished, job.progress.message = 1, True, "Art: 1 new, 0 not found"
        with mock.patch.object(self.app, "rescan") as rescan, mock.patch.object(self.app, "_start_quiet_scan") as quiet, \
                mock.patch.object(self.app.renderer.art, "forget") as forget, mock.patch.object(self.app, "notify") as notify:
            self.app._poll_background()
        rescan.assert_not_called()
        quiet.assert_called_once()
        forget.assert_called_once_with(game.key)
        self.assertEqual(notify.call_args[0][0], f"New art for {game.title}")
        self.assertIsNone(self.app.job)


if __name__ == "__main__":
    unittest.main()
