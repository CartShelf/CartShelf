"""Frame times by part (frame_times.py; owner-approved 2026-12-04, measuring whether the SP's display-engine layers would help the
shelf's animations): off unless turned on, every frame cut into parts that add up to it, the "of which" wrappers only while on,
the remote command the SP driver uses."""
import csv
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import frame_times, remote_cmd  # noqa: E402

SCENE = ("background", "bar_back", "covers", "text", "top_bar", "bar_front", "fade")


def rows_of(path) -> list:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        roms = self.dir / "roms"
        (roms / "gb").mkdir(parents=True)
        for n in ("Alpha.gb", "Beta.gb", "Gamma.gb", "Delta.gb"):
            (roms / "gb" / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(self.dir / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)
        self.addCleanup(lambda: frame_times.stop(write=False))
        self.csv = self.dir / "frames.csv"

    def tearDown(self):
        frame_times.stop(write=False)
        self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def steps(self, n, quick=True):
        """n frames through App.step (the real frame: wait, input, update, render, present). `quick`: no frame-rate wait."""
        if quick:
            with mock.patch.object(self.app, "_wait", return_value=[]):
                for _ in range(n):
                    self.app.step()
        else:
            for _ in range(n):
                self.app.step()

    def on_shelf(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gb"))


class OffTests(Base):
    def test_off_nothing_is_kept_or_wrapped(self):
        import pygame as pg
        from cartshelf import art, wall_scene
        before = (art.render_media, pg.image.load, pg.transform.smoothscale, wall_scene.draw_board)
        self.assertFalse(frame_times.on())
        self.steps(5)
        self.assertIsNone(frame_times._rec)
        self.assertEqual((art.render_media, pg.image.load, pg.transform.smoothscale, wall_scene.draw_board), before)
        self.assertEqual(frame_times.stop(), (0, None, 0))                 # nothing written

    def test_the_calls_cost_next_to_nothing_while_off(self):
        """About 20 calls a frame; 100,000 of them stay far under a frame's time."""
        t = time.perf_counter()
        for _ in range(100000):
            frame_times.cut("covers")
        self.assertLess(time.perf_counter() - t, 0.5)


class OnTests(Base):
    def test_the_parts_add_up_to_each_frame(self):
        self.app.theme.bar_mode = "all"                  # the bottom bar on (the SP's carts have it)
        rec = frame_times.start(self.csv)
        seen = set()
        real_cut = rec.cut
        rec.cut = lambda name: (seen.add(name), real_cut(name))
        self.on_shelf()
        self.steps(12)
        self.assertEqual(seen, set(frame_times.PARTS))                           # every cut reached in a shelf's frames
        n, path, past = frame_times.stop()
        self.assertEqual((n, Path(path), past), (12, self.csv, 0))
        rows = rows_of(self.csv)
        self.assertEqual(list(rows[0]), list(frame_times.COLUMNS))
        for r in rows:
            parts = sum(float(r[p + "_ms"]) for p in frame_times.PARTS)
            self.assertAlmostEqual(parts, float(r["total_ms"]), delta=0.02 * len(frame_times.PARTS) + 0.05)
            self.assertAlmostEqual(float(r["work_ms"]), float(r["total_ms"]) - float(r["wait_ms"]), delta=0.02)
            self.assertEqual(r["screen"], "shelf:gb")
        for p in ("background", "bar_back", "covers", "text", "bar_front"):
            self.assertTrue(any(float(r[p + "_ms"]) > 0.01 for r in rows), p)          # the parts with work in them, timed
        # (present_blit: a headless App draws on the window itself; on the SP the canvas is blitted onto it)
        self.assertEqual({r["fx"] for r in rows[:2]} & {"enter"}, {"enter"})       # the shelf's opening, named
        times = [float(r["t"]) for r in rows]
        self.assertEqual(times, sorted(times))
        self.assertLessEqual(times[-1], time.monotonic())                          # the driver's clock (time.monotonic)

    def test_the_wait_is_its_own_part(self):
        frame_times.start(self.csv)
        self.steps(3, quick=False)                       # Systems page, still: 15 a second, so ~66 ms each in the wait
        frame_times.stop()
        rows = rows_of(self.csv)
        self.assertGreater(max(float(r["wait_ms"]) for r in rows), 20)
        self.assertTrue(all(r["screen"] == "systems" for r in rows))

    def test_a_menu_is_the_overlays(self):
        frame_times.start(self.csv)
        self.app.open_menu()
        self.steps(4)
        frame_times.stop()
        rows = rows_of(self.csv)
        self.assertTrue(all(r["screen"].startswith("menu:") for r in rows))
        self.assertTrue(all(float(r["overlays_ms"]) > 0 for r in rows))
        self.assertTrue(all(float(r["covers_ms"]) == 0 for r in rows[1:]))      # behind a menu: the kept backdrop, no carts

    def test_of_which_only_on_the_main_thread_and_put_back_after(self):
        import pygame as pg
        real_load = pg.image.load
        rec = frame_times.start(self.csv)
        self.assertIsNot(pg.image.load, real_load)
        pic = self.dir / "p.png"
        pygame.image.save(pygame.Surface((4, 4)), str(pic))
        frame_times.begin()
        pg.image.load(str(pic))                                    # this thread: counted
        t = threading.Thread(target=lambda: [pg.image.load(str(pic)) for _ in range(50)])
        t.start()
        t.join()                                                   # another thread's: not
        self.assertGreater(rec.extra["art"], 0)
        once = rec.extra["art"]
        pg.transform.smoothscale(pg.image.load(str(pic)), (8, 8))  # nested in one counted call... (two calls here, both outermost)
        self.assertGreater(rec.extra["art"], once)
        frame_times.stop(write=False)
        self.assertIs(pg.image.load, real_load)                    # the wrappers out again

    def test_the_limit(self):
        frame_times.start(self.csv, limit=3)
        self.steps(5)
        n, _, past = frame_times.stop()
        self.assertEqual((n, past), (3, 2))

    def test_on_again_starts_afresh(self):
        frame_times.start(self.csv)
        self.steps(2)
        frame_times.start(self.csv)
        self.steps(3)
        self.assertEqual(frame_times.stop()[0], 3)

    def test_from_the_environment_and_written_at_the_end(self):
        with mock.patch.dict(os.environ, {frame_times.ENV: str(self.csv)}):
            frame_times.from_env()
        self.assertTrue(frame_times.on())
        self.steps(2)
        self.app.running = False
        with mock.patch.object(self.app, "step"):
            self.app.run()                                         # App.run's end writes what was recorded
        self.assertFalse(frame_times.on())
        self.assertEqual(len(rows_of(self.csv)), 2)


class CommandTests(Base):
    def setUp(self):
        super().setUp()
        self.app.cfg.profile = "rg34xx-sp"
        self.ch = remote_cmd.Channel(self.dir)
        self.t = 100.0
        patcher = mock.patch.object(frame_times, "DEVICE_CSV", str(self.csv))
        patcher.start()
        self.addCleanup(patcher.stop)

    def send(self, text):
        (self.dir / remote_cmd.REQUEST).write_text(text, encoding="utf-8")
        self.t += 1
        self.ch.check(self.app, self.t)
        return (self.dir / remote_cmd.RESULT).read_text(encoding="utf-8").strip()

    def test_on_off_and_the_csv(self):
        self.assertEqual(self.send("frames on"), f"ok frames on -> {self.csv}")
        self.steps(4)
        self.assertEqual(self.send("frames off"), f"ok frames off: 4 frames -> {self.csv}")
        self.assertEqual(len(rows_of(self.csv)), 4)
        self.assertEqual(self.send("frames off"), "error frames were not on")
        self.assertTrue(self.send("frames sideways").startswith("error frames takes"))

    def test_where_says_the_choice_so_a_driver_never_starts_a_game(self):
        self.app.home_i = [s.id for s in self.app.shelves].index("gb")
        self.assertEqual(self.send("frames where"),
                         f"ok systems sel=gb kind=system games=4 data={self.cfg.data_dir} frames=off")
        self.on_shelf()
        self.app.set_index(2)
        self.assertEqual(self.send("frames where"), f"ok shelf:gb index=2 games=4 data={self.cfg.data_dir} frames=off")
        self.app.open_menu()
        self.assertTrue(self.send("frames where").startswith("ok menu:"))

    def test_refused_while_a_game_runs(self):
        self.app.game_running = True
        self.assertEqual(self.send("frames on"), "error a game is running")
        self.assertFalse(frame_times.on())


def frame(w, h, fill=(30, 30, 30)):
    return bytearray(bytes(fill) * (w * h))


def paint(buf, w, x0, y0, x1, y1, colour_at):
    for y in range(y0, y1):
        for x in range(x0, x1):
            i = (y * w + x) * 3
            buf[i:i + 3] = bytes(colour_at(x, y))


def stripes(x, y):
    """A pattern with no repeats along a row (so a shift is found once)."""
    return ((x * 7 + y * 3) % 251, (x * x + y) % 241, (x * 13 + 5 * y) % 239)


class RegionUnitTests(unittest.TestCase):
    W, H = 160, 96

    def test_changed_tiles_and_their_regions(self):
        a = frame(self.W, self.H)
        b = bytearray(a)
        paint(b, self.W, 20, 5, 22, 7, lambda x, y: (255, 0, 0))            # one tile: (1, 0)
        paint(b, self.W, 100, 40, 140, 60, lambda x, y: (0, 255, 0))        # tiles x 6-8, y 2-3
        tiles = frame_times.changed_tiles(bytes(a), bytes(b), self.W, self.H, 16)
        self.assertEqual(tiles, {(1, 0)} | {(x, y) for x in (6, 7, 8) for y in (2, 3)})
        self.assertEqual(sorted(frame_times.clusters(tiles)), [(1, 0, 2, 1), (6, 2, 9, 4)])
        self.assertEqual(frame_times.changed_tiles(bytes(a), bytes(a), self.W, self.H, 16), set())

    def test_a_sideways_move_is_found(self):
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        paint(a, self.W, 0, 30, self.W, 70, stripes)
        paint(b, self.W, 0, 30, self.W, 70, lambda x, y: stripes(x + 6, y))  # the strip moved 6 px left
        self.assertEqual(frame_times.classify(bytes(a), bytes(b), self.W, (0, 30, self.W, 70)), "move:-6:0")

    def test_an_upward_move_is_found(self):
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        paint(a, self.W, 10, 0, 150, self.H, stripes)
        paint(b, self.W, 10, 0, 150, self.H, lambda x, y: stripes(x, y + 9))
        self.assertEqual(frame_times.classify(bytes(a), bytes(b), self.W, (10, 10, 150, 80)), "move:0:-9")

    def test_a_move_by_a_fraction_of_a_pixel_is_near(self):
        def smooth(x, y):
            return (int(128 + 100 * __import__("math").sin(x / 9.0 + y / 23.0)), (x * 2 + y) % 200, (y * 3) % 220)
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        paint(a, self.W, 0, 30, self.W, 94, smooth)
        paint(b, self.W, 0, 30, self.W, 94, lambda x, y: tuple(min(255, c + (x + y) % 3) for c in smooth(x + 5, y)))
        self.assertEqual(frame_times.classify(bytes(a), bytes(b), self.W, (0, 30, self.W, 94)), "near:-5:0")

    def test_a_far_repeat_is_not_a_move(self):
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        with mock.patch.object(frame_times, "MAX_DX", 3):
            paint(a, self.W, 0, 30, self.W, 70, stripes)
            paint(b, self.W, 0, 30, self.W, 70, lambda x, y: stripes(x + 6, y))
            self.assertFalse(frame_times.classify(bytes(a), bytes(b), self.W, (0, 30, self.W, 70)).startswith("move:"))

    def test_a_veil_is_a_fade(self):
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        paint(a, self.W, 0, 0, self.W, self.H, stripes)
        paint(b, self.W, 0, 0, self.W, self.H, lambda x, y: tuple(int(c * 0.5) for c in stripes(x, y)))
        self.assertEqual(frame_times.classify(bytes(a), bytes(b), self.W, (0, 0, self.W, self.H)), "fade:0.50")

    def test_new_pixels_are_new(self):
        a, b = frame(self.W, self.H), frame(self.W, self.H)
        paint(a, self.W, 0, 0, self.W, self.H, stripes)
        paint(b, self.W, 0, 0, self.W, self.H, lambda x, y: ((x * y) % 256, (x ^ y) % 256, (x * 31 + y * 17) % 256))
        self.assertEqual(frame_times.classify(bytes(a), bytes(b), self.W, (0, 0, self.W, self.H)), "new")
        flat = frame(self.W, self.H, (90, 90, 90))                           # from one colour: can't be told, so new
        self.assertEqual(frame_times.classify(bytes(frame(self.W, self.H)), bytes(flat), self.W, (0, 0, 32, 32)), "new")


class RegionModeTests(Base):
    def test_a_scrolling_shelf_has_regions_and_the_compare_is_left_out_of_the_times(self):
        regions = self.dir / "regions.csv"
        frame_times.start(self.csv, regions=regions)
        self.on_shelf()
        self.steps(8)
        self.app.set_index(1)                                               # the shelf scrolls to the next cart
        self.steps(10)
        n, _, _ = frame_times.stop()
        self.assertEqual(frame_times.regions_written(), (17, regions))      # every frame after the first
        rows = rows_of(regions)
        self.assertEqual(list(rows[0]), list(frame_times.REGION_COLUMNS))
        self.assertTrue(any(int(r["tiles_changed"]) > 0 for r in rows))
        for r in rows:
            self.assertTrue(r["screen"].startswith("shelf:"))
            bits = int(r["tiles"], 16)
            self.assertEqual(bin(bits).count("1"), int(r["tiles_changed"]))
            for part in filter(None, r["regions"].split(";")):
                if part.startswith("+"):
                    continue
                x, y, w, h, kind = part.split(",")
                self.assertTrue(kind == "new" or kind.startswith(("move:", "near:", "fade:")), kind)
        for r in rows_of(self.csv):
            parts = sum(float(r[p + "_ms"]) for p in frame_times.PARTS)
            self.assertAlmostEqual(parts, float(r["total_ms"]), delta=0.02 * len(frame_times.PARTS) + 0.05)

    def test_the_timing_mode_has_no_regions(self):
        frame_times.start(self.csv)
        self.steps(3)
        frame_times.stop()
        self.assertIsNone(frame_times.regions_written())

    def test_push_times(self):
        pygame.display.init()
        pygame.display.set_mode((120, 80))
        got = frame_times.push_times(5)
        self.assertEqual(set(got), {"flip", "rect64", "strip48"})
        self.assertTrue(all(0 <= m <= p for m, p in got.values()))


class RegionCommandTests(CommandTests):
    def test_regions_on_and_off(self):
        regions = self.dir / "r.csv"
        with mock.patch.multiple(frame_times, REGIONS_CSV=str(regions), REGION_PASS_CSV=str(self.dir / "rp.csv")):
            self.assertTrue(self.send("frames regions").startswith(f"ok frames regions -> {regions}"))
            self.steps(3)
            self.assertEqual(self.send("frames off"), f"ok frames off: 3 frames -> {self.dir / 'rp.csv'}; 2 region rows -> {regions}")
        self.assertEqual(len(rows_of(regions)), 2)

    def test_push(self):
        self.assertTrue(self.send("frames sideways").startswith("error frames takes on, deep, regions, off, where or push"))
        self.send("frames on")
        self.assertEqual(self.send("frames push"), "error push while recording: frames off first")
        self.send("frames off")
        pygame.display.init()
        pygame.display.set_mode((120, 80))
        got = self.send("frames push")
        self.assertRegex(got, r"^ok push flip=[\d.]+/[\d.]+ rect64=[\d.]+/[\d.]+ strip48=[\d.]+/[\d.]+ \(median/p95 ms\)$")


if __name__ == "__main__":
    unittest.main()
