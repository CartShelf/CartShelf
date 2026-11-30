"""Rescan progress screen (2026-11-21, owner chose "Cases on the shelf"): one case per system
on a cream shelf, read systems in their badge colour, the rest as outlines."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class ScanLookTests(unittest.TestCase):
    def setUp(self):
        import pygame
        from cartshelf import art, scale
        self.addCleanup(scale.set_scale, scale.S)
        scale.set_scale(1.0)     # an earlier test may have left the PC's canvas scale
        pygame.init()   # (no pygame.quit here: art caches fonts, and quitting would break them)
        from cartshelf import art
        art.reset_fonts()   # an earlier test may have quit pygame, leaving dead cached fonts
        art._fonts.clear()   # an earlier test may have quit pygame, leaving dead cached fonts
        art._texts.clear()

    def progress(self, done, finished=False):
        from cartshelf.app import ScanProgress
        from cartshelf.systems import SYSTEMS
        p = ScanProgress()
        for i, system in enumerate(SYSTEMS[:done + 1]):      # as library.scan does: before each system ...
            p.update(i, len(SYSTEMS), system, 10 * i)
        if finished:
            p.update(len(SYSTEMS), len(SYSTEMS), None, 10 * done)     # ... and once at the end
        p.finished = finished
        return p

    def case_centre(self, i, total):
        from cartshelf import scan_look as sl
        x0, step, case_w, _ = sl.layout(total, 720)          # (more than 20 systems: the narrowed row, owner's "A")
        return int(x0 + i * step) + case_w // 2, sl.SHELF_Y - 30

    def test_read_systems_are_coloured_and_the_rest_are_outlines(self):
        import pygame
        from cartshelf import badges, scan_look as sl
        from cartshelf.systems import SYSTEMS
        c = pygame.Surface((720, 480))
        n = len(SYSTEMS)
        sl.draw(c, self.progress(4))
        for i in range(4):   # read: the system's badge colour
            got = c.get_at(self.case_centre(i, n))[:3]
            self.assertEqual(got, badges.COLOURS[SYSTEMS[i].id][0])
        empty = c.get_at(self.case_centre(n - 1, n))[:3]   # not read yet: background inside an outline
        self.assertEqual(empty, (18, 18, 24))

    def test_finished_fills_the_shelf(self):
        import pygame
        from cartshelf import badges, scan_look as sl
        from cartshelf.systems import SYSTEMS
        c = pygame.Surface((720, 480))
        n = len(SYSTEMS)
        sl.draw(c, self.progress(n, finished=True))
        got = c.get_at(self.case_centre(n - 1, n))[:3]
        self.assertEqual(got, badges.COLOURS[SYSTEMS[n - 1].id][0])

    def test_the_row_only_narrows_when_it_would_run_off_the_screen(self):
        from cartshelf import scan_look as sl
        for w, total in ((720, 1), (720, 17), (720, 19), (720, 20), (852, 21), (852, 24)):     # as always
            row = total * sl.CASE_W + (total - 1) * sl.CASE_GAP
            self.assertEqual(sl.layout(total, w), ((w - row) // 2, sl.CASE_W + sl.CASE_GAP, sl.CASE_W, row), (w, total))
        for w, total in ((720, 21), (720, 30), (852, 25), (852, 27), (852, 40)):
            x0, step, case_w, row = sl.layout(total, w)
            rects = [(x0 + round(i * step), x0 + round(i * step) + case_w) for i in range(total)]
            self.assertGreaterEqual(x0 - 20, 0, (w, total))                          # the shelf's ends stay on screen
            self.assertLessEqual(x0 - 20 + row + 40, w, (w, total))
            self.assertLessEqual(rects[-1][1], x0 + row + 1, (w, total))
            self.assertLess(case_w, sl.CASE_W, (w, total))
            for (_, right), (left, _) in zip(rects, rects[1:]):
                self.assertGreater(left, right, (w, total))                          # never touching

    def test_a_filtered_list_keeps_each_systems_own_colour(self):
        """The PC and Android leave systems out, and the PC adds its own: case i is the i-th system SCANNED."""
        import pygame
        from cartshelf import badges, library, scan_look as sl
        from cartshelf.app import ScanProgress
        from cartshelf.systems import BY_ID, PC_EMU_SYSTEMS
        from pathlib import Path
        import tempfile
        scanned = [BY_ID[s] for s in ("gba", "nes", "psx", "snes")] + [PC_EMU_SYSTEMS[0]]
        p = ScanProgress()
        with tempfile.TemporaryDirectory() as tmp:
            library.scan(Path(tmp) / "roms", Path(tmp) / "labels", progress=p.update, systems=scanned)
        want = [s.id for s in scanned if s.extensions]
        self.assertEqual(p.ids, want)                          # one each, in order, none added by the final call
        p.finished = True
        c = pygame.Surface((852, 480))
        sl.draw(c, p)
        for i, sid in enumerate(want):
            if sid in badges.COLOURS:
                self.assertEqual(c.get_at((sl.layout(len(want), 852)[0] + i * 34 + 14, sl.SHELF_Y - 30))[:3],
                                 tuple(badges.COLOURS[sid][0]), sid)


if __name__ == "__main__":
    unittest.main()
