"""The user's own art options survive the CartShelf-only wording change (owner, 2026-11-22).

Only OUR built-in drawn art lost the real console names; everything the user brings or chooses must work
exactly as before: Skraper / scraped cart photos ("Cart pictures"), their own label pictures, their own console
pictures, and the Cart Editor's colours, finishes and shapes (per game and per shelf).
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import art, consoles, shapes, shells, systems  # noqa: E402


def a_game(key="nes:game.zip", system_id="nes", choices=(), label=None, label_kind=None):
    system = next(s for s in systems.SYSTEMS + systems.PC_SYSTEMS if s.id == system_id)
    return SimpleNamespace(key=key, system=system, choices=list(choices), label=label, label_kind=label_kind)


def a_theme(games=None, shelves=None):
    return SimpleNamespace(cart_games=games or {}, cart_systems=shelves or {})


class ScrapedAndOwnLabelsTests(unittest.TestCase):
    def setUp(self):
        self.was = art.CART_PHOTOS["on"]
        self.photo = Path("roms/nes/media/cartphotos/game.png")
        self.scan = Path("roms/nes/media/labels/game.png")
        self.game = a_game(choices=[("cart", self.photo), ("label", self.scan)], label=self.photo, label_kind="cart")

    def tearDown(self):
        art.use_cart_photos(self.was)

    def test_cart_pictures_option_scraped_cart_photo_wins_when_on(self):
        art.use_cart_photos(True)
        self.assertEqual(art.label_choice(a_theme(), self.game), ("cart", self.photo))

    def test_cart_pictures_option_off_uses_the_next_best_picture_on_our_cart(self):
        art.use_cart_photos(False)
        self.assertEqual(art.label_choice(a_theme(), self.game), ("label", self.scan))

    def test_the_users_own_label_choice_in_the_cart_editor_wins(self):
        art.use_cart_photos(True)
        theme = a_theme({self.game.key: {"label": str(self.scan)}})
        self.assertEqual(art.label_choice(theme, self.game), ("label", self.scan))
        theme = a_theme({self.game.key: {"label": "text"}})                  # their printed label
        self.assertEqual(art.label_choice(theme, self.game), ("text", None))


class OwnConsolePicturesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))

    def test_the_users_own_console_picture_wins_over_our_drawn_icon(self):
        drawn = ROOT / "assets" / "consoles_drawn"
        self.assertTrue((drawn / "gb.png").is_file())
        with tempfile.TemporaryDirectory() as tmp:
            own = pygame.Surface((60, 100), pygame.SRCALPHA)
            own.fill((255, 0, 0, 255))
            pygame.image.save(own, str(Path(tmp) / "gb.png"))
            with_own = consoles.ConsoleCache(own=[tmp], drawn=[drawn]).get("gb", 100)
            ours = consoles.ConsoleCache(own=[], drawn=[drawn]).get("gb", 100)
        def red(img):                           # scaled smoothly, so pure red may come back as 253
            w, h = img.get_size()
            r, g, b = tuple(img.get_at((w // 2, h // 2)))[:3]
            return r > 240 and g < 15 and b < 15
        self.assertTrue(red(with_own))          # theirs
        self.assertFalse(red(ours))             # ours when they have none


class CartEditorChoicesTests(unittest.TestCase):
    def test_colour_and_finish_per_game_and_per_shelf_still_resolve(self):
        game = a_game()
        self.assertEqual(shells.resolve(a_theme(), game), ("original", "solid"))
        theme = a_theme({game.key: {"colour": "#ff8800", "finish": "glitter"}})
        self.assertEqual(shells.resolve(theme, game), ("#ff8800", "glitter"))
        theme = a_theme(shelves={"nes": {"colour": "#2244aa", "finish": "clear"}})
        self.assertEqual(shells.resolve(theme, game), ("#2244aa", "clear"))

    def test_shape_per_game_and_per_shelf_still_resolve(self):
        game = a_game(key="ports:game.sh", system_id="ports")
        self.assertIn("snes", art.MEDIA)
        self.assertEqual(shapes.shape_for(a_theme(), game), game.system.media)
        self.assertEqual(shapes.shape_for(a_theme(shelves={"ports": {"shape": "snes"}}), game), "snes")
        theme = a_theme({game.key: {"shape": "gb"}}, {"ports": {"shape": "snes"}})
        self.assertEqual(shapes.shape_for(theme, game), "gb")                 # the game's own wins

    def test_an_old_game_case_choice_falls_back_to_the_systems_own_shape(self):
        # owner, 2026-11-22: no game cases any more (carts and discs only); configs saved before keep working
        game = a_game(key="ports:game.sh", system_id="ports")
        for case in ("ps2case", "gccase", "xboxcase", "wiiucase", "ps3case", "switchcase"):
            self.assertNotIn(case, art.MEDIA, case)
            self.assertNotIn(case, dict(shapes.choices()), case)
            self.assertEqual(shapes.shape_for(a_theme({game.key: {"shape": case}}), game), game.system.media)
            self.assertEqual(shapes.shape_for(a_theme(shelves={"ports": {"shape": case}}), game), game.system.media)


if __name__ == "__main__":
    unittest.main()
