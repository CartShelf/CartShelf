"""cartshelf/pointer.py (mouse + touch, owner-approved 2026-11-22): synthetic pygame events against a stand-in App
that records the actions it gets. No window, no real input."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import pointer  # noqa: E402


class FakeApp:
    def __init__(self, mode="shelf", n=10):
        self.mode, self.n = mode, n
        self.home_i, self._index = 0, 0
        self.shelves = [object()] * n
        self.menu = self.search = self.entry = self.studio = self.desk_editor = None
        self.wizard = self.loading = self.page = None
        self.acts = []
        self.sounds = SimpleNamespace(play_nav=lambda *a: None)
        self.canvas = pygame.Surface((1280, 720))
        self.window = pygame.Surface((1280, 720))
        self._shown = None
        self.input = SimpleNamespace(last_device="pad")

    @property
    def index(self):
        return self._index

    def set_index(self, i):
        self._index = max(0, min(self.n - 1, i))

    def on_action(self, a):
        self.acts.append(a)
        if a in ("left", "right") and self.menu is None:
            if self.mode == "home":
                self.home_i = max(0, min(self.n - 1, self.home_i + (1 if a == "right" else -1)))
            else:
                self.set_index(self._index + (1 if a == "right" else -1))
        elif self.menu is not None and a in ("left", "right"):
            item = self.menu.items[self.menu.sel]
            if item.kind == "slider":
                item.value = max(item.lo, min(item.hi, item.value + (10 if a == "right" else -10)))


def ev(kind, **kw):
    return pygame.event.Event(kind, **kw)


def shelf_hits(sel=0, n=10, pitch=200):
    """Carts drawn left to right, the selected one in the middle (as shelf_fx draws them)."""
    pointer._hits.clear()
    for i in range(n):
        x = 640 + (i - sel) * pitch
        pointer.hit((x - 80, 250, 160, 220), "item", i)
    pointer.hit((300, 670, 80, 40), "hint", "B")
    pointer.begin_frame()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def setUp(self):
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        self.p = pointer.Pointer()
        self.vis = mock.patch.object(pygame.mouse, "set_visible").start()
        self.addCleanup(mock.patch.stopall)

    def click(self, app, pos, button=1, t=0.0):
        self.p.handle(app, ev(pygame.MOUSEBUTTONDOWN, pos=pos, button=button, touch=False), t)
        self.p.handle(app, ev(pygame.MOUSEBUTTONUP, pos=pos, button=button, touch=False), t + 0.05)


class MappingTests(Base):
    def test_window_to_canvas_with_black_bars(self):
        shown = (40, 0, 1840, 1035)                 # a 1280x720 canvas smooth-scaled into a wider window
        self.assertEqual(pointer.to_canvas((40, 0), shown, (1280, 720)), (0, 0))
        self.assertEqual(pointer.to_canvas((40 + 920, 517), shown, (1280, 720)), (640, 359))
        self.assertIsNone(pointer.to_canvas((10, 500), shown, (1280, 720)))   # on the bar
        self.assertEqual(pointer.to_canvas((5, 6), None, (1280, 720)), (5, 6))

    def test_off_means_nothing_is_recorded(self):
        pointer.enable(False)
        pointer.hit((0, 0, 10, 10), "item", 0)
        pointer.begin_frame()
        self.assertIsNone(pointer.at((5, 5)))

    def test_top_most_wins_and_a_panel_only_when_nothing_else(self):
        pointer._hits.clear()
        pointer.hit((0, 0, 100, 100), "panel")
        pointer.hit((10, 10, 50, 50), "row", 2)
        pointer.hit((20, 20, 10, 10), "value", (2, 1))
        pointer.begin_frame()
        self.assertEqual(pointer.at((25, 25))[1:], ("value", (2, 1)))
        self.assertEqual(pointer.at((12, 12))[1:], ("row", 2))
        self.assertEqual(pointer.at((90, 90))[1], "panel")
        self.assertIsNone(pointer.at((200, 200)))


class ShelfTests(Base):
    def test_click_selects_then_click_again_plays(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.click(app, (840, 300))                 # cart 1
        self.assertEqual(app.index, 1)
        self.assertEqual(app.acts, [])
        shelf_hits(sel=1)
        self.click(app, (640, 300), t=1.0)          # now the selected one
        self.assertEqual(app.acts, ["a"])

    def test_systems_page_too(self):
        app = FakeApp("home")
        shelf_hits(sel=0)
        self.click(app, (1040, 300))
        self.assertEqual(app.home_i, 2)

    def test_hover_selects_after_a_short_rest_once_per_movement(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(840, 300), rel=(5, 0), buttons=(0, 0, 0), touch=False), 0.0)
        self.p.update(app, 0.1)
        self.assertEqual(app.index, 0)              # not yet: passing across never scrolls
        self.p.update(app, 0.35)
        self.assertEqual(app.index, 1)
        shelf_hits(sel=1)                           # the shelf slid: cart 2 is under the still mouse now
        self.p.update(app, 1.0)
        self.assertEqual(app.index, 1)              # no chain: it has to move again first
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(842, 300), rel=(2, 0), buttons=(0, 0, 0), touch=False), 1.1)
        self.p.update(app, 1.5)
        self.assertEqual(app.index, 1)              # a nudge of 2 px isn't moving on
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(860, 300), rel=(20, 0), buttons=(0, 0, 0), touch=False), 1.6)
        self.p.update(app, 2.0)
        self.assertEqual(app.index, 2)

    def test_no_hover_select_while_dragging(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.p.handle(app, ev(pygame.MOUSEBUTTONDOWN, pos=(640, 300), button=1, touch=False), 0.0)
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(643, 300), rel=(3, 0), buttons=(1, 0, 0), touch=False), 0.1)
        self.p.update(app, 1.0)
        self.assertEqual(app.acts, [])

    def test_drag_steps_and_fling(self):
        app = FakeApp()
        shelf_hits(sel=5)
        self.p.handle(app, ev(pygame.MOUSEBUTTONDOWN, pos=(900, 300), button=1, touch=False), 0.0)
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(690, 300), rel=(-210, 0), buttons=(1, 0, 0), touch=False), 0.5)
        self.assertEqual(app.acts, ["right"])       # one item's width dragged left = the next item
        self.p.handle(app, ev(pygame.MOUSEBUTTONUP, pos=(690, 300), button=1, touch=False), 0.9)
        self.assertEqual(app.acts, ["right"])       # slow release: no fling
        app.acts.clear()
        self.p.handle(app, ev(pygame.MOUSEBUTTONDOWN, pos=(300, 300), button=1, touch=False), 2.0)
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(700, 300), rel=(400, 0), buttons=(1, 0, 0), touch=False), 2.1)
        self.p.handle(app, ev(pygame.MOUSEBUTTONUP, pos=(700, 300), button=1, touch=False), 2.12)
        self.assertEqual(app.acts[:2], ["left", "left"])
        self.assertGreater(len(app.acts), 2)        # a fast flick flings further
        self.assertTrue(all(a == "left" for a in app.acts))

    def test_wheel_right_click_and_back_button(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.p.handle(app, ev(pygame.MOUSEWHEEL, x=0, y=-1, which=0, touch=False), 0.0)
        self.p.handle(app, ev(pygame.MOUSEWHEEL, x=0, y=1, which=0, touch=False), 0.1)
        self.click(app, (10, 10), button=3)
        self.click(app, (10, 10), button=6)
        self.assertEqual(app.acts, ["right", "left", "start", "b"])

    def test_hints_are_buttons(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.click(app, (320, 690))
        self.assertEqual(app.acts, ["b"])


class TouchTests(Base):
    def finger(self, kind, x, y, t, app):
        self.p.handle(app, ev(kind, x=x / 1280, y=y / 720, dx=0, dy=0, finger_id=1, touch_id=1), t)

    def test_tap_then_tap_again(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.finger(pygame.FINGERDOWN, 840, 300, 0.0, app)
        self.finger(pygame.FINGERUP, 840, 300, 0.1, app)
        self.assertEqual(app.index, 1)
        shelf_hits(sel=1)
        self.finger(pygame.FINGERDOWN, 640, 300, 1.0, app)
        self.finger(pygame.FINGERUP, 640, 300, 1.1, app)
        self.assertEqual(app.acts, ["a"])

    def test_mouse_copies_of_touches_are_ignored(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.p.handle(app, ev(pygame.MOUSEBUTTONDOWN, pos=(840, 300), button=1, touch=True), 0.0)
        self.p.handle(app, ev(pygame.MOUSEBUTTONUP, pos=(840, 300), button=1, touch=True), 0.1)
        self.assertEqual((app.index, app.acts), (0, []))

    def test_long_press_opens_start_and_no_tap_after(self):
        app = FakeApp()
        shelf_hits(sel=0)
        self.finger(pygame.FINGERDOWN, 840, 300, 0.0, app)
        self.p.update(app, 0.3)
        self.assertEqual(app.acts, [])
        self.p.update(app, 0.7)
        self.assertEqual(app.acts, ["start"])
        self.finger(pygame.FINGERUP, 840, 300, 0.8, app)
        self.assertEqual((app.acts, app.index), (["start"], 0))

    def test_swipe_scrolls(self):
        app = FakeApp()
        shelf_hits(sel=5)
        self.finger(pygame.FINGERDOWN, 900, 300, 0.0, app)
        self.finger(pygame.FINGERMOTION, 480, 300, 0.4, app)
        self.assertEqual(app.acts, ["right", "right"])


class MenuTests(Base):
    def menu_app(self, tiles=False):
        app = FakeApp()
        items = [SimpleNamespace(kind=k, lo=0, hi=100, value=50) for k in ("submenu", "toggle", "slider", "choice")]
        app.menu = SimpleNamespace(items=items, sel=0, tiles=tiles)
        pointer._hits.clear()
        for i in range(4):
            pointer.hit((40, 100 + i * 50, 1200, 40), "row", i)
        pointer.hit((900, 100 + 3 * 50, 150, 40), "value", (3, -1))
        pointer.hit((1050, 100 + 3 * 50, 150, 40), "value", (3, 1))
        pointer.hit((800, 100 + 2 * 50, 200, 40), "slider", 2)
        pointer.begin_frame()
        return app

    def test_hover_highlights_at_once(self):
        app = self.menu_app()
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(100, 160), rel=(1, 1), buttons=(0, 0, 0), touch=False), 0.0)
        self.assertEqual(app.menu.sel, 1)
        self.assertEqual(app.acts, [])

    def test_clicks_open_toggle_and_step_values(self):
        app = self.menu_app()
        self.click(app, (100, 110))
        self.click(app, (100, 160))
        self.click(app, (950, 260))
        self.click(app, (1100, 260))
        self.assertEqual(app.acts, ["a", "right", "left", "right"])

    def test_slider_click_sets_the_value(self):
        app = self.menu_app()
        self.click(app, (950, 210))                 # 75 % along the bar
        self.assertEqual(app.menu.items[2].value, 70)   # its 10-steps land as close as they can
        self.assertEqual(app.menu.sel, 2)

    def test_click_outside_closes(self):
        app = self.menu_app()
        self.click(app, (640, 700))
        self.assertEqual(app.acts, ["b"])

    def test_tiles(self):
        app = FakeApp()
        app.menu = SimpleNamespace(items=[1, 2, 3], sel=0, tiles=True)
        pointer._hits.clear()
        for i in range(3):
            pointer.hit((100 + i * 200, 100, 180, 120), "tile", i)
        pointer.begin_frame()
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(350, 150), rel=(1, 1), buttons=(0, 0, 0), touch=False), 0.0)
        self.assertEqual(app.menu.sel, 1)
        self.click(app, (550, 150))
        self.assertEqual((app.menu.sel, app.acts), (2, ["a"]))


class CursorTests(Base):
    def test_shows_on_movement_hides_when_idle_or_on_a_key(self):
        app = FakeApp()
        shelf_hits()
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(10, 10), rel=(1, 1), buttons=(0, 0, 0), touch=False), 0.0)
        self.vis.assert_called_with(True)
        self.p.update(app, 1.0)
        self.p.update(app, 4.0)
        self.vis.assert_called_with(False)
        self.p.handle(app, ev(pygame.MOUSEMOTION, pos=(12, 10), rel=(1, 1), buttons=(0, 0, 0), touch=False), 5.0)
        app.input.last_device = "keyboard"
        self.p.update(app, 5.1)
        self.vis.assert_called_with(False)


if __name__ == "__main__":
    unittest.main()
