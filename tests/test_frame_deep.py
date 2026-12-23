"""`frames deep` (frame_deep.py): processor time, costly calls and the other threads beside each frame's parts."""
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import pygame

from cartshelf import art, frame_deep, frame_times, gpu_carts, tilt3d
from tests.test_frame_times import Base, rows_of


def wrapped():
    return (tilt3d._turn, art.render_media, art._at_rest, art.text, pygame.transform.smoothscale, pygame.transform.scale, pygame.image.load,
            art.ArtCache._label_args, art.ArtCache.look_ahead, art.ArtCache._base, gpu_carts.GpuCarts._upload, gpu_carts.GpuCarts._draw_cart)


class DeepTests(Base):
    def test_rows_and_everything_put_back(self):
        before = wrapped()
        frame_times.start(self.csv, deep=True)
        self.assertTrue(all(a is not b for a, b in zip(wrapped(), before)))       # every name in the list exists and is timed
        self.on_shelf()
        self.steps(10)
        self.assertEqual(frame_times.stop()[0], 10)
        self.assertEqual(wrapped(), before)
        rows = rows_of(self.csv)
        self.assertEqual(list(rows[0]), list(frame_times.COLUMNS + frame_deep.COLUMNS))
        for r in rows:
            parts = sum(float(r[p + "_ms"]) for p in frame_times.PARTS)
            self.assertAlmostEqual(parts, float(r["total_ms"]), delta=0.02 * len(frame_times.PARTS) + 0.05)
            self.assertLessEqual(float(r["cpu_ms"]), float(r["work_ms"]) + 1.0)
        self.assertTrue(any(r["calls"] for r in rows))
        self.assertTrue(any("built:printed" in r["counts"] for r in rows))          # (these games have no pictures)

    @unittest.skipUnless(hasattr(time, "pthread_getcpuclockid"), "needs each thread's own clock")
    def test_a_busy_thread_is_named_with_its_place(self):
        stop = threading.Event()

        def work():
            while not stop.is_set():
                sum(range(2000))
        t = threading.Thread(target=work, name="busy-one", daemon=True)
        t.start()
        self.addCleanup(t.join, 2)
        self.addCleanup(stop.set)
        with mock.patch.object(frame_deep, "SLOW_MS", 0.0):
            frame_times.start(self.csv, deep=True)
            real = self.app.update
            with mock.patch.object(self.app, "update", lambda *a: (time.sleep(0.03), real(*a))[1]):
                self.steps(4)
            frame_times.stop()
        rows = rows_of(self.csv)
        self.assertTrue(any("busy-one" in r["threads"] and "busy-one" in r["doing"] for r in rows), rows)
        for r in rows:                       # update slept: the clock ran, the processor didn't
            self.assertGreater(float(r["work_ms"]) - float(r["cpu_ms"]), 15)

    def test_asked_for_before_a_game_counts_once(self):
        mark = self.dir / "next"
        mark.touch()
        with mock.patch.multiple(frame_deep, NEXT=str(mark), CSV=str(self.csv)):
            frame_times.from_env()
            self.assertIsNotNone(frame_times._rec.deep)
            self.assertEqual(frame_times._rec.path, Path(self.csv))
            frame_times.stop(write=False)
            self.assertFalse(mark.exists())
            frame_times.from_env()
            self.assertFalse(frame_times.on())


if __name__ == "__main__":
    unittest.main()
