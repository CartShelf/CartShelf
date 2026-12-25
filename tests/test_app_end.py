"""How CartShelf ends (App.run, after its last frame): what must survive is written first, and nothing is loaded ahead any more."""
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


class EndTests(unittest.TestCase):
    def test_the_state_is_saved_first_and_the_loading_ahead_ends(self):
        """2026-12-24: twice a handheld crashed while it closed, with its state not saved yet and threads still reading carts."""
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "roms/gb").mkdir(parents=True)
            (Path(tmp) / "roms/gb/Alpha.gb").write_bytes(b"x")
            app = App(load_config(str(Path(tmp) / "roms"), str(Path(tmp) / "data"), dry_run=True, windowed=True), headless=True)
            app.running, app.preload = False, mock.Mock()
            order = []
            with mock.patch.object(app.state, "save", side_effect=lambda *a: order.append("state")), \
                    mock.patch.object(app, "stop_video", side_effect=lambda: order.append("video")), \
                    mock.patch.object(app.perf, "flush", side_effect=lambda *a: order.append("perf")):
                app.preload.stop.side_effect = lambda: order.append("carts")
                app.run()
            pygame.quit()
        self.assertEqual(order[:4], ["state", "carts", "video", "perf"])


if __name__ == "__main__":
    unittest.main()
