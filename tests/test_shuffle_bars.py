"""Shuffle the shapes of a shelf: "Bottom bars too" (owner, 2026-11-25), only with the bar Off; back when nothing is shuffled any more."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import pointer, rom_setup, shapes, studio  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.library import LinkGame  # noqa: E402
from cartshelf.pc import steam  # noqa: E402
from cartshelf.theme import PRESETS, Theme  # noqa: E402

TITLES = "Moss Lantern,Amber Harbor,Violet Circuit,Copper Meadow,Silver Voyage,Iron Garden,Cloud Rally,River Temple,Ember Comet,Frost Puzzle".split(",")


class Base(unittest.TestCase):
    mode, style = "off", "charcoal"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "gb").mkdir(parents=True)
        (self.base / "roms" / "gb" / "A.gb").write_bytes(b"x")
        self.games = [LinkGame(steam.SYSTEM, self.base / t, t, None, f"steam:{k + 1}", uri="x:y") for k, t in enumerate(TITLES)]
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: {"steam"}), mock.patch("cartshelf.pc.sources", return_value=[lambda: {"steam": self.games}]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(pointer.enable, False)
        self.a = self.make()
        self.th = self.a.theme
        self.th.bar_mode, self.th.bar_style = self.mode, self.style
        self.th.save()

    def make(self):
        a = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        a.cfg.animations = False
        return a

    def editor(self, i=0):
        self.a.mode = "home"
        self.a.enter_shelf([s.id for s in self.a.shelves].index("steam"))
        self.a.set_index(i)
        self.a.open_studio()
        st = self.a.studio
        st.rng = random.Random(5)
        st.page = "shape"
        st.action("x")
        self.assertEqual(st.page, "shuffle")
        return st

    def rows(self, st):
        return [what for what, _ in st.shuffle_choices()]

    def shuffle(self, st, bars=True):
        if not bars:
            st.action("up")
            st.action("a")
            st.action("down")
        st.action("a")
        self.assertEqual(st.page, "shape")

    def bar(self):
        saved = Theme.load(self.th.path)
        self.assertEqual((saved.bar_mode, saved.bar_style, saved.shuffle_bar), (self.th.bar_mode, self.th.bar_style, self.th.shuffle_bar))
        return self.th.bar_mode, self.th.bar_style


class WithTheBarOff(Base):
    def test_the_row_is_there_and_on(self):
        st = self.editor()
        self.assertEqual([w for _, w in st.shuffle_choices()], ["Colours too: Off", "Bottom bars too: On", "Shuffle all 10", "Cancel"])
        self.assertEqual(self.rows(st)[st.ask_sel], "all")                         # A shuffles, as before
        self.a.render()
        st.action("up")
        for a, on in (("a", "Off"), ("left", "On"), ("right", "Off")):
            st.action(a)
            self.assertEqual(st.shuffle_choices()[1][1], f"Bottom bars too: {on}")
        st.action("b")
        self.assertEqual(self.bar(), ("off", "charcoal"))                          # nothing yet
        st.action("x")
        self.assertTrue(st.deal_bars)                                              # On each time it opens

    def test_every_shuffled_game_has_its_shape_s_bar(self):
        st = self.editor()
        self.shuffle(st)
        self.assertEqual(self.bar(), ("carts", "system"))
        self.assertIn("bottom bars on", self.a.toast[0])
        self.a.close_studio()
        seen = set()
        for i, g in enumerate(self.a.shelf.games):
            self.a.set_index(i)
            self.a.cam = float(i)
            self.a.render()
            self.assertTrue(self.a.renderer.bar_visible(self.a), g.system.media)
            seen.add(self.a.renderer.bottom(self.a)[0])
            self.assertEqual(shapes.bottom_of(self.th, g), shapes.shape_console(g.system.media) or g.system.id)
        self.assertGreater(len(seen), 5)

    def test_a_deck_left_over_has_the_ports_bar(self):
        st = self.editor()
        self.shuffle(st)
        g = self.a.shelf.games[0]
        self.th.cart_games[g.key]["shape"] = "port"
        self.a.apply_shapes(everything=True)
        self.a.close_studio()
        self.a.set_index(0)
        self.assertTrue(self.a.renderer.bar_visible(self.a))
        self.assertEqual(shapes.bottom_of(self.th, self.a.game), "ports")
        self.a.render()

    def test_off_means_off(self):
        st = self.editor()
        self.shuffle(st, bars=False)
        self.assertEqual((self.bar(), self.th.shuffle_bar), (("off", "charcoal"), {}))
        self.assertNotIn("bars", self.a.toast[0])

    def test_cancel(self):
        st = self.editor()
        st.action("down")
        st.action("a")
        self.assertEqual((self.bar(), self.th.shuffle_bar), (("off", "charcoal"), {}))

    def test_one_shape_for_the_shelf_puts_it_back(self):
        st = self.editor()
        self.shuffle(st)
        st.set_shelf_shape("port", True)
        self.assertEqual((self.bar(), self.th.shuffle_bar), (("off", "charcoal"), {}))

    def test_picking_game_by_game_puts_it_back_with_the_last(self):
        st = self.editor()
        self.shuffle(st)
        keys = [g.key for g in self.a.library["steam"]]
        for k, key in enumerate(keys):
            self.assertEqual(self.bar(), ("carts", "system"), k)
            st.game = next(g for g in self.a.library["steam"] if g.key == key)
            st.set_shape("snes")
        self.assertEqual(self.bar(), ("off", "charcoal"))

    def test_again_and_a_restart_keep_what_it_was(self):
        st = self.editor()
        self.shuffle(st)
        self.assertEqual(self.th.shuffle_bar, {"mode": "off", "style": "charcoal"})
        st.page = "shape"
        st.action("x")
        self.assertNotIn("bars", self.rows(st))                                    # they are on already
        self.shuffle(st)
        self.a.close_studio()
        self.a = self.make()
        self.th = self.a.theme
        self.assertEqual((self.bar(), self.th.shuffle_bar), (("carts", "system"), {"mode": "off", "style": "charcoal"}))
        st = self.editor()
        st.set_shelf_shape("port", True)
        self.assertEqual(self.bar(), ("off", "charcoal"))

    def test_what_was_changed_meanwhile_stays(self):
        for mode, style in (("all", "system"), ("off", "system"), ("carts", "navy")):
            with self.subTest(mode=mode, style=style):
                self.th.bar_mode, self.th.bar_style, self.th.shuffle_bar = "off", "charcoal", {}
                st = self.editor()
                self.shuffle(st)
                self.th.bar_mode, self.th.bar_style = mode, style
                self.th.save()
                st.set_shelf_shape("port", True)
                self.assertEqual((self.bar(), self.th.shuffle_bar), ((mode, style), {}))
                self.a.close_studio()

    def test_a_preset_meanwhile_changes_nothing_of_it(self):
        st = self.editor()
        self.shuffle(st)
        for name in PRESETS:
            self.th.apply_preset(name)
            self.assertEqual((self.th.bar_mode, self.th.bar_style, self.th.shuffle_bar), ("carts", "system", {"mode": "off", "style": "charcoal"}), name)
        st.set_shelf_shape("port", True)
        self.assertEqual(self.bar(), ("off", "charcoal"))

    def test_odd_values_kept_in_the_file(self):
        for bad in ({"mode": "all"}, {"mode": 5, "style": 7}, {"style": "x"}, [1], "x"):
            self.th.bar_mode, self.th.bar_style, self.th.shuffle_bar = "carts", "system", bad
            st = self.editor()
            st.set_shelf_shape("port", True)
            self.assertEqual((self.th.bar_mode, self.th.bar_style, self.th.shuffle_bar), ("carts", "system", {}), bad)
            self.a.close_studio()

    def test_one_game_by_hand_shows_none(self):
        st = self.editor()
        st.action("b")
        st.set_shape("snes")
        self.assertEqual(self.bar(), ("off", "charcoal"))
        self.a.close_studio()
        self.assertFalse(self.a.renderer.bar_visible(self.a))

    def test_the_words_fit_with_five_rows(self):
        st = self.editor()
        st.action("b")
        st.set_shape("gba")
        st.action("x")
        self.assertEqual(self.rows(st), ["colours", "bars", "all", "follow", "cancel"])
        with mock.patch.object(studio, "_centre", wraps=studio._centre) as words:
            self.a.render()
        at = {c.args[1]: c.args[4] for c in words.call_args_list}
        self.assertGreater(at["They keep their new shapes until you"], at["Cancel"] + 17)
        self.assertLess(at["shelf (the grid) puts them back."], self.a.canvas.get_height() - 12)
        self.assertGreater(at["Colours too: Off"] - 17, at["1 with a shape you picked"] + 6)


class WithTheBarOn(Base):
    mode, style = "carts", "navy"

    def test_no_row_and_nothing_of_the_bar_changes(self):
        st = self.editor()
        self.assertEqual(self.rows(st), ["colours", "all", "cancel"])
        self.assertEqual(st.ask_sel, 1)
        st.action("a")
        self.assertEqual((self.bar(), self.th.shuffle_bar), (("carts", "navy"), {}))
        self.assertNotIn("bars", self.a.toast[0])
        st.set_shelf_shape("port", True)
        self.assertEqual(self.bar(), ("carts", "navy"))


del Base

if __name__ == "__main__":
    unittest.main()
