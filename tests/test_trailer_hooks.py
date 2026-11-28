"""Hooks for the PC build's in-label Steam trailers (owner-approved, 2026-11-22; pc/steam_trailers.py by the PC/Lite
session): a game's video can bring its own player (make_player); a Games & Library toggle on PC only."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, video  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class TrailerHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile):
        return App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile),
                   headless=True)

    def test_a_video_with_its_own_player_uses_it_a_path_uses_ffmpeg(self):
        app = self.app("desktop-dev")
        game = app.library["nes"][0]
        made = []

        class Source:                      # like pc.steam_trailers.TrailerSource
            def make_player(self, key, src, now, behind=False):
                made.append((key, behind))
                return mock.Mock(key=key, behind=behind)
        with mock.patch.object(app, "_video_wanted", return_value=game), \
                mock.patch.object(video, "Player") as ffmpeg_player, \
                mock.patch.object(video, "ffmpeg", return_value=None):          # no ffmpeg on this PC
            game.video = Source()
            app.video = None
            app._update_video(100.0)
            self.assertEqual(made, [(game.key, False)])                      # its own player, no ffmpeg needed
            ffmpeg_player.assert_not_called()
            app.video = None
            game.video = Path(self.tmp.name) / "clip.mp4"
            app._update_video(101.0)
            ffmpeg_player.assert_not_called()                                # a file needs ffmpeg: none here
        with mock.patch.object(app, "_video_wanted", return_value=game), \
                mock.patch.object(video, "Player") as ffmpeg_player, \
                mock.patch.object(video, "ffmpeg", return_value="ffmpeg"):
            app.video = None
            app._update_video(102.0)
            ffmpeg_player.assert_called_once_with(game.key, game.video, 102.0, behind=False)   # as always

    def test_toggle_on_pc_only_configures_and_rescans(self):
        self.assertNotIn("Stream Steam trailers", [i.label for i in menus.walk_items(self.app("rg34xx-sp")) for i in [i[1]]])
        pygame.quit()
        app = self.app("pc")
        art = next(i for i in menus.library_page(app).items if i.label == "Art & trailers").action()   # tidy-up 3A
        item = next(i for i in art.items if i.label == "Stream Steam trailers")
        self.assertTrue(item.get())                                  # on by default
        fake = types.ModuleType("cartshelf.pc.steam_trailers")
        fake.configure = mock.Mock()
        with mock.patch.dict(sys.modules, {"cartshelf.pc.steam_trailers": fake}), \
                mock.patch("cartshelf.pc.steam_trailers", fake, create=True), \
                mock.patch.object(app, "rescan_now") as rescan:
            item.change(False)
        fake.configure.assert_called_once_with(app.cfg)
        rescan.assert_called_once_with()
        self.assertFalse(load_config(str(self.roms), str(self.data), dry_run=True).steam_trailers)
        self.assertLessEqual(len(menus.library_page(app).items), 7)


if __name__ == "__main__":
    unittest.main()
