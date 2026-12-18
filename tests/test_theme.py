"""Theme tests: defaults match the original look, presets, saving, and the editor."""
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.theme import PRESETS, Theme, mix  # noqa: E402


class ThemeTests(unittest.TestCase):
    def test_default_is_the_original_look(self):
        colour = (196, 58, 58)
        top, bottom, _ = Theme().background(colour)
        self.assertEqual(top, mix(colour, (14, 14, 20), 0.70))
        self.assertEqual(bottom, mix(colour, (6, 6, 10), 0.92))

    def test_brightness_range(self):
        t = Theme(bg_mode="custom", bg_hue=200, bg_sat=40, bg_val=80)
        t.bg_light = 0
        dark = sum(t.background(None)[0])
        t.bg_light = 100
        light = sum(t.background(None)[0])
        self.assertLess(dark, 90)      # near black
        self.assertGreater(light, 400)

    def test_every_preset_applies(self):
        t = Theme()
        for name in PRESETS:
            t.apply_preset(name)
            self.assertEqual(t.preset, name)
            self.assertEqual(len(t.wood()), 3)
        t.apply_preset("classic")
        self.assertEqual(t.bg_mode, "system")

    def test_a_preset_keeps_the_bottom_bar(self):
        """Owner, 2026-11-25 (a friend had no bar: picking any theme but Desk had switched it off)."""
        for mode, style in (("off", "charcoal"), ("carts", "system"), ("all", "navy"), ("carts", "custom")):
            for name in PRESETS:
                t = Theme(bar_mode=mode, bar_style=style, bar_hue=33, bar_sat=44, bar_val=55)
                t.apply_preset(name)
                self.assertEqual((t.bar_mode, t.bar_style, t.bar_hue, t.bar_sat, t.bar_val), (mode, style, 33, 44, 55), name)
                self.assertEqual(t.preset, name)
        for name in PRESETS:
            self.assertFalse([k for k in PRESETS[name] if k.startswith("bar_")], name)

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            t = Theme(path=path)
            t.apply_preset("midnight")
            t.shelf_hue = 123
            t.save()
            again = Theme.load(path)
            self.assertEqual((again.preset, again.shelf_hue, again.shelf_wood), ("midnight", 123, "ebony"))

    def test_accent(self):
        self.assertEqual(Theme().accent((1, 2, 3)), (1, 2, 3))
        self.assertNotEqual(Theme(accent_mode="custom").accent((1, 2, 3)), (1, 2, 3))


class ThemeEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Game.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        self.app = App(cfg, headless=True)
        app = self.app
        app.open_menu()
        app.menu.sel = [i.label for i in app.menu.items].index("Look")
        app.on_action("a")
        app.on_action("a")  # Theme (layout "A", 2026-11-21: START > Look > Theme)
        self.assertEqual(app.menu.title, "Theme")

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def select(self, label):
        """Choose `label`, opening its Theme sub-page first (Desk & stickers, Wall, ...)."""
        from cartshelf.menus import THEME_PAGES
        app = self.app
        while app.menu.title != "Theme":
            app.on_action("b")
        page = next((t for t, labels, _ in THEME_PAGES if label in labels), None) or "Background"
        if label not in ("Preset", "Reset to Classic", "Cart colours"):
            app.menu.sel = [i.label for i in app.menu.items].index(page)
            app.on_action("a")
            self.assertEqual(app.menu.title, page)
            self.assertTrue(app.menu.preview)              # still drawn beside the shelf
        app.menu.sel = [i.label for i in app.menu.items].index(label)

    def test_hue_slider_switches_to_one_colour_and_saves(self):
        app = self.app
        self.select("Wall colour")
        app.on_action("right")
        self.assertEqual(app.theme.bg_mode, "custom")
        self.assertEqual(app.theme.preset, "custom")
        wall = next(i for i in app.menu.items if i.label == "Wall")
        self.assertEqual(wall.value, "custom")           # the page refreshed
        self.assertTrue((app.cfg.data_dir / "theme.json").is_file())
        self.assertEqual(app.renderer._bg, {})             # background will be redrawn

    def test_preset_then_reset(self):
        app = self.app
        self.select("Preset")
        app.on_action("right")
        self.assertEqual(app.theme.preset, "desk")
        self.select("Reset to Classic")
        app.on_action("a")                               # it asks first
        self.assertEqual(app.theme.preset, "desk")
        from cartshelf import menus
        with unittest.mock.patch.object(menus, "ASK_REST", 0):
            app.on_action("down")
            app.on_action("a")
        self.assertEqual(app.theme.preset, "classic")
        self.assertEqual(app.menu.title, "Theme")
        self.assertEqual(app.theme.shelf_wood, "oak")

    def test_editor_draws_beside_the_shelf(self):
        self.app.render()   # must not fail with the preview panel open

    def test_desk_slider_switches_scene_and_wood(self):
        """Owner's pick A (2026-11-26): Background = Desk first, then only the desk's rows; the wood rows only for wood."""
        app = self.app
        self.select("Background")
        app.menu.items[app.menu.sel].change("desk")
        labels = [i.label for i in app.menu.items]
        self.assertEqual(labels, ["Background", "Desk", "Desk wood", "Desk colour", "Desk brightness", "Real shelf", "Stickers & posters"])
        app.menu.sel = labels.index("Desk colour")
        app.on_action("right")
        self.assertEqual((app.theme.scene, app.theme.desk_wood), ("desk", "custom"))
        app.menu.items[1].change("metal")                                                      # another desk: no wood rows
        self.assertEqual([i.label for i in app.menu.items], ["Background", "Desk", "Real shelf", "Stickers & posters"])
        app.menu.items[0].change("wall")
        self.assertEqual([i.label for i in app.menu.items], ["Background", "Wall paint", "Real shelf", "Shelf", "Stickers & posters"])
        app.render()


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, name in (("gba", "Cart.gba"), ("psx", "Disc.chd"), ("dreamcast", "Disc.chd"),
                          ("ports", "Game.sh")):
            (roms / sid).mkdir(parents=True)
            (roms / sid / name).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        cfg.start_on = "home"
        self.app = App(cfg, headless=True)
        self.ids = [s.id for s in self.app.shelves]

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def open(self, sid):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids.index(sid))

    def test_desk_preset_and_bar_rules(self):
        app, r = self.app, self.app.renderer
        app.theme.apply_preset("desk")
        app.theme.bar_mode, app.theme.bar_style = "carts", "system"        # a new install's
        r.reset_theme()
        self.open("gba")
        self.assertTrue(r.bar_visible(app))     # a cartridge game
        app.render()
        self.open("psx")
        self.assertTrue(r.bar_visible(app))     # a disc: its CD drive shows too (owner, 2026-11-22)
        app.render()
        self.open("dreamcast")                  # the silver-CD systems as well
        self.assertTrue(r.bar_visible(app))
        self.open("ports")
        self.assertTrue(r.bar_visible(app))     # the Deck goes into its bay like a DS cart (owner 2026-12-11)
        app.theme.bar_mode = "all"
        self.assertTrue(r.bar_visible(app))
        app.mode = "home"                       # never on the Systems page, whatever the setting (owner, 2026-11-23)
        with unittest.mock.patch("cartshelf.bars.draw_bar_front", side_effect=AssertionError),                 unittest.mock.patch("cartshelf.bars.draw_bar_back", side_effect=AssertionError):
            for i, s in enumerate(app.shelves):
                app.home_i, app.home_cam = i, float(i)
                for mode in ("off", "carts", "all"):
                    app.theme.bar_mode = mode
                    for scene in ("desk", "shelf"):
                        app.theme.scene = scene
                        self.assertFalse(r.bar_visible(app), (s.id, mode))
                        app.render()
                        self.assertEqual(r._lift, 0)
        app.theme.scene = "desk"
        app.theme.bar_mode = "off"
        self.assertFalse(r.bar_visible(app))

    def test_insert_uses_the_bar_entry_even_when_the_bar_is_hidden(self):
        from cartshelf import anim
        app, r = self.app, self.app.renderer
        app.theme.bar_mode = "off"
        self.open("gba")
        for _ in range(60):
            app.update(1 / 60, 0)
        self.assertIsNone(r._bar_slide(app, False))           # nothing happening: no bar
        app.on_action("a")
        app.update(0.02, 0)
        self.assertGreater(r._bar_slide(app, False), 0)       # sliding up
        closed = []
        for _ in range(int(anim.INSERT["cart"] * 60) - 3):
            app.update(1 / 60, 0)
            app.render()
            fx = app.fx.get("insert", app.t)
            if fx and fx.progress(app.t) > 0.8:
                closed.append(r._bar_slide(app, False))
        self.assertTrue(closed and all(v == 0 for v in closed))  # fully up while the cart goes in

    def test_bay_bar_replaces_slots_art(self):
        """2026-11-20: slot's bar art is gone; CartShelf draws its own cartridge bay."""
        from cartshelf.bars import bar_height, bar_kind, bar_notch
        app = self.app
        app.theme.bar_style = "bay_dark"
        self.assertEqual(bar_kind(app.theme), "bay")
        self.assertEqual(bar_height(app.theme), 58)
        app.theme.bar_style = "slot_dark"                # a theme saved before still works
        self.assertEqual(bar_kind(app.theme), "bay")
        self.assertFalse((Path(__file__).resolve().parent.parent / "assets" / "slot").exists())
        app.theme.bar_style = "system"                   # "Match console"
        self.assertEqual(bar_kind(app.theme, "gba"), "console")
        self.assertEqual(bar_kind(app.theme, "n64"), "console")
        self.assertEqual(bar_kind(app.theme, "psx"), "console")
        self.assertLess(bar_notch(app.theme, "nds"), bar_notch(app.theme, "n64"))
        app.theme.bar_style = "charcoal"
        self.assertEqual(bar_kind(app.theme), "drawn")

    def test_slot_follows_the_cart_going_in(self):
        """2026-11-20, owner: slot "closer in size to the cartridge" and "variable in case we
        use the real cartridge images": the opening is the cart's drop-in width + SLOT_SPARE."""
        from cartshelf.bars import SLOT_SPARE, bar_notch, slot_for
        app = self.app
        app.theme.bar_style = "system"                   # "Match console"
        narrow, wide = bar_notch(app.theme, "gbc", 180), bar_notch(app.theme, "gbc", 300)
        self.assertEqual(narrow, slot_for(180))
        self.assertEqual(wide, slot_for(300))
        self.assertLess(narrow, wide)
        self.assertLessEqual(abs(narrow - (180 * 0.7 + SLOT_SPARE)), 2)
        self.assertGreater(bar_notch(app.theme, "gbc"), 0)   # no cart given: its own cart's width

    def test_slot_slides_to_the_new_carts_width(self):
        """2026-11-20, owner: the opening grows / shrinks to the new cart's size, animated."""
        from cartshelf.bars import slot_for
        app, r = self.app, self.app.renderer
        app.theme.bar_mode, app.theme.bar_style = "carts", "system"
        r.reset_theme()
        self.open("gba")
        r.bar_cart_w = lambda _app: 300.0
        app.t = 10.0
        self.assertEqual(r.slot_width(app), slot_for(300))   # first sight: no slide
        r.bar_cart_w = lambda _app: 180.0                     # another cart, narrower
        app.t += 1 / 60
        mid = r.slot_width(app)
        self.assertLess(slot_for(180), mid)
        self.assertLess(mid, slot_for(300))                   # partway there, not a jump
        self.assertTrue(r.slot_moving and app.animating)      # frames keep coming meanwhile
        app.t += 2.0
        self.assertEqual(r.slot_width(app), slot_for(180))
        self.assertFalse(r.slot_moving)

    def test_desk_background_is_drawn_once(self):
        app, r = self.app, self.app.renderer
        app.theme.scene = "desk"
        r.reset_theme()
        self.open("gba")
        r.background(app.shelf)
        desk = r._bg["_desk"]
        self.open("psx")
        r.background(app.shelf)
        self.assertIs(r._bg["_desk"], desk)   # generated once, shared by every system


