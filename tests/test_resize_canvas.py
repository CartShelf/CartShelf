"""App.resize_canvas (Android C4, 2026-11-22): the Flip folds to its cover screen and opens again without a restart.
The real App, in its own process (it sets the draw scale for the whole process): 1680x720 -> 1080x1192 -> 1680x720,
every screen drawn at each size (shelf, Systems page, START menu, search, the resume prompt), the selection kept, the
compact view only on the narrow canvas, and nothing left at the old size."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = r"""
import os, sys, time
from pathlib import Path
root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
roms = out / "roms"
(roms / "gba").mkdir(parents=True)
for t in ("Aurora Run", "Brick Garden", "Comet Kid", "Deep Lake"):
    (roms / "gba" / f"{t}.gba").write_bytes(b"\0" * 16)
from cartshelf import profiles
profiles.PROFILES["test-resize"] = profiles.Profile("test-resize", "lite", roms, out / "data", dry_run=True,
                                                    fullscreen=False, width=1120, height=480, draw_scale=1.5)
os.environ["CARTSHELF_PROFILE"] = "test-resize"
import pygame
from cartshelf.app import App
from cartshelf.config import load_config
from cartshelf import compact_look, resume, video
calls = []
real = compact_look.draw
compact_look.draw = lambda *a: (calls.append(1), real(*a))[1]
app = App(load_config(str(roms), str(out / "data"), dry_run=True, windowed=True, scale=1), headless=True)
def settle(s):
    t = 0.0
    while t < s:
        app.update(1 / 60, time.monotonic() + t); t += 1 / 60
def screens(tag):
    calls.clear()
    app.render(); shelf = app.canvas.copy()
    app.on_action("start"); settle(0.5); app.render(); menu_size = app.canvas.get_size()
    app.on_action("start"); settle(0.5)
    app.on_action("l"); settle(0.5); app.render(); search_size = app.canvas.get_size()
    app.search = None; settle(0.3)
    state = resume.SavedState(out / "x.state", time.time() - 60, 10)
    app.resume_prompt = (app.game, resume.ResumePrompt(app.game.title, state))
    app.render(); prompt_size = app.canvas.get_size(); app.resume_prompt = None
    app.on_action("b"); settle(0.8); app.render(); home_mode = app.mode
    app.on_action("a"); settle(0.8)
    app.set_index(2); settle(0.5)
    pygame.image.save(shelf, str(out / f"{tag}.png"))
    print(tag, "canvas", app.canvas.get_size(), "cfg", (app.cfg.width, app.cfg.height), "video", video.SCREEN,
          "renderer", (app.renderer.w, app.renderer.h), "screens", menu_size, search_size, prompt_size,
          "home", home_mode, "index", app.index, "compact_calls", len(calls), "window_is_canvas",
          app.canvas is app.window)
settle(1.0); app.on_action("a"); settle(1.0); app.set_index(2); settle(0.5)
screens("wide")
print("resized", app.resize_canvas(1080, 1192)); screens("cover")
print("same", app.resize_canvas(1080, 1192))
print("resized", app.resize_canvas(1680, 720)); screens("wide_again")
"""


class ResizeCanvasTests(unittest.TestCase):
    def test_fold_unfold_keeps_everything_and_redraws_at_the_new_size(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
            r = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), d], env=env, cwd=str(ROOT),
                               capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-3000:])
            lines = {ln.split(" ", 1)[0]: ln for ln in r.stdout.splitlines()}
            wide, cover, again = lines["wide"], lines["cover"], lines["wide_again"]
            for ln, size in ((wide, "(1680, 720)"), (cover, "(1080, 1192)"), (again, "(1680, 720)")):
                self.assertIn(f"canvas {size} cfg {size} video {size} renderer {size} screens {size} {size} {size}",
                              ln)
                self.assertIn("home home", ln)                # Back reached the Systems page at every size
                self.assertIn("index 2", ln)                  # the selection is kept
            for ln in (cover, again):                         # after a resize the canvas is never the old window
                self.assertIn("window_is_canvas False", ln)   # (at start it may be the window: the normal path)
            self.assertIn("compact_calls 0", wide)
            self.assertNotIn("compact_calls 0", cover)        # the narrow canvas draws the compact view
            self.assertIn("compact_calls 0", again)
            self.assertEqual([ln for ln in r.stdout.splitlines() if ln.startswith(("resized", "same"))],
                             ["resized True", "same False", "resized True"])


if __name__ == "__main__":
    unittest.main()
