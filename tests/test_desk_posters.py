"""Posters in the Desk Editor (owner, 2026-11-25): a chosen game's own art, or Rotating; placed, moved, tilted, sized and removed
like stickers; taped on a wall, pinned on a desk, a light shadow like the stickers' (owner 12-21); saved where older builds keep them;
on the handheld too since 12-21 (styles, poster_pick.py: tests/test_poster_pick.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import desk, poster  # noqa: E402


def game(key, title, label=None, choices=()):
    return SimpleNamespace(key=key, title=title, label=label, choices=choices)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class SourceTests(unittest.TestCase):
    def test_a_game_s_own_art_only(self):
        s = poster.Source([game("a", "Beta", "/a.png"), game("b", "Alpha", None, [("x", "/b.jpg")]), game("c", "Gone", None),
                           game("d", "Video", "/d.mp4")])
        self.assertEqual(s.order, ["b", "a"])                       # by title; no art = not offered
        self.assertEqual(s.path("poster:a"), ("/a.png", None, 1.0))
        self.assertIsNone(s.path("poster:c"))

    def test_rotating_changes_slowly_and_fades(self):
        s = poster.Source([game(str(k), f"G{k}", f"/{k}.png") for k in range(6)])
        a, before, f = s.path("poster:*1", 10.0)
        self.assertEqual((before, f), (None, 1.0))
        self.assertEqual(s.path("poster:*1", poster.ROTATE - 1)[0], a)       # the same picture for ROTATE seconds
        nxt = s.path("poster:*1", poster.ROTATE + poster.FADE / 2)
        self.assertNotEqual(nxt[0], a)
        self.assertEqual(nxt[1], a)
        self.assertAlmostEqual(nxt[2], 0.5)
        self.assertTrue(s.fading(["poster:*1"], poster.ROTATE + 0.5))
        self.assertFalse(s.fading(["poster:*1"], poster.ROTATE + poster.FADE + 0.5))
        self.assertFalse(s.fading(["poster:a", "heart"], poster.ROTATE + 0.5))    # a chosen poster never fades

    def test_two_rotating_posters_show_other_pictures(self):
        s = poster.Source([game(str(k), f"G{k}", f"/{k}.png") for k in range(8)])
        for t in (0, 50, 130, 400):
            self.assertNotEqual(s.path("poster:*1", t)[0], s.path("poster:*2", t)[0])

    def test_names(self):
        self.assertEqual(poster.new_rotating(["poster:*1", "heart"]), "poster:*2")
        self.assertEqual(poster.game_key("poster:gba:A.gba"), "gba:A.gba")
        self.assertIsNone(poster.game_key("poster:*3"))
        self.assertFalse(poster.is_poster("heart"))


class EditorTests(unittest.TestCase):
    def ed(self, placements=(), keys=("snes:Amber.sfc", "snes:Brook.sfc")):
        return desk.Editor(list(placements), clock=Clock(), posters=list(keys))

    def open_picker(self, e):
        e.sheet = True
        e.sheet_sel = e.sheet_items.index(desk.POSTER)
        e.action("a")
        self.assertTrue(e.picking)

    def test_the_sheet_has_a_poster_tile_only_where_posters_go(self):
        self.assertEqual(self.ed().sheet_items[-1], desk.POSTER)
        self.assertNotIn(desk.POSTER, desk.Editor([], clock=Clock()).sheet_items)            # the handheld
        self.assertEqual(desk.Editor([], clock=Clock()).sheet_items, list(desk.STICKERS))

    def test_rotating_then_a_game(self):
        e = self.ed()
        self.open_picker(e)
        self.assertEqual(e.pick_items[0], poster.ROTATING)
        e.action("a")                                                # Rotating
        self.assertEqual(e.chosen.sticker, "poster:*1")
        self.assertTrue(e.held)
        e.action("a")
        self.open_picker(e)
        e.action("right")
        e.action("a")
        self.assertEqual(e.chosen.sticker, "poster:snes:Amber.sfc")
        e.action("a")
        self.open_picker(e)
        self.assertEqual(e.pick_sel, 1)                            # the picker remembers where it was
        e.action("left")
        e.action("a")
        self.assertEqual(e.chosen.sticker, "poster:*2")             # a second rotating one

    def test_the_same_game_twice_lifts_it(self):
        e = self.ed([desk.Placement("poster:snes:Amber.sfc", 200, 120)])
        self.open_picker(e)
        e.action("right")
        e.action("a")
        self.assertEqual(e.poster_count(), 1)
        self.assertIn("moving", e.message)

    def test_four_at_most(self):
        e = self.ed([desk.Placement(f"poster:*{k}", 100 + 80 * k, 120) for k in range(1, 5)])
        self.open_picker(e)
        e.action("a")
        self.assertEqual(e.poster_count(), poster.MAX)
        self.assertIn("at most", e.message)
        self.assertTrue(e.picking)

    def test_turn_all_the_way_round_straight_again_and_flat(self):
        e = self.ed([desk.Placement("poster:*1", 200, 120)])
        e.action("a")
        for _ in range(3):
            e.action("r")
        self.assertEqual(e.chosen.angle, 3 * desk.POSTER_TURN)
        for _ in range(12):
            e.action("l")
        self.assertEqual(e.chosen.angle, 360 - 9 * desk.POSTER_TURN)
        e.action("select")
        self.assertEqual((e.chosen.angle, e.message), (0, "Straight"))
        e.action("x")
        self.assertFalse(e.chosen.peel)
        self.assertEqual(e.message, "Posters lie flat")
        e.action("r2")
        self.assertAlmostEqual(e.chosen.size, 1.1)

    def test_stickers_straight_again_too(self):
        e = self.ed([desk.Placement("heart", 200, 120, 45)])
        e.action("a")
        e.action("select")
        self.assertEqual(e.chosen.angle, 0)
        self.assertTrue(e.changed)

    def test_the_mouse_wheel_turns_the_chosen_one(self):
        from cartshelf.pointer import Pointer
        e = self.ed([desk.Placement("poster:*1", 200, 120)])
        app = SimpleNamespace(desk_editor=e, switcher=None)
        Pointer._wheel(SimpleNamespace(), app, SimpleNamespace(y=-1, x=0))
        self.assertEqual(e.chosen.angle, desk.POSTER_TURN)
        Pointer._wheel(SimpleNamespace(), app, SimpleNamespace(y=1, x=0))
        self.assertEqual(e.chosen.angle, 0)

    def test_back_from_the_picker_to_the_stickers(self):
        e = self.ed()
        self.open_picker(e)
        e.action("b")
        self.assertFalse(e.picking)
        self.assertTrue(e.sheet)

    def test_no_posters_editor_hides_them(self):
        e = desk.Editor([desk.Placement("heart", 100, 100), desk.Placement("poster:*1", 300, 100)], clock=Clock())
        self.assertEqual([p.sticker for p in e.placements], ["heart"])


class SaveTests(unittest.TestCase):
    def test_round_trip_and_older_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desk.json"
            items = [desk.Placement("heart", 104, 104), desk.Placement("poster:snes:A.sfc", 296, 120, -5, False, 1.4),
                     desk.Placement("poster:*1", 496, 136, 5)]
            desk.save(path, items)
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([s["sticker"] for s in raw["stickers"]], ["heart"])          # an older build sees stickers only
            self.assertEqual([p["sticker"] for p in raw["more"]["posters"]], ["poster:snes:A.sfc", "poster:*1"])
            back = desk.load(path)
            self.assertEqual([(p.sticker, p.x, p.y, p.angle, p.size) for p in back],
                             [("heart", 104, 104, 0, 1.0), ("poster:snes:A.sfc", 296, 120, 355, 1.4), ("poster:*1", 496, 136, 5, 1.0)])
            old = {k: v for k, v in raw.items() if k != "more"}                              # an older build saved it again
            path.write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual([p.sticker for p in desk.load(path)], ["heart", "poster:snes:A.sfc", "poster:*1"])   # (desk_more.json)

    def test_bad_entries_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desk.json"
            path.write_text(json.dumps({"version": 1, "stickers": [{"sticker": "poster:*1", "x": 1, "y": 1}],
                                        "more": {"posters": [{"sticker": "heart", "x": 1, "y": 1}, {"sticker": "poster:*1", "x": "a"},
                                                             {"sticker": "poster:*2", "x": 900, "y": -5, "angle": 90}] +
                                                [{"sticker": f"poster:*{k}", "x": 300, "y": 200} for k in range(3, 9)]}}),
                            encoding="utf-8")
            got = desk.load(path)
            self.assertEqual([p.sticker for p in got], ["poster:*2", "poster:*3", "poster:*4", "poster:*5"])   # 4 at most
            self.assertEqual((got[0].x, got[0].y, got[0].angle), (desk.RIGHT, desk.TOP, 90))


class LookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.tmp = tempfile.TemporaryDirectory()
        pic = pygame.Surface((60, 90))
        pic.fill((40, 90, 200))
        cls.path = str(Path(cls.tmp.name) / "a.png")
        pygame.image.save(pic, cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        from cartshelf import poster_look
        poster_look.clear()
        poster_look.set_state(source=poster.Source([game("a", "Amber", self.path)]), scene="desk", on=True)

    def test_flat_one_blit_and_the_mount_follows_the_scene(self):
        from cartshelf import desk_look, poster_look
        calls = []

        class Canvas(pygame.Surface):
            def blit(self, src, dest, *a, **k):
                calls.append(src.get_size())
                return super().blit(src, dest, *a, **k)
        for scene, mount in (("desk", "pin"), ("wall", "tape")):
            poster_look.set_state(scene=scene)
            c = Canvas((1280, 720))
            c.fill((200, 190, 170))
            calls.clear()
            desk_look.draw_stickers(c, [desk.Placement("poster:a", 360, 200)])
            self.assertEqual(len(calls), 2, (scene, calls))               # its light shadow (owner 12-21), then the poster
            self.assertEqual(calls[0], calls[1])
            s = poster_look.picture(self.path, 0, 1.0, mount)
            reds = sum(1 for x in range(s.get_width()) for y in range(s.get_height() // 5)
                       if s.get_at((x, y))[:3] == poster_look.PIN)
            self.assertEqual(reds > 0, mount == "pin")

    def test_rotating_fades_out_then_in_never_mixed(self):
        from cartshelf import desk_look, motion, poster_look
        wide = pygame.Surface((120, 40))
        wide.fill((200, 40, 40))
        tall = pygame.Surface((40, 120))
        tall.fill((40, 200, 40))
        paths = []
        for n, s in (("w", wide), ("t", tall)):
            paths.append(str(Path(self.tmp.name) / f"{n}.png"))
            pygame.image.save(s, paths[-1])
        poster_look.set_state(source=poster.Source([game("w", "Wide", paths[0]), game("t", "Tall", paths[1])]))
        src = poster_look.STATE["source"]
        was = motion.now
        try:
            t0 = (int(1000 // poster.ROTATE) + 1) * poster.ROTATE
            before = src.path("poster:*1", t0 + 1)[1]
            for f, shown in ((0.25, before), (0.75, src.path("poster:*1", t0 + 1)[0])):
                motion.now = lambda f=f: t0 + f * poster.FADE
                calls = []

                class Canvas(pygame.Surface):
                    def blit(self, s, dest, *a, **k):
                        calls.append(s.get_size())
                        return super().blit(s, dest, *a, **k)
                c = Canvas((1280, 720))
                desk_look.draw_stickers(c, [desk.Placement("poster:*1", 360, 200)])
                self.assertEqual(calls, [poster_look.picture(shown, 0, 1.0).get_size()], f)    # one poster, its own shape
        finally:
            motion.now = was

    def test_a_turned_poster_keeps_clear_corners_frame_after_frame(self):
        from cartshelf import desk_look
        for _ in range(3):                            # (the second frame once drew its corners black)
            c = pygame.Surface((1280, 720))
            c.fill((255, 255, 255))
            desk_look.draw_stickers(c, [desk.Placement("poster:a", 360, 200, 45)])
            s = desk_look.placed("poster:a", 45, False)
            x0, y0 = desk_look._at(c, desk.Placement("poster:a", 360, 200))
            self.assertEqual(c.get_at((int(x0) - s.get_width() // 2 + 2, int(y0) - s.get_height() // 2 + 2))[:3], (255, 255, 255))

    def test_not_on_the_handheld(self):
        from cartshelf import desk_look, poster_look
        poster_look.set_state(on=False)
        c = pygame.Surface((720, 480))
        c.fill((10, 10, 10))
        desk_look.draw_stickers(c, [desk.Placement("poster:a", 360, 200)])
        self.assertEqual(c.get_at((360, 200))[:3], (10, 10, 10))
        poster_look.set_state(on=True)

    def test_a_palette_picture_works(self):
        from cartshelf import poster_look
        pal = pygame.Surface((40, 60), depth=8)
        pal.set_palette([(k, 255 - k, 90) for k in range(256)])
        pal.fill(7)
        path = str(Path(self.tmp.name) / "pal.png")
        pygame.image.save(pal, path)
        self.assertGreater(poster_look.picture(path, 15, 1.2, "tape").get_width(), 0)
        self.assertGreater(poster_look.tile("poster:x", 60).get_width(), 0)

    def test_a_cloud_only_picture_is_never_waited_for(self):
        from unittest import mock
        from cartshelf import poster_look
        with mock.patch("cartshelf.art.later", return_value=True) as later:
            card = poster_look.picture(self.path, 0, 1.0, "pin")
            self.assertTrue(later.called)
            self.assertNotIn(self.path, poster_look._opened)          # not opened, not kept: asked again next time
            self.assertFalse(any(k[0] == self.path for k in poster_look._made))
        real = poster_look.picture(self.path, 0, 1.0, "pin")
        self.assertNotEqual(card.get_size(), real.get_size())           # the picture once it's here (60 x 90, not the card)

    def test_a_missing_picture_is_a_plain_card(self):
        from cartshelf import poster_look
        s = poster_look.placed("poster:gone", 0, 1.0)
        self.assertGreater(s.get_width(), 0)

    def test_the_editor_draws_the_picker_and_the_tile(self):
        from cartshelf import desk_look
        e = desk.Editor([], clock=Clock(), posters=["a"])
        e.sheet_sel = e.sheet_items.index(desk.POSTER)
        c = pygame.Surface((1280, 720))
        desk_look.draw_editor(c, e)
        e.action("a")
        desk_look.draw_editor(c, e)
        e.action("right")
        desk_look.draw_editor(c, e)
        self.assertEqual(desk_look.poster_name(e.pick_items[e.pick_sel]), "Poster: Amber")


if __name__ == "__main__":
    unittest.main()
