"""The bottom bar follows the SHAPE in view (owner, 2026-11-22): on a shelf mixing bottoms it holds while the
cursor moves, and after a short rest (Renderer.BOTTOM_REST) the slot's width eases and the colours cross-fade
over Renderer.BOTTOM_EASE; the slot stays open the whole time. Cart Editor > Bottom picks any console's."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import folders, shapes  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

DT = 1 / 60


class MixedBottomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("snes", ["C.sfc"]), ("gba", ["D.gba"]),
                           ("psx", ["E.cue"]), ("dreamcast", ["F.cdi"]), ("ports", ["G.sh"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app = self.make()

    def make(self, profile="rg34xx-sp"):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile),
                  headless=True)
        app.theme.bar_style, app.theme.bar_mode = "system", "carts"
        app.renderer.reset_theme()
        self.clock = 0.0
        return app

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, seconds):
        for _ in range(max(1, round(seconds / DT))):
            self.clock += DT
            self.app.update(DT, self.clock)
            self.app.render()

    def key(self, sid):
        return self.app.library[sid][0].key

    def folder(self, *sids):
        folders.new(self.data, "Mix", games=[self.key(s) for s in sids])
        self.app.build_shelves()
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("folder-f1"))
        self.frames(0.6)

    def go_to(self, sid):
        games = self.app.shelf.games
        want = next(i for i, g in enumerate(games) if g.system.id == sid)
        while self.app.index != want:
            self.app.shelf_action("right" if want > self.app.index else "left")

    def game(self, sid):
        return self.app.library[sid][0]

    # -- which bottom -----------------------------------------------------------------------------

    def test_a_game_in_its_own_shape_keeps_its_own_bottom(self):
        th = self.app.theme
        self.assertEqual(shapes.bottom_of(th, self.game("psx")), "psx")
        self.assertEqual(shapes.bottom_of(th, self.game("dreamcast")), "dreamcast")   # not the PS1's, same shape
        self.assertEqual(shapes.bottom_of(th, self.game("snes")), "snes")

    def test_a_shaped_game_takes_its_shapes_console_and_the_editor_can_pick_another(self):
        g = self.game("ports")
        self.assertEqual(shapes.bottom_of(self.app.theme, g), "ports")
        self.app.theme.cart_games[g.key] = {"shape": "disc"}
        self.app.apply_shapes()
        self.assertEqual(g.system.media, "disc")
        self.assertEqual(shapes.bottom_of(self.app.theme, g), "psx")              # Match shape
        self.app.theme.cart_games[g.key]["bottom"] = "n64"
        self.assertEqual(shapes.bottom_of(self.app.theme, g), "n64")              # picked in the Cart Editor
        self.app.theme.cart_games[g.key]["bottom"] = "nope"
        self.assertEqual(shapes.bottom_of(self.app.theme, g), "psx")              # unknown: Match shape

    def test_the_stream_stick_is_moonlights_only(self):
        self.assertNotIn("stream", [m for m, _ in shapes.choices()])     # not in the Cart Editor's picker
        self.assertEqual(shapes.shape_console("stream"), "moonlight")     # but its bottom still resolves

    def test_every_shape_has_a_console(self):
        for media, _ in shapes.choices():
            self.assertIsNotNone(shapes.shape_console(media), media)
        self.assertEqual(shapes.bottom_choices()[0], ("", "Match shape"))
        handheld = [sid for sid, _ in shapes.bottom_choices()]
        pc = [sid for sid, _ in shapes.bottom_choices(pc=True)]
        self.assertNotIn("switch", handheld)                                     # the SP lists its own
        for sid in ("ps2", "gc", "switch"):
            self.assertIn(sid, pc)
        self.assertEqual(pc[:len(handheld)], handheld)

    # -- hold, rest, ease -------------------------------------------------------------------------

    def test_moving_holds_then_a_rest_eases_width_and_colours(self):
        self.folder("snes", "gba", "psx")
        r = self.app.renderer
        self.go_to("snes")
        self.frames(0.5)
        self.assertEqual(r.bar_system(self.app), "snes")
        snes_w = r._slot[0]
        self.go_to("gba")
        self.frames(DT)
        self.assertEqual(r.bar_system(self.app), "snes")                          # held while moving
        self.assertEqual(r._slot[0], snes_w)                                      # the opening too
        widths, fades = [], []
        for _ in range(60):
            self.frames(DT)
            if r._bot.get("frm") or r.bar_system(self.app) == "gba":
                widths.append(r._slot[0] if r._slot else None)
                fades.append(r._fade_from(self.app))
        self.assertEqual(r.bar_system(self.app), "gba")
        self.assertTrue(all(w and w > 0 for w in widths), widths)                # never closed
        steps = [b - a for a, b in zip(widths, widths[1:])]
        self.assertTrue(all(s <= 0.01 for s in steps) or all(s >= -0.01 for s in steps), widths)   # one way
        self.assertIn("snes", [f[0] for f in fades if f])                         # the colours cross-faded
        fade_frames = sum(1 for f in fades if f)
        self.assertLessEqual(fade_frames, round(r.BOTTOM_EASE / DT) + 1)
        self.assertIsNone(r._fade_from(self.app))

    def test_the_rest_starts_only_once_the_cursor_settles(self):
        self.folder("snes", "gba", "psx")
        r = self.app.renderer
        self.go_to("snes")
        self.frames(0.5)
        for sid in ("gba", "psx", "gba", "psx"):                                   # scrolling back and forth
            self.go_to(sid)
            self.frames(r.BOTTOM_REST / 2)
            self.assertEqual(r.bar_system(self.app), "snes")
        self.frames(r.BOTTOM_REST + 0.4)
        self.assertEqual(r.bar_system(self.app), "psx")

    def test_a_disc_drive_cross_fades_from_the_slot(self):
        self.folder("snes", "psx")
        r = self.app.renderer
        self.go_to("snes")
        self.frames(0.5)
        self.go_to("psx")
        seen = []
        for _ in range(60):
            self.frames(DT)
            f = r._fade_from(self.app)
            if f:
                seen.append(f)
        self.assertTrue(seen)
        self.assertTrue(all(f[0] == "snes" and f[2] for f in seen), seen)         # the old slot stays open
        self.assertEqual(r.bar_system(self.app), "psx")

    def test_a_shelf_with_one_bottom_never_holds_or_fades(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("nes"))
        r = self.app.renderer
        self.frames(0.3)
        for d in ("right", "left", "right"):
            self.app.shelf_action(d)
            for _ in range(10):
                self.frames(DT)
                self.assertEqual(r.bar_system(self.app), "nes")
                self.assertIsNone(r._fade_from(self.app))

    def test_a_new_shelf_or_a_game_going_in_snaps(self):
        self.folder("snes", "psx")
        r = self.app.renderer
        self.go_to("snes")
        self.frames(0.5)
        self.go_to("psx")
        self.frames(DT)
        self.app.on_action("a")                                                   # insert: the disc's own drive
        self.frames(DT)
        self.assertEqual(r.bar_system(self.app), "psx")

    def test_animations_off_switches_at_once(self):
        self.app.cfg.animations = False
        self.folder("snes", "psx")
        self.go_to("psx")
        self.frames(DT)
        self.assertEqual(self.app.renderer.bar_system(self.app), "psx")

    def test_the_bar_stays_over_a_deck_on_a_mixed_shelf(self):
        self.folder("snes", "ports")
        self.go_to("ports")
        self.assertTrue(self.app.renderer.bar_visible(self.app))
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))
        self.assertTrue(self.app.renderer.bar_visible(self.app))                  # alone too: the Deck goes into its bay like a DS cart (owner 2026-12-11)

    def test_the_switch_card_drops_into_its_snug_slot(self):
        from unittest import mock
        from cartshelf import bars, shelf_fx
        self.assertEqual(bars.slot_spare("switch"), 4)                      # others: bars.SLOT_SPARE
        fx = mock.Mock(kind="insert")
        for spare, want in ((4, 104), (14, 94)):
            st = {"h": 150, "w": 160, "x": 360, "rest_cy": 200}
            shelf_fx._cart_focus(st, fx, 0.3, 720, 480, 58, 108, spare)
            self.assertAlmostEqual(st["zoom"] * 160, want, places=3)

    def test_a_shaped_game_goes_into_the_bottom_on_screen(self):
        from unittest import mock
        from cartshelf import bars, shelf_fx
        g = self.game("ports")
        self.app.theme.cart_games[g.key] = {"shape": "snes"}
        self.app.apply_shapes()
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))
        self.frames(1.0)
        seen = []
        real = bars.slot_spare
        with mock.patch.object(bars, "slot_spare", lambda sid: seen.append(sid) or real(sid)):
            self.app.on_action("a")
            self.frames(0.2)
        self.assertIn("snes", seen)                                    # the SNES bottom's slot, not the Ports one

    # -- Cart Editor > Bottom ---------------------------------------------------------------------

    def test_cart_editor_bottom_page(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))
        self.frames(1.0)
        self.app.open_studio()
        st = self.app.studio
        self.assertIsNotNone(st)
        self.app.theme.bar_mode = "off"
        self.assertNotIn("bar", st.options())                    # no bar, no tile (owner, 2026-11-24)
        self.app.theme.bar_mode = "all"
        self.assertIn("bar", st.options())                       # whose bar = a row of the Bottom bar page (cart_bar.py)
        st.page = "bottom"
        self.frames(DT)
        st.action("down")
        st.action("down")
        st.action("a")
        g = self.app.game
        picked = shapes.bottom_choices()[2][0]
        self.assertEqual(self.app.theme.cart_games[g.key]["bottom"], picked)
        self.assertEqual(shapes.bottom_of(self.app.theme, g), picked)
        self.frames(DT)
        st.action("up")
        st.action("up")
        st.action("a")                                                            # Match shape: stored nothing
        self.assertNotIn(g.key, self.app.theme.cart_games)
        st.action("b")
        self.assertEqual(st.page, "list")

    def test_a_console_game_has_no_bottom_choice(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("snes"))
        self.frames(1.0)
        self.app.open_studio()
        self.assertNotIn("bottom", self.app.studio.options())



class GlideTests(unittest.TestCase):
    """The PC build (motion "bottom", owner 2026-12-23): in step with the shelf and evenly, not late and at once."""
    setUp, tearDown = MixedBottomTests.setUp, MixedBottomTests.tearDown
    frames, key, folder, go_to = MixedBottomTests.frames, MixedBottomTests.key, MixedBottomTests.folder, MixedBottomTests.go_to

    def make(self):
        return MixedBottomTests.make(self, "pc")

    def corner(self):
        """The bar's plain plastic beside the clock, small: a wide part of it."""
        c = self.app.canvas
        w, h = c.get_size()
        return pygame.transform.average_color(c, (w // 40, h - h // 9, w // 5, h // 10))[:3]

    def ready(self, *sids):
        self.folder(*sids)
        self.go_to(sids[0])
        self.frames(1.0)
        self.app.shelf.games.sort(key=lambda g: sids.index(g.system.id))
        self.app.set_index(0)
        self.frames(1.0)

    def test_it_starts_with_the_shelf_and_changes_a_little_a_frame(self):
        self.ready("snes", "gba")
        first = self.corner()
        self.app.shelf_action("right")
        seen = [first]
        for _ in range(45):
            self.frames(DT)
            seen.append(self.corner())
        far = max(abs(a - b) for a, b in zip(first, seen[-1]))
        steps = [max(abs(a - b) for a, b in zip(x, y)) for x, y in zip(seen, seen[1:])]
        self.assertGreater(far, 60)
        self.assertLessEqual(max(steps), far * 0.16)                              # (0.25 in the first frame alone before)
        self.assertGreater(sum(steps[:12]), far * 0.2)                            # under way within 0.2 s
        self.assertEqual(sum(steps[32:]), 0)                                      # and done by then

    def test_turned_back_it_glides_back(self):
        self.ready("snes", "gba")
        self.app.shelf_action("right")
        self.frames(0.22)
        self.assertIsNotNone(self.app.renderer._fade_from(self.app))
        seen = [self.corner()]
        self.app.shelf_action("left")
        for _ in range(45):
            self.frames(DT)
            seen.append(self.corner())
        steps = [max(abs(a - b) for a, b in zip(x, y)) for x, y in zip(seen, seen[1:])]
        self.assertLessEqual(max(steps), 26)
        self.assertEqual(self.app.renderer.bar_system(self.app), "snes")

    def test_a_held_direction_changes_nothing_until_let_go(self):
        self.ready("snes", "gba", "psx", "nes", "dreamcast")
        r = self.app.renderer
        for _ in range(4):                                                        # (a held key's rate)
            self.app.shelf_action("right")
            self.frames(0.07)
        seen = r._bot["frm"], r.bar_system(self.app)
        self.frames(1.0)
        self.assertEqual(r.bar_system(self.app), "dreamcast")
        self.assertIn(seen, ((None, "snes"), ("snes", seen[1])))                  # one change under way at most

    def test_the_mix_ends_as_the_new_bar_and_starts_as_the_old(self):
        from cartshelf import bars
        self.ready("snes", "gba", "psx")
        th, c = self.app.theme, self.app.canvas
        for a, b in (("snes", "gba"), ("gba", "psx"), ("psx", "snes")):
            old, new = (bars.bar_layers(th, sid, None, None, c.get_width()) for sid in (a, b))
            for k, bar in ((0.0, old), (1.0, new)):
                want, got = pygame.Surface(c.get_size()), pygame.Surface(c.get_size())
                for s in (want, got):
                    s.fill((90, 120, 60))
                bars._blit_all(want, bars._blits(bar, "front", 0, 10))
                bars._mix(got, old, new, "front", k, 10)
                diff = max(abs(x - y) for x, y in zip(pygame.image.tobytes(want, "RGB"), pygame.image.tobytes(got, "RGB")))
                self.assertLessEqual(diff, 4, (a, b, k))


if __name__ == "__main__":
    unittest.main()
