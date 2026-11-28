"""PC: a right click on the bare desk or house wall opens a small card (owner, 2026-11-26: "a small window ... do not open right
away"): Desk Editor and Background; on a cart, a console, a tile, the bar or a hint the right click stays as it was."""
import unittest
import unittest.mock

import pygame

from cartshelf import pointer
from tests import test_stale_hits


class DeskRightClick(test_stale_hits.Pages.__base__):
    def bare(self):
        """A point of the canvas that nothing of ours covers."""
        self.a.render()
        w, h = self.a.canvas.get_size()
        for y in range(10, h, 23):
            for x in range(10, w, 37):
                if pointer.at((x, y)) is None:
                    return (x, y)
        self.fail("no bare place")

    def put_on(self, scene):
        self.a.theme.scene = scene
        self.a.renderer.reset_theme()
        self.a.menu = None

    def test_the_bare_desk_and_wall_open_their_card(self):
        for mode in ("shelf", "home"):
            for scene, title in (("desk", "Desk"), ("wall", "House wall")):
                if mode == "home":
                    self.a.mode = "home"
                self.put_on(scene)
                self.a.desk_editor = None
                self.click(self.bare(), button=3)
                self.assertIsNone(self.a.desk_editor, (mode, scene))                # nothing opens by itself
                m = self.a.menu
                self.assertEqual((m.title, [i.label for i in m.items], m.card, m.tiles), (title, ["Desk Editor", "Background"], True, True))
                self.a.render()
                self.a.on_action("b")                                              # B closes it
                self.assertIsNone(self.a.menu)

    def drawn(self):
        self.a.render()
        self.a.render()                                       # (the pointer tests against the frame just finished)

    def test_its_tiles(self):
        self.put_on("desk")
        spot = self.bare()
        self.click(spot, button=3)
        self.drawn()
        self.click(self.where("tile", 1))                                          # Background
        self.assertEqual(self.a.menu.title, "Background")
        self.a.menu = None
        self.drawn()
        self.click(spot, button=3)
        self.drawn()
        self.click(self.where("action", "b"))                                      # a click outside closes it
        self.assertIsNone(self.a.menu)
        self.drawn()
        self.click(spot, button=3)
        self.drawn()
        self.click(self.where("tile", 0))                                          # Desk Editor
        self.assertIsNotNone(self.a.desk_editor)

    def test_the_classic_shelf_and_things_keep_their_right_click(self):
        self.put_on("shelf")
        self.click(self.bare(), button=3)
        self.assertIsNone(self.a.desk_editor)
        self.assertIsNotNone(self.a.menu)                          # START, as ever
        self.a.menu = None
        self.put_on("desk")
        self.a.render()
        thing = next(r.center for r, k, a in pointer._shown if k != "panel")
        self.click(thing, button=3)
        self.assertIsNone(self.a.desk_editor)

    def test_not_in_a_locked_kiosk_or_with_something_open(self):
        self.put_on("desk")
        spot = self.bare()
        with unittest.mock.patch.object(type(self.a.kiosk), "locked", new_callable=unittest.mock.PropertyMock, return_value=True):
            self.click(spot, button=3)
        self.assertIsNone(self.a.desk_editor)
        self.a.menu = None
        self.a.open_menu()
        self.click(spot, button=3)                                 # a right click while something is open only closes it
        self.assertIsNone(self.a.desk_editor)

    def test_never_on_other_builds(self):
        self.put_on("desk")
        spot = self.bare()
        self.a.build = "lite"
        self.assertFalse(pointer.desk_click(self.a, spot))


if __name__ == "__main__":
    unittest.main()
