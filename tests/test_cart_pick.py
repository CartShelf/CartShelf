"""This game > Download art > Choose a picture: the poster picker's search for a game's cart (owner 2026-12-24). A fake fetch; made-up names."""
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

from cartshelf import art, cart_pick, poster_pick, scraper  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.test_sgdb_art import png  # noqa: E402


class Fetch:
    """A finished fetch that had put these pictures into the folder: {name: (size, number)}."""
    pictures = {"sgdb-grid": ((600, 900), 1), "sgdb-wide": ((920, 430), 2), "sgdb-square": ((512, 512), 3), "sgdb-square~2": ((512, 512), 4)}

    def __init__(self, dest):
        import io
        self.found, self.full, self.message, self.needs, self.fan_made, self.finished = {}, {}, "", "", None, True
        dest.mkdir(parents=True, exist_ok=True)
        for name, (size, n) in self.pictures.items():
            img = pygame.transform.scale(pygame.image.load(io.BytesIO(png(n))), size)
            self.found[name] = dest / (name + ".png")
            pygame.image.save(img, str(self.found[name]))

    def cancel(self):
        pass


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "roms" / "gb").mkdir(parents=True)
        (root / "roms" / "gb" / "Sky Quest (USA).gb").write_bytes(b"x" * 64)
        cfg = load_config(str(root / "roms"), str(root / "data"), dry_run=True, windowed=True, profile="rg34xx-sp")
        self.app = App(cfg, headless=True)
        self.until(lambda: any(s.games for s in self.app.shelves))
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.system is not None and s.games))
        self.game = self.app.game
        self.fetched = poster_pick.fetch_dir(cfg.data_dir, self.game.key)
        patch = mock.patch.object(scraper, "fetch_art", lambda app, game, kinds, dest, more=False, fan_made_kinds=None: Fetch(dest))
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def until(self, done):
        end = time.time() + 20
        while not done():
            self.assertLess(time.time(), end)
            self.app.step()
            time.sleep(0.005)

    def open(self):
        cart_pick.menu(self.app, self.game).items[1].action()
        self.until(lambda: self.app.poster_pick.cands and not self.app.poster_pick.busy)
        return self.app.poster_pick

    def test_only_pictures_that_fit_the_label_and_only_the_one_picked_stays(self):
        flow = self.open()
        names = [Path(c[1]).stem for c in flow.cands]
        self.assertIn("sgdb-square", names)
        self.assertNotIn("sgdb-wide", names)                     # (a Game Boy label is nearly square)
        flow.sel = names.index("sgdb-square")
        poster_pick.action(self.app, "a")
        self.until(lambda: self.app.poster_pick is None)
        kind, path = art.label_choice(self.app.theme, self.game)
        self.assertEqual((kind, path.parent), ("alt", Path(self.tmp.name) / "data" / "altart" / "gb" / "Sky Quest (USA)"))
        w, h = pygame.image.load(str(path)).get_size()
        lw, lh = art.label_size("gb", art.BASE_H)
        self.assertAlmostEqual(w / h, lw / lh, delta=0.02)
        self.assertFalse(self.fetched.exists())
        self.assertIsNone(self.app.desk_editor)
        return path

    def test_the_next_pick_replaces_the_first_and_survives_a_rescan(self):
        first = self.test_only_pictures_that_fit_the_label_and_only_the_one_picked_stays()
        flow = self.open()
        flow.sel = next(i for i, c in enumerate(flow.cands) if Path(c[1]).stem == "sgdb-square~2")
        poster_pick.action(self.app, "a")
        self.until(lambda: self.app.poster_pick is None)
        self.app.rescan()
        self.until(lambda: self.app.scanning is None and self.app._quiet is None)
        game = next(g for s in self.app.shelves if s.system is not None for g in s.games)
        path = art.label_choice(self.app.theme, game)[1]
        self.assertNotEqual(path, first)
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_b_leaves_everything_as_it_was(self):
        was = self.game.choices, art.label_choice(self.app.theme, self.game)
        self.open()
        poster_pick.action(self.app, "b")
        self.assertIsNone(self.app.poster_pick)
        self.assertEqual((self.game.choices, art.label_choice(self.app.theme, self.game)), was)
        self.assertFalse(self.fetched.exists())

    def test_every_cart_shape_can_be_filled_by_some_type(self):
        for media in art.MEDIA:
            self.assertTrue(poster_pick.fan_made_kinds(cart_pick.label_shape(media)), media)

    def test_nothing_found_says_so_and_a_looks_again(self):
        with mock.patch.object(Fetch, "pictures", {}):
            cart_pick.start(self.app, self.game)
            self.until(lambda: not self.app.poster_pick.busy)
            self.app.step()
            with mock.patch.object(poster_pick, "_get_more") as again:
                poster_pick.action(self.app, "a")
            again.assert_called_once()


if __name__ == "__main__":
    unittest.main()
