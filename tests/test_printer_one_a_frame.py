"""Cart Editor > Label: one new thumbnail a frame (owner 2026-12-03, SP: one frame building every visible thumbnail from its
full-size picture took 19 s). The chosen one first, then the nearest; the rest are plain cards until their turn."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class PrinterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        from cartshelf import menu_look
        menu_look._cache.clear()
        self.addCleanup(menu_look._cache.clear)
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)
        self.app.cfg.animations = False
        self.app.enter_shelf(0)
        self.app.fx.clear()
        self.app.on_action("y")
        st = self.st = self.app.studio
        st.page = "printer"
        st.choices = [("art", Path(f"pic{i}.png")) for i in range(5)]   # (only the names: label_picture is faked below)
        st.printer = 2
        self.made = []
        colours = [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40), (40, 200, 200)]

        def picture(choice):
            self.made.append(choice)
            pic = pygame.Surface((400, 300))
            pic.fill(colours[st.choices.index(choice)])
            return pic
        p = mock.patch.object(st, "label_picture", side_effect=picture)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def frame(self):
        self.app.update(1 / 60, 0)
        self.app.render()

    def test_one_new_thumbnail_a_frame_the_chosen_one_first(self):
        st = self.st
        self.frame()
        self.assertEqual(self.made, [st.choices[2]])                 # the chosen one first
        for _ in range(10):
            self.frame()
        made = list(self.made)
        self.assertEqual(made[0], st.choices[2])
        self.assertEqual(len(made), len(set(made)))                  # each one once
        self.assertLessEqual(abs(st.choices.index(made[1]) - 2), 1)  # then the nearest
        self.frame()
        self.assertEqual(self.made, made)                            # all kept: nothing new

    def test_moving_the_choice_makes_nothing_new_for_the_ones_already_made(self):
        st = self.st
        for _ in range(10):
            self.frame()
        made = list(self.made)
        st.printer = 3                                               # chosen <-> dimmed is a cheap copy, no new picture
        self.frame()
        self.assertEqual(self.made[:len(made)], made)
        self.assertNotIn(st.choices[2], self.made[len(made):])
        self.assertNotIn(st.choices[3], self.made[len(made):])

    def test_on_a_screen_they_are_made_on_a_thread_and_the_page_is_drawn_again(self):
        import threading
        import time
        from cartshelf import poster_look, redraw
        st, threads, hold = self.st, [], threading.Event()

        def make(choice):
            threads.append(threading.current_thread().name)
            hold.wait(10)
            return pygame.Surface((400, 300))
        with mock.patch.object(poster_look, "BACKGROUND", True), mock.patch.object(st, "make_label", side_effect=make):
            self.frame()
            self.assertEqual(self.made, [])                          # nothing in the frame
            hold.set()
            end = time.monotonic() + 10
            while (st.small.running or st.small.todo) and time.monotonic() < end:
                time.sleep(0.01)
            self.assertEqual(set(threads), {"label-thumbs"})
            self.assertTrue(st.small.news())
            self.assertEqual(len(threads), 5)                        # each once, those beside the page too
            self.frame()
            self.assertFalse(st.small.news())
            for i in range(5):
                st.printer = i
                self.frame()
            self.assertEqual((self.made, len(threads)), ([], 5))

    def thumbs(self):
        """{choice index: its thumbnail's centre colour} in one frame."""
        from cartshelf import studio
        rects = {}
        with mock.patch.object(studio.pointer, "hit", lambda rect, kind, arg=None: kind == "pick" and rects.setdefault(arg[0], rect)):
            self.frame()
        c = self.app.canvas
        return {i: tuple(c.get_at((r[0] + r[2] // 2, r[1] + (r[3] - 18) // 2)))[:3] for i, r in rects.items()}

    def test_a_plain_card_until_its_turn_then_the_thumbnail_as_before(self):
        colours = [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40), (40, 200, 200)]
        first = self.thumbs()
        def near(got, want):                                         # (the canvas carries a slight overall tint)
            return all(abs(g - w) <= 8 for g, w in zip(got, want))
        self.assertGreaterEqual(len(first), 2)                       # (the chosen one and at least one more on the page)
        self.assertTrue(near(first[2], colours[2]), first)           # the chosen one, in full
        for i, v in first.items():
            if i != 2:
                self.assertTrue(near(v, (40, 40, 46)), (i, v))       # the rest: plain cards
        for _ in range(10):
            self.frame()
        settled = self.thumbs()
        self.assertEqual(set(settled), set(first))
        for i, v in settled.items():                                 # chosen as is, the others dimmed (x 120 / 255), as before
            want = colours[i] if i == 2 else tuple(ch * 120 // 255 for ch in colours[i])
            self.assertTrue(near(v, want), (i, v, want))
            self.assertFalse(near(v, (40, 40, 46)) and not near(want, (40, 40, 46)), (i, v))


if __name__ == "__main__":
    unittest.main()
