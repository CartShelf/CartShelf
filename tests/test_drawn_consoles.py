"""Systems page: CartShelf's code-drawn console icons (assets/consoles_drawn, Shell Studio) replace
the AI badges (owner, 2026-11-21). Order: own pictures > drawn icon > badge > code drawing."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.consoles import BASE_H, ConsoleCache  # noqa: E402

RED, GREEN, BLUE = (200, 0, 0), (0, 200, 0), (0, 0, 200)


def picture(folder, sid, colour, size=(60, 40)):
    folder.mkdir(parents=True, exist_ok=True)
    s = pygame.Surface(size, pygame.SRCALPHA)
    s.fill(colour + (255,))
    pygame.image.save(s, str(folder / f"{sid}.png"))


def badge(colour):
    def make(sid):
        s = pygame.Surface((BASE_H, BASE_H), pygame.SRCALPHA)
        s.fill(colour + (255,))
        return s
    return make


class DrawnConsoleTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def centre(self, cache, sid):
        s = cache._base(sid)
        return s.get_at((s.get_width() // 2, s.get_height() // 2))[:3]

    def test_moving_needs_two_smooth_resizes_a_console_ever(self):
        """SP 6 0.9.18 t2: every 24 px step on the way was its own, and many systems pushed each other out of the kept ones."""
        from cartshelf import art
        cache = ConsoleCache([], [], badge(RED))
        ids = [f"s{i}" for i in range(50)]
        self.addCleanup(art.DRAFT.__setitem__, 0, False)
        for turn in range(2):
            art.STATS["resize"] = 0
            for sid in ids:
                for h in range(100, 164, 4):
                    art.DRAFT[0] = h not in (100, 160)
                    dim = h < 130
                    art.EXACT_LEFT[0] = 2
                    self.assertEqual(cache.get(sid, h, dim, rest=100 if dim else 160).get_height(), h)
            self.assertEqual(art.STATS["resize"], 100 if turn == 0 else 0)

    def test_drawn_icon_beats_the_badge_and_keeps_its_shape(self):
        drawn = self.root / "drawn"
        picture(drawn, "gb", GREEN, (40, 66))
        cache = ConsoleCache([], [], badge(RED), drawn=[drawn])
        self.assertEqual(self.centre(cache, "gb"), GREEN)
        self.assertAlmostEqual(cache.aspect("gb"), 40 / 66, places=2)
        self.assertEqual(self.centre(cache, "nes"), RED)          # no drawn icon yet: the badge

    def test_own_pictures_still_come_first(self):
        drawn, own = self.root / "drawn", self.root / "own"
        picture(drawn, "gb", GREEN)
        picture(own, "gb", BLUE)
        cache = ConsoleCache([], [own], badge(RED), drawn=[drawn])
        self.assertEqual(self.centre(cache, "gb"), BLUE)

    def test_private_folder_then_public_and_a_broken_file_falls_through(self):
        private, public = self.root / "private", self.root / "public"
        picture(public, "gb", BLUE)
        picture(public, "nes", BLUE)
        picture(private, "nes", GREEN)
        private.mkdir(exist_ok=True)
        (private / "gb.png").write_bytes(b"not a png")
        cache = ConsoleCache([], [], badge(RED), drawn=[private, public])
        self.assertEqual(self.centre(cache, "nes"), GREEN)
        self.assertEqual(self.centre(cache, "gb"), BLUE)
        (public / "gb.png").write_bytes(b"broken too")
        cache.forget("gb")
        self.assertEqual(self.centre(cache, "gb"), RED)          # unreadable everywhere: the badge

    def test_renderer_reads_assets_consoles_drawn(self):
        from cartshelf.app import App
        from cartshelf.config import PROJECT_ROOT, load_config
        roms = self.root / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        cfg = load_config(str(roms), str(self.root / "data"), dry_run=True, windowed=True)
        app = App(cfg, headless=True)
        cache = app.renderer.make_consoles()
        self.assertEqual(cache.drawn, [PROJECT_ROOT / "assets" / "consoles_drawn"])   # one set, every build
        self.assertIsNone(cache.badge)                                # the AI badges are gone
        self.assertEqual(cache.dirs, [])
        from cartshelf.consoles import ICON_OF
        from cartshelf.systems import SYSTEMS
        for s in SYSTEMS:                     # every system has a drawn icon (its own, a shared one, or a stand-in's until its own is drawn)
            name = ICON_OF.get(s.id, s.id)
            self.assertTrue((PROJECT_ROOT / "assets" / "consoles_drawn" / f"{name}.png").is_file(), s.id)
            self.assertEqual(cache.aliases.get(s.id, s.id), name, s.id)

    def test_own_pictures_still_work_through_the_renderer(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        roms = self.root / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        cfg = load_config(str(roms), str(self.root / "data"), dry_run=True, windowed=True)
        app = App(cfg, headless=True)
        picture(self.root / "data" / "consoles", "gb", BLUE)
        app.set_console_art("own")
        self.assertEqual(self.centre(app.renderer.consoles, "gb"), BLUE)
        self.assertEqual(app.toast[0], "Own pictures: 1 of 1 systems")
        app.set_console_art("cartshelf")
        self.assertNotEqual(self.centre(app.renderer.consoles, "gb"), BLUE)


if __name__ == "__main__":
    unittest.main()
