"""CartShelf PC's one line for FFmpeg (pc/ffmpeg_line.py; owner, 2026-11-28): asked once, on the shelf where a video wants it, A = Get it
(the download with its progress on the same card), B = Not now; never a page, never a download without Get it. A fake Fetch: nothing is
downloaded."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import ffmpeg_get, pointer, video  # noqa: E402
from cartshelf.pc import ffmpeg_line  # noqa: E402


class FakeFetch:
    made = []

    def __init__(self, *a, **k):
        self.done, self.total, self.state, self.message, self.started = 0, ffmpeg_get.SIZE, "downloading", "", False
        FakeFetch.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.state = "failed"


class Line(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        self.addCleanup(pointer.enable, False)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        for n in ("Amber", "Birch"):
            (base / "roms" / "gba" / f"{n}.gba").write_bytes(b"x")
        FakeFetch.made.clear()
        for p in (mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch("cartshelf.pc.installed_launchers", lambda: set()),
                  mock.patch("cartshelf.pc.esde_install", return_value=None), mock.patch.object(pygame.mouse, "set_visible"),
                  mock.patch.object(ffmpeg_get, "Fetch", FakeFetch), mock.patch.object(video, "ffmpeg", lambda *a, **k: None),
                  mock.patch.dict(os.environ, {"CARTSHELF_PC_DATA": str(base / "data"),
                                               "APPDATA": str(base / "appdata")})):   # (sealed: no real copy of ffmpeg, old data folder too)
            p.start()
            self.addCleanup(p.stop)
        ffmpeg_get._ROOT[:] = []
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.app.cfg.animations = False
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.line = self.app.ffmpeg_line

    def wants_a_video(self):
        game = self.app.game
        game.video = Path("x.mp4")
        with mock.patch.object(type(self.app), "_video_wanted", lambda app, now: game):
            self.app._update_video(100.0)

    def test_asked_once_where_a_video_wants_it_and_nothing_else_moves(self):
        self.assertIsNone(self.line.state)                        # nothing wanted a video yet: no line
        self.wants_a_video()
        self.assertEqual(self.line.state, "ask")
        self.app.render()                                          # drawn on the shelf (no page, no menu)
        self.assertIsNone(self.app.menu)
        self.assertIsNone(self.app.page)
        self.assertEqual(FakeFetch.made, [])                       # never fetched without Get it
        self.app.on_action("right")                                # the shelf's own buttons as ever
        self.assertEqual(self.line.state, "ask")

    def test_get_it_downloads_with_its_progress_then_says_so(self):
        self.wants_a_video()
        self.app.on_action("a")                                    # A = Get it (not Play while it asks)
        self.assertEqual(ffmpeg_get.choice(), "yes")
        self.assertEqual(self.line.state, "getting")
        f = FakeFetch.made[-1]
        self.assertTrue(f.started)
        f.done = 39_000_000
        self.app.render()
        lines = []
        with mock.patch.object(ffmpeg_line, "text", side_effect=lambda size, words, ink: lines.append(words) or pygame.Surface((10, 10))):
            self.line.draw(self.app.canvas, self.app)
        self.assertIn(f"Getting FFmpeg: 39 of {round(ffmpeg_get.SIZE / 1e6)} MB", lines)   # the pin's size
        f.state, f.message = "done", "FFmpeg is ready: video previews work now."
        self.app.update(0.01, 101.0)
        self.assertIsNone(self.line.state)
        self.assertIn("FFmpeg is ready", str(self.app.toast))

    def test_not_now_is_remembered_and_never_asked_again(self):
        self.wants_a_video()
        self.app.on_action("b")
        self.assertEqual((self.line.state, ffmpeg_get.choice()), (None, "not now"))
        self.assertEqual(self.app.mode, "shelf")                   # B answered the line: still on the shelf
        again = ffmpeg_line.Line()
        again.offer(self.app)
        self.assertIsNone(again.state)                             # a new run: not asked again
        self.assertEqual(FakeFetch.made, [])

    def test_once_a_run(self):
        self.wants_a_video()
        self.line.state = None                                     # (as if it went away some other way)
        self.wants_a_video()
        self.assertIsNone(self.line.state)

    def test_the_mouse_answers_it_too(self):
        pointer.enable(True)
        self.wants_a_video()
        self.app.render()
        presses = [h for h in pointer._hits if h[1] == "press"]
        self.assertEqual(len(presses), 2)                          # Get it, Not now
        presses[1][2]()
        self.assertEqual(ffmpeg_get.choice(), "not now")

    def test_the_words_as_given(self):
        mb = round(ffmpeg_get.SIZE / 1e6)                          # follows the pin (tools/ffmpeg_repin.py)
        self.assertEqual(ffmpeg_get.ASK, f"Video previews need FFmpeg (about {mb} MB, from FFmpeg-Builds on GitHub). Get it?")
        self.assertEqual(ffmpeg_line.wrap(ffmpeg_get.ASK, 15, 10_000), [ffmpeg_get.ASK])


class OnTheHandheld(unittest.TestCase):
    def test_none(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "roms" / "gba").mkdir(parents=True)
            (Path(t) / "roms" / "gba" / "A.gba").write_bytes(b"x")
            from cartshelf.app import App
            from cartshelf.config import load_config
            app = App(load_config(str(Path(t) / "roms"), str(Path(t) / "data"), dry_run=True, windowed=True, profile="rg34xx-sp"), headless=True)
            self.assertIsNone(app.ffmpeg_line)
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
