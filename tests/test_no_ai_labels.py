"""Firefly removal (owner, 2026-11-21): the art choices say "CartShelf", never "Adobe AI art";
the unused AI logo is gone. Saved setting values ("retroshelf", "skraper", "own") are unchanged."""  # RENAME-STEP2
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class NoAiLabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def item(self, label):
        from cartshelf import menus
        return menus.find_item(self.app, label)

    def test_picture_choices_are_named_cartshelf(self):
        cart = self.item("Cart pictures")
        self.assertEqual(cart.options, [("skraper", "Your own pictures"), ("cartshelf", "CartShelf")])
        console = self.item("Console pictures")
        self.assertEqual(console.options, [("cartshelf", "CartShelf"), ("own", "Your own pictures")])
        for it in (cart, console):
            self.assertNotIn("Adobe", it.help)
            self.assertNotIn("Firefly", it.help)

    def test_owner_guide_and_unused_logo(self):
        guide = (ROOT / "Nicer pictures.txt").read_text(encoding="utf-8")
        self.assertNotIn("Adobe AI art", guide)
        self.assertFalse((ROOT / "assets" / "scenes" / "logo.png").exists())


    def test_no_ai_pictures_left_and_nothing_loads_them(self):
        """Owner, 2026-11-21: all Adobe Firefly art removed (badges, console pictures, scenes)."""
        self.assertFalse((ROOT / "assets" / "consoles").exists() and any((ROOT / "assets" / "consoles").iterdir()))
        self.assertFalse((ROOT / "assets" / "scenes").exists() and any((ROOT / "assets" / "scenes").iterdir()))
        for py in (ROOT / "cartshelf").rglob("*.py"):
            code = py.read_text(encoding="utf-8")
            for name in ('"scenes"', "splash.png\"", "studio.png", "badge.png"):
                if name == "splash.png\"" and py.name == "app.py":
                    continue   # the owner's own <data_dir>/splash.png is still offered
                self.assertNotIn(name, code, f"{py.name} still names {name}")

    def test_cart_editor_backdrop_is_drawn_in_code_and_follows_the_theme(self):
        """The Cart / Console Editor show the user's current background (owner 2026-11-26: "like today"); no file read."""
        import pygame
        from unittest import mock
        from cartshelf import scene, studio
        from cartshelf.theme import Theme
        studio._mat_cache.clear()
        try:
            with mock.patch("pygame.image.load", side_effect=AssertionError("a file was read")):
                a = studio.mat(720, 480, panel=True, style="walnut")
                self.assertIs(studio.mat(720, 480, panel=True, style="dark"), a)            # an old "dark" is ignored
                scene.follow(Theme(scene="desk", desk_style="blueprint"))
                b = studio.mat(720, 480, panel=True)
        finally:
            scene.follow(Theme())
            studio._mat_cache.clear()
        self.assertNotEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"))
        self.assertNotEqual(a.get_at((200, 240))[:3], studio.MAT)    # not the plain-mat fallback

    def test_backdrop_setting_is_gone(self):
        """Owner, 2026-11-26: start-up and loading are always the walnut desk, the editors follow the Theme: no Backdrop row."""
        from cartshelf import menus, scene
        self.assertNotIn("Backdrop", [i.label for i in menus.look(self.app).items])
        self.assertIs(scene.backdrop(720, 480, "dark"), scene.backdrop(720, 480, "walnut"))     # a value saved before: ignored


if __name__ == "__main__":
    unittest.main()