if __name__ == "__main__":
    unittest.main()


class CustomLookKeptTests(unittest.TestCase):
    """SP 4 bug 2026-12-18: Custom > Classic wood > Custom kept Classic wood's wall and shelf."""

    def _custom(self):
        t = Theme()
        t.preset, t.scene, t.wall_paint, t.wall_shelf, t.bg_hue = "custom", "wall", "blue", "off", 123
        return t

    def test_custom_comes_back_after_a_preset(self):
        t = self._custom()
        t.apply_preset("classic")
        self.assertEqual((t.scene, t.preset), ("shelf", "classic"))
        t.apply_preset("custom")
        self.assertEqual((t.preset, t.scene, t.wall_paint, t.wall_shelf, t.bg_hue), ("custom", "wall", "blue", "off", 123))

    def test_through_several_presets_and_saved(self):
        t = self._custom()
        with tempfile.TemporaryDirectory() as d:
            t.path = Path(d) / "theme.json"
            for name in ("classic", "midnight", "desk"):
                t.apply_preset(name)
            t.save()
            again = Theme.load(t.path)
            again.apply_preset("custom")
            self.assertEqual((again.scene, again.wall_paint, again.bg_hue), ("wall", "blue", 123))

    def test_custom_with_nothing_kept_keeps_the_look_on_screen(self):
        t = Theme()
        t.apply_preset("midnight")
        t.apply_preset("custom")
        self.assertEqual((t.preset, t.shelf_wood), ("custom", "ebony"))

    def test_kept_colours_untouched(self):
        t = self._custom()
        t.cart_systems = {"gb": {"colour": "#ff0000", "finish": "solid"}}
        t.apply_preset("classic")
        t.cart_systems = {"gb": {"colour": "#00ff00", "finish": "solid"}}   # changed while on Classic: stays
        t.apply_preset("custom")
        self.assertEqual(t.cart_systems["gb"]["colour"], "#00ff00")
