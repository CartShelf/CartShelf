"""3D-turning carts (tilt3d.py, 2026-12-19): the picked cart rests face-on (owner), nothing runs at rest, turns are cached."""
import os
import random
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import tilt3d  # noqa: E402


class Tilt3D(unittest.TestCase):
    def setUp(self):
        tilt3d.clear()

    def test_the_picked_cart_rests_face_on(self):
        self.assertEqual(tilt3d.angles(0.0, 0.0), (0.0, 0.0))

    def test_it_swings_in_and_leans_while_the_camera_moves(self):
        yaw, pitch = tilt3d.angles(0.0, 0.6)
        self.assertNotEqual(yaw, 0.0)
        self.assertLess(tilt3d.angles(1.0, 0.6)[0], tilt3d.angles(1.0, 0.0)[0])

    def test_neighbours_face_the_middle(self):
        self.assertLess(tilt3d.angles(1.0, 0.0)[0], 0)
        self.assertGreater(tilt3d.angles(-1.0, 0.0)[0], 0)

    def test_one_new_turn_a_frame_at_most(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        tilt3d.new_frame()
        tilt3d.turned(s, "a", "gba", 10.0, 0.0)
        self.assertIsNone(tilt3d.turned(s, "b", "gba", 10.0, 0.0))  # over budget, nothing kept for b: drawn flat
        near = tilt3d.turned(s, "a", "gba", 20.0, 0.0)              # over budget: a's nearest kept angle
        self.assertIsNot(near, s)
        self.assertEqual(len(tilt3d._cache), 1)

    def test_the_outline_keeps_every_step_and_corner(self):
        # the sides hang on the outline: a cut corner lets the shelf show through beside the front (0.9.18's GBA shoulders)
        surf = pygame.Surface((200, 190), pygame.SRCALPHA)
        surf.fill((90, 90, 90, 255), (0, 0, 200, 40))
        surf.fill((90, 90, 90, 255), (12, 40, 176, 150))
        pts = [((x + 0.5) * 200, (y + 0.5) * 190) for x, y in tilt3d.outline_of(surf)]
        for corner in ((0, 0), (200, 0), (200, 40), (188, 40), (188, 190), (12, 190), (12, 40), (0, 40)):
            self.assertLess(min(max(abs(x - corner[0]), abs(y - corner[1])) for x, y in pts), 2, corner)
        self.assertLess(len(pts), 20)           # straight runs cost no extra sides

    def test_a_photos_ragged_edge_costs_no_more_than_a_drawn_cart(self):
        # a cut-out photo's edge has a step at nearly every pixel: hundreds of sides, drawn in every frame (SP 5 2026-12-22, N64 shelf)
        rng = random.Random(3)
        surf = pygame.Surface((270, 190), pygame.SRCALPHA)
        surf.fill((90, 90, 90, 255))
        for i in range(190):
            for x, y in ((rng.randrange(3), i), (269 - rng.randrange(3), i), (i, rng.randrange(3)), (i + 80, 189 - rng.randrange(3))):
                for d in range(3):
                    if rng.random() < .6:
                        surf.set_at((max(0, min(269, x + (d if x < 9 else 0))), y), (0, 0, 0, 0))
        raw = pygame.mask.from_surface(surf, 127).connected_component().outline()
        self.assertGreater(len(tilt3d._corners(raw, tilt3d.OUTLINE_MISS)), 2 * tilt3d.OUTLINE_MOST)      # (it is ragged)
        pts = tilt3d.outline_of(surf)
        self.assertLessEqual(len(pts), tilt3d.OUTLINE_MOST)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.assertTrue(min(xs) < -.47 and max(xs) > .47 and min(ys) < -.46 and max(ys) > .46)            # still the whole cart

    def test_our_own_carts_keep_their_outline(self):
        from pathlib import Path
        folder = Path(tilt3d.__file__).parent.parent / "assets" / "carts"
        for media in sorted(tilt3d.MEDIA):
            path = folder / f"{media}.png"
            if path.exists():
                pic = pygame.image.load(str(path))
                for h in (150, 190, 380):
                    s = pygame.transform.smoothscale(pic, (max(1, round(h * pic.get_width() / pic.get_height())), h))
                    raw = pygame.mask.from_surface(s, 127).outline()
                    fine = tilt3d._corners(raw, tilt3d.OUTLINE_MISS * max(1.0, h / 190) ** 0.5)
                    self.assertEqual(len(tilt3d.outline_of(s)), len(fine), (media, h))

    def shape(self, media: str) -> pygame.Surface:
        pygame.init()
        pygame.display.set_mode((10, 10))
        from cartshelf import art
        return pygame.transform.smoothscale(art.standin(media, "X"), (160, round(160 / art.media_aspect(media))))

    def test_a_cart_never_keeps_a_stand_ins_edge_or_its_old_shapes(self):
        # an N64 cart first seen as a square stand-in had a thin dark line above its round shoulder, for as long as CartShelf ran
        # (2026-12-23; drawn by the processor, where the dimmed neighbour's outline was never made again)
        from cartshelf import art, shapes, shelf_fx, systems

        class Game:
            key, title, system = "ports:a.sh", "A", systems.BY_ID["ports"]

        art.reset_fonts()                                            # (another test may have ended pygame since they were made)
        cache = art.ArtCache()
        self.addCleanup(cache.stop)
        self.addCleanup(tilt3d.clear)
        g = Game()
        g.system = shapes.system_in(g.system, "sms")
        round_top, square = self.shape("n64"), self.shape("sms")

        def seen(picture, stood):
            def get(game, height, dim=False, real=False):
                if stood:
                    cache.standins += 1
                    cache.stood = ("sms",)
                return picture
            cache.get = get
            ref, name = shelf_fx._named_picture(cache, g, 170, False)
            tilt3d.new_frame()
            return tilt3d.turned(ref, (name, True), g.system.media, -9.0, 0.0, dim=True)

        def clean():
            tilt3d.clear()
            return pygame.image.tobytes(seen(round_top, False), "RGBA")

        want = clean()
        tilt3d.clear()
        for how in ("stand-in", "old shape", "every picture anew"):
            with self.subTest(how):
                self.assertNotEqual(pygame.image.tobytes(seen(square, how == "stand-in"), "RGBA"), want)
                if how == "old shape":
                    cache.forget(g.key)
                elif how == "every picture anew":
                    cache.clear()
                self.assertEqual(pygame.image.tobytes(seen(round_top, False), "RGBA"), want)
                cache.forget(g.key)

    def test_no_turns_are_made_ahead_of_a_stand_in(self):
        tilt3d.new_frame()
        self.assertTrue(tilt3d.prebake("a", 1, 170, "n64", lambda: None))
        self.assertEqual((len(tilt3d._cache), len(tilt3d._baked), tilt3d._budget[0]), (0, 0, tilt3d.BUILDS_PER_FRAME))

    def test_a_game_gives_the_memory_back_without_losing_the_outlines(self):
        from cartshelf import art
        cache = art.ArtCache()
        self.addCleanup(cache.stop)
        tilt3d.keep_outline(("a", False), [(0, 0)])
        cache.clear(same=True)
        self.assertIn(("a", False), tilt3d._outlines)
        cache.forget("a")
        self.assertNotIn(("a", False), tilt3d._outlines)

    def test_face_on_returns_the_same_picture(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        self.assertIs(tilt3d.turned(s, "k", "gba", 0.4, -0.3), s)

    def test_turned_pictures_are_cached_and_bigger_than_the_face(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        tilt3d.new_frame()
        a = tilt3d.turned(s, "k", "gba", 12.0, 0.0)
        self.assertEqual(len(tilt3d._cache), 1)
        tilt3d.new_frame()
        b = tilt3d.turned(s, "k", "gba", 13.0, 0.0)          # same 3-degree step: kept, not made again
        self.assertEqual(len(tilt3d._cache), 1)
        self.assertEqual(a.get_size(), b.get_size())
        self.assertGreater(a.get_width(), 120)
        self.assertTrue(tilt3d.wanted("gba"))
        self.assertTrue(tilt3d.wanted("snes") and tilt3d.wanted("sfc") and tilt3d.wanted("nes"))   # 0.9.17
        self.assertFalse(tilt3d.wanted("no-such-shape"))


if __name__ == "__main__":
    unittest.main()
