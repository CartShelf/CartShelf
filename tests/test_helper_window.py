"""Scrape Helper: the window's size, and step 1 on a screen too small for it."""
import os
import tempfile
import tkinter as tk
import unittest
from unittest import mock


class WindowSizeTests(unittest.TestCase):
    def open(self, area, percent=100):
        from scrapehelper import cards, store, ui
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {k: tmp.name for k in
                                           ("CARTSHELF_HELPER_HOME", "APPDATA", "LOCALAPPDATA")})
        for p in (env, mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[]),
                  mock.patch.object(ui, "work_area", return_value=area)):
            p.start()
            self.addCleanup(p.stop)
        try:
            root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(str(e))
        self.addCleanup(self.close, root)
        root.tk.call("tk", "scaling", percent / 100 * 96 / 72)       # display scaling
        root.overrideredirect(True)
        root.attributes("-alpha", 0.0)
        root.lower()
        w = ui.Window(root, store.Settings())
        for _ in range(8):
            root.update()
        return root, w

    def close(self, root):
        try:
            root.destroy()
        except tk.TclError:
            pass        # closed already

    def last(self, w):
        out, todo = None, [w.what.inner]
        while todo:
            x = todo.pop()
            todo += x.winfo_children()
            if x.winfo_class() == "TCheckbutton" and "original" in str(x.cget("text")):
                out = x
        return out

    def bottom_seen(self, w):
        x = self.last(w)
        return x.winfo_rooty() + x.winfo_height() <= w.what.canvas.winfo_rooty() + w.what.canvas.winfo_height()

    def test_a_big_screen_shows_all_of_step_1_without_a_scroll_bar(self):
        root, w = self.open((0, 0, 1920, 1400, 16, 39))
        self.assertGreaterEqual(root.winfo_height(), 740)
        self.assertFalse(w.what.needed)
        self.assertFalse(w.what.bar.winfo_manager())
        self.assertTrue(self.bottom_seen(w))

    def test_a_small_screen_keeps_the_window_inside_and_scrolls(self):
        root, w = self.open((0, 0, 1366, 720, 16, 39))
        self.assertLessEqual(root.winfo_height(), 720 - 39)
        self.assertLessEqual(root.winfo_width(), 1366 - 16)
        self.assertTrue(w.what.bar.winfo_manager())
        self.assertFalse(self.bottom_seen(w))
        w.next.update()
        self.assertLessEqual(w.next.winfo_rooty() + w.next.winfo_height(), root.winfo_rooty() + root.winfo_height())
        self.last(w).event_generate("<FocusIn>")       # Tab to it
        root.update()
        self.assertTrue(self.bottom_seen(w))

    def test_the_wheel_reaches_the_end(self):
        root, w = self.open((0, 0, 1366, 720, 16, 39))
        for _ in range(60):
            w.what.wheel(mock.Mock(delta=-120))
        root.update()
        self.assertTrue(self.bottom_seen(w))

    def test_making_the_window_taller_drops_the_scroll_bar(self):
        root, w = self.open((0, 0, 1366, 720, 16, 39))
        root.geometry("1080x1000")
        for _ in range(8):
            root.update()
        self.assertFalse(w.what.bar.winfo_manager())
        self.assertEqual(w.what.canvas.canvasy(0), 0)

    def test_the_whole_window_is_on_the_screen_at_every_scaling(self):
        """Not left to Windows: it cascades new windows, so Back / Next could open below the screen (2026-11-23)."""
        import re
        from scrapehelper import ui
        real = tk.Tk.geometry
        for percent, aw, ah in ((200, 2880, 1704), (100, 1920, 1032), (125, 1920, 1020), (150, 1920, 1008),
                                (150, 2560, 1368), (200, 2560, 1344), (100, 2560, 1392), (100, 1366, 720),
                                (125, 1366, 708)):
            with self.subTest(percent=percent, screen=(aw, ah)):
                x, y, edge, bar = 40, 30, 16, 39 * percent // 100       # a taskbar on the left / top
                asked = []

                def geometry(root, new=None):
                    asked.append(new)
                    return real(root, new)
                with mock.patch.object(ui.tk.Tk, "geometry", geometry):
                    self.close(self.open((x, y, aw, ah, edge, bar), percent)[0])    # one window at a time
                got = [re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", g) for g in asked if g and "x" in g][-1]
                self.assertIsNotNone(got, f"size without a place: {asked}")
                w, h, left, top = map(int, got.groups())
                self.assertGreaterEqual(left, x)
                self.assertGreaterEqual(top, y)
                self.assertLessEqual(left + w + edge, x + aw)
                self.assertLessEqual(top + h + bar, y + ah)


if __name__ == "__main__":
    unittest.main()
