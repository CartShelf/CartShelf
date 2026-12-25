"""Download art's last source: one SteamGridDB picture for a cart without a real scan (owner 2026-12-24). A fake network; made-up names."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import app as app_mod, art, label_fill, poster_pick, scraper, sgdb_art  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.scraper import SGDB_ASKED, Accounts, ScrapeJob  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402
from tests.test_scrape_one import DISC, SS, ss_search  # noqa: E402
from tests.test_scraper import PNG, FakeNet  # noqa: E402
from tests.test_sgdb_art import KEY, Net, item  # noqa: E402

LR = "https://thumbnails.libretro.com/Nintendo%20-%20Nintendo%2064/Named_Boxarts/"


class Tests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        for name in ("n64/Sky Quest (USA).z64", "n64/Moon Racer (USA).z64", "ports/Skys Quest.sh"):
            (self.roms / name).parent.mkdir(parents=True, exist_ok=True)
            (self.roms / name).write_bytes(b"x" * 64)
        self.site = Net(games=[{"id": 1, "name": "Sky Quest"}, {"id": 1, "name": "Skys Quest"}], grids=[item(n) for n in range(1, 30)])
        for name, value in (("http_get", self.site), ("API_GAP", 0), ("IMAGE_GAP", 0)):
            p = mock.patch.object(sgdb_art, name, value)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def games(self, system="n64"):
        return scan_system(BY_ID[system], self.roms, self.labels)

    def game(self, title, system="n64"):
        return next(g for g in self.games(system) if g.title.startswith(title))

    def job(self, games, net=None, one=False, **more):
        job = ScrapeJob(games, self.labels, Accounts(sgdb_key=KEY, **more.pop("acc", {})), get=net or FakeNet([]), pause=0, **more)
        job.one = games[0] if one else None
        job.run()
        return job

    def best(self, title, system="n64"):
        return label_fill.label(self.game(title, system))

    def test_a_whole_shelf_gets_one_picture_for_each_game_without_any(self):
        job = self.job(self.games(), FakeNet([(LR + "Moon%20Racer%20%28USA%29.png", (200, PNG))]))
        self.assertEqual((job.progress.found, job.progress.missing), (2, 0))
        self.assertIsNone(self.best("Moon"))                              # box art was found: nothing asked for it
        path = self.best("Sky")
        self.assertEqual(art.label_choice(None, self.game("Sky")), ("alt", path))
        self.assertEqual(len(list(path.parent.iterdir())), 1)
        w, h = pygame.image.load(str(path)).get_size()
        lw, lh = art.label_size("n64", art.BASE_H)
        self.assertAlmostEqual(w / h, lw / lh, delta=0.02)
        self.assertFalse([p for p in (self.labels.parent / "posters" / "fetched").iterdir()])
        pictures = [u for u, _h in self.site.calls if not u.startswith(sgdb_art.API)]
        self.assertLessEqual(len(pictures), label_fill.LOOK + 1)
        self.assertNotIn(KEY, " ".join(u for u, _h in self.site.calls))
        n = len(self.site.calls)
        self.job(self.games())                                            # again: it has one now
        self.assertEqual(len(self.site.calls), n)

    def test_one_game_by_hand_gets_it_over_box_art_never_over_a_real_scan(self):
        box = [(LR + "Sky%20Quest%20%28USA%29.png", (200, PNG))]
        self.job([self.game("Sky")], FakeNet(box))
        self.assertIsNone(self.best("Sky"))
        job = self.job([self.game("Sky")], FakeNet(box), one=True, force=True)
        self.assertTrue(job.progress.changed)
        self.assertEqual(art.label_choice(None, self.game("Sky")), ("alt", self.best("Sky")))
        again = self.job([self.game("Sky")], FakeNet(box), one=True, force=True)
        self.assertFalse(again.progress.changed)                          # the same picture: said so
        scraper.save_label(self.labels, self.game("Sky"), PNG + b"scan", "label")
        self.assertEqual(art.label_choice(None, self.game("Sky"))[0], "label")
        n = len(self.site.calls)
        self.job([self.game("Sky")], FakeNet(box), one=True, force=True)
        self.assertEqual(len(self.site.calls), n)

    def test_a_port_without_its_real_disc_gets_a_label_and_the_real_one_wins(self):
        port = self.game("Skys", "ports")
        self.assertEqual(self.job([port], one=True, force=True).progress.found, 1)
        self.assertEqual(art.label_choice(None, self.game("Skys", "ports"))[0], "alt")
        acc = {"ss_devid": "d", "ss_devpassword": "p", "ss_user": "me", "ss_password": "pw"}
        net = FakeNet([(SS + "jeuRecherche.php", ss_search((13, "Skys Quest", DISC))), ("https://img/", (200, PNG))])
        n = len(self.site.calls)
        self.job([self.game("Skys", "ports")], net, one=True, force=True, acc=acc)
        self.assertEqual(len(self.site.calls), n)
        self.assertTrue(list((self.labels.parent / "cartphotos" / "ports" / "Skys Quest").glob("shape-gcdisc.*")))

    def test_another_cart_shape_does_not_use_it(self):
        self.job([self.game("Sky")])
        game = self.game("Sky")
        game.system = N(**{**{k: getattr(game.system, k) for k in ("id", "short", "name")}, "media": "disc"})
        self.assertIsNone(label_fill.label(game))

    def test_a_refused_key_or_too_many_requests_ends_it_for_the_run(self):
        for status, words in ((401, "refused the key"), (429, "too many requests")):
            self.site.status, self.site.calls[:] = status, []
            job = self.job(self.games())
            self.assertEqual(len(self.site.calls), 1)
            self.assertIn(words, job.progress.why)
            self.assertFalse([k for k in job.asked if k.startswith(SGDB_ASKED)])

    def test_by_itself_a_game_asked_before_is_only_asked_here(self):
        net, game = FakeNet([]), self.game("Sky")
        job = self.job([game], net, auto=True, ss_asked={game.key})
        self.assertEqual((net.calls, job.progress.found), ([], 1))
        self.assertEqual(job.asked, [SGDB_ASKED + game.key])

    def test_a_broken_picture_does_not_end_the_run(self):
        with mock.patch("cartshelf.cart_pick.cut", side_effect=pygame.error("broken")):
            job = self.job(self.games())
        self.assertEqual((job.progress.done, job.progress.found, job.progress.missing), (2, 0, 2))

    def test_a_nearly_full_card_stops_it(self):
        with mock.patch("shutil.disk_usage", return_value=N(free=scraper.LEAST_FREE - 1)):
            job = self.job(self.games())
        self.assertEqual((job.progress.message, self.site.calls), (scraper.CARD_FULL, []))

    def test_without_a_key_nothing_is_asked(self):
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=FakeNet([]), pause=0)
        job.run()
        self.assertEqual((job.sgdb, self.site.calls), (None, []))

    def test_the_words_when_the_cart_looks_the_same(self):
        game = self.game("Sky")
        app = N(theme=N(cart_games={}))
        say = app_mod.App._new_art_words
        self.assertIn("No better art", say(app, game, N(changed=False)))
        self.assertEqual(say(app, game, N(changed=True)), "New art for Sky Quest")
        app.theme.cart_games[game.key] = {"label": "text"}
        self.assertIn("you picked stays", say(app, game, N(changed=True)))


if __name__ == "__main__":
    unittest.main()
