"""The selected cart's bob alone is drawn at App.BOB_FPS (15), not 30 (owner-approved 2026-12-04, the third change from the SP
frame-parts measurement). Everything that needed 30 or more still gets it: a fade, a level card, a video, anything moving."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import redraw  # noqa: E402


class BobRate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for sid, ext in (("gba", "gba"), ("psx", "cue")):
            (d / "roms" / sid).mkdir(parents=True)
            for i in range(3):
                (d / "roms" / sid / f"Game {i}.{ext}").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True), headless=True)
        self.app.cfg.animations = True
        self.on_shelf("gba")

    def tearDown(self):
        self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def on_shelf(self, sid):
        app = self.app
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.fx.items.clear()                       # (the shelf's way in, done)
        app.cam, app.shelf_t, app.shelf_label = float(app.index), 1.0, None

    def rate(self):
        return self.app._frame_rate()[0]

    def test_the_bob_alone_is_15(self):
        self.assertTrue(self.app.idle_motion)
        self.assertFalse(self.app.animating)
        self.assertEqual(self.app.BOB_FPS, 15)
        self.assertEqual(self.rate(), 15)

    def test_on_the_pc_too(self):
        """(The PC's own still-screen rate is lower; the bob keeps its 15.)"""
        self.app.pointer = SimpleNamespace(squeezing=lambda: False, busy=lambda: False)
        with mock.patch.object(type(self.app), "PC_IDLE_FPS", 5):
            self.assertEqual(self.rate(), 15)

    def test_the_wait_is_a_fifteenth_of_a_second(self):
        """(rest.wait_for_event since 2026-12-10: it sleeps between looks instead of pygame.event.wait's 1 ms polling.)"""
        waited = []
        self.app._last_frame = time.perf_counter()
        with mock.patch("cartshelf.rest.wait_for_event", lambda s, poll=None: waited.append(s)), \
                mock.patch("pygame.event.get", return_value=[]):
            self.app._wait()
        self.assertEqual(len(waited), 1)
        self.assertTrue(0.055 <= waited[0] <= 0.067, waited)

    def test_a_press_still_ends_the_wait_at_once(self):
        """(The wait looks for a press every rest.POLL_S and returns on it, so the slower bob adds no lag.)"""
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT)
        self.app._last_frame = time.perf_counter()
        t0 = time.monotonic()
        with mock.patch("pygame.event.peek", return_value=True), mock.patch("pygame.event.get", return_value=[press]):
            self.assertEqual(self.app._wait(), [press])
        self.assertLess(time.monotonic() - t0, 0.03)

    def test_the_bob_follows_the_clock_not_the_frames(self):
        """The same moment looks the same at any frame rate: the bob is sin(t), t the real time since the start."""
        def at(t):
            self.app.t = t
            self.app.render()
            return pygame.image.tobytes(self.app.canvas, "RGB")
        with mock.patch.object(type(self.app.renderer), "clock_text", lambda r: "12:00"):
            a, b = at(3.0), None
            for _ in range(200):                        # (until the carts' art is in: the same picture twice)
                time.sleep(0.01)
                a, b = at(3.0), a
                if a == b:
                    break
            self.assertTrue(a == b, "never settled")
            self.assertTrue(at(3.4) != a, "the bob didn't move")
            self.assertTrue(at(3.0) == a, "the same moment looks different")

    def test_the_bob_is_still_drawn_on_every_frame(self):
        """(redraw.py: the bob is live, so each of the 15 frames is drawn, never skipped.)"""
        self.app._renders = 100                         # (past the start-up frames)
        self.assertEqual(redraw.live(self.app, time.monotonic()), "cart bob")

    def test_a_fade_a_level_card_a_video_keep_30(self):
        app = self.app
        app.shelf_label = ("Game Boy Advance", app.t)
        self.assertEqual(self.rate(), 30)
        app.shelf_label = None
        app.level_popup = ("brightness", 40, time.monotonic())
        with mock.patch("cartshelf.osd.alpha", return_value=0.5):
            self.assertEqual(self.rate(), 30)
        app.level_popup = None
        app.video = SimpleNamespace(wants_frames=True)
        self.assertEqual(self.rate(), 30 if app.build == "pc" else app.VIDEO_FPS)     # idle heat: a 12 fps clip, drawn at 15
        app.video = None
        self.assertEqual(self.rate(), 15)

    def test_moving_is_full_speed(self):
        with mock.patch.object(type(self.app), "animating", property(lambda app: True)):
            self.assertEqual(self.app._frame_rate(), (self.app.cfg.fps, True))

    def test_a_disc_rests_still(self):
        self.on_shelf("psx")
        self.assertFalse(self.app.idle_motion)
        self.assertEqual(self.rate(), 15)          # the handheld's still screen, as always

    def test_animations_off(self):
        self.app.cfg.animations = False
        self.assertFalse(self.app.idle_motion)
        self.assertEqual(self.rate(), 15)

    def test_the_screensaver_cap_still_applies(self):
        with mock.patch.object(type(self.app.saver), "fps_cap", lambda s: 10):
            self.assertEqual(self.rate(), 10)


if __name__ == "__main__":
    unittest.main()


class IdleHeat(BobRate):
    """Idle heat (2026-12-08, SP 1 at ~61 C on the menu: main.py ~79 %, a looping video snap's ffmpeg ~48 %). After
    App.IDLE_STILL_S without a press the bob rests, a clip stops and a still screen drops to App.IDLE_FPS; a press brings
    it all back."""

    def idle_for(self, s):
        self.app.last_press = time.monotonic() - s

    def press(self):
        self.app.last_press = time.monotonic()

    def test_a_real_press_in_step_counts(self):
        self.idle_for(self.app.IDLE_STILL_S + 5)
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0)
        with mock.patch.object(type(self.app), "_wait", return_value=[press]):
            self.app.step()
        self.assertFalse(self.app.long_idle())

    def test_a_busy_screensaver_doesnt_keep_it_awake(self):
        """SP 1, 2026-12-08: Saver.update(busy=...) resets the saver's last_input every frame while anything counts as busy
        (a loading / ended card, a background job): that kept the still screen at 15 fps and ~70 % CPU. Only presses count."""
        self.idle_for(self.app.IDLE_STILL_S + 5)
        self.app.saver.update(busy=True)
        self.assertTrue(self.app.long_idle())
        self.assertFalse(self.app.idle_motion)

    def test_a_video_snap_is_drawn_at_15_not_30(self):
        self.app.build = "sp"
        self.app.video = SimpleNamespace(wants_frames=True)
        self.assertEqual(self.app.VIDEO_FPS, 15)
        self.assertEqual(self.rate(), 15)

    def test_the_pc_keeps_30_for_its_clips(self):
        self.app.build = "pc"
        self.app.pointer = SimpleNamespace(squeezing=lambda: False, busy=lambda: False)
        self.app.video = SimpleNamespace(wants_frames=True)
        self.assertEqual(self.rate(), 30)

    def test_the_bob_rests_after_a_minute_without_a_press(self):
        self.idle_for(self.app.IDLE_STILL_S - 1)
        self.assertTrue(self.app.idle_motion)
        self.idle_for(self.app.IDLE_STILL_S + 1)
        self.assertFalse(self.app.idle_motion)
        self.app._renders = 100
        self.assertNotEqual(redraw.live(self.app, time.monotonic()), "cart bob")
        self.assertEqual(self.rate(), self.app.IDLE_FPS)

    def test_a_press_brings_the_bob_and_the_rate_back(self):
        self.idle_for(self.app.IDLE_STILL_S + 5)
        self.assertEqual(self.rate(), self.app.IDLE_FPS)
        self.press()
        self.assertTrue(self.app.idle_motion)
        self.assertEqual(self.rate(), 15)

    def test_a_still_screen_drops_to_idle_fps_only_after_the_minute(self):
        self.on_shelf("psx")                         # (a disc: no bob)
        self.idle_for(10)
        self.assertEqual(self.rate(), 15)
        self.idle_for(self.app.IDLE_STILL_S + 1)
        self.assertEqual(self.rate(), self.app.IDLE_FPS)

    def test_the_screensavers_slide_show_keeps_its_rate(self):
        self.on_shelf("psx")
        self.idle_for(self.app.IDLE_STILL_S + 1)
        with mock.patch.object(type(self.app.saver), "active", new_callable=mock.PropertyMock, return_value=True):
            self.assertFalse(self.app._quiet_long())

    def test_the_wait_still_ends_on_a_press(self):
        self.idle_for(self.app.IDLE_STILL_S + 1)
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT)
        self.app._last_frame = time.perf_counter()
        waited = []                                                          # (rest.wait_for_event since 2026-12-10)
        with mock.patch("cartshelf.rest.wait_for_event", lambda s, poll=None: waited.append(s)), \
                mock.patch("pygame.event.get", return_value=[press]):
            self.assertEqual(self.app._wait(), [press])
        self.assertTrue(0.4 <= waited[0] <= 0.5, waited)                    # (REST_FPS 2: half a second at most)
        t0 = time.monotonic()
        with mock.patch("pygame.event.peek", return_value=True), mock.patch("pygame.event.get", return_value=[press]):
            self.assertEqual(self.app._wait(), [press])                     # a press ends it at once
        self.assertLess(time.monotonic() - t0, 0.03)

    def clip_run(self, started_ago):
        """_update_video with a fake clip of the selected game that started `started_ago` s ago (ffmpeg never runs)."""
        app = self.app
        app.video = SimpleNamespace(key=app.game.key, started=time.monotonic() - started_ago, behind=False,
                                    stop=lambda: None, wants_frames=True)
        with mock.patch.object(type(app), "video_mode", return_value="label"), \
                mock.patch("cartshelf.video.ffmpeg", return_value=None):
            app._update_video(time.monotonic())

    def wanted(self):
        with mock.patch.object(type(self.app), "video_mode", return_value="label"):
            return self.app._video_wanted(time.monotonic())

    def test_a_preview_plays_a_minute_then_the_label_until_another_game(self):
        """Owner 2026-12-08: at most CLIP_MAX_S (1 min) per selected game, then its label art; a press on the same game doesn't
        start it again; the next game gets its own minute, and so does this one when it is picked again."""
        app = self.app
        for g in app.shelf.games:
            g.video = "clip.mp4"
        first = app.game
        self.assertEqual(app.CLIP_MAX_S, 60.0)
        app._rest = (first.key, time.monotonic() - 5)
        self.assertIs(self.wanted(), first)
        self.clip_run(30)
        self.assertIsNotNone(app.video, "stopped before its minute")
        self.clip_run(61)
        self.assertIsNone(app.video, "still playing after a minute")
        self.press()                                            # a press on the same game
        app._rest = (first.key, time.monotonic() - 5)
        self.assertIsNone(self.wanted())
        app.state.positions[app.shelf.id] = app.index + 1        # another game
        app.cam = float(app.index)
        app._rest = (app.game.key, time.monotonic() - 5)
        self.assertIs(self.wanted(), app.game)
        app.state.positions[app.shelf.id] = app.index - 1        # back to the first: a new selection, a new minute
        app.cam = float(app.index)
        app._rest = (first.key, time.monotonic() - 5)
        self.assertIs(self.wanted(), first)

    def test_a_preview_keeps_playing_without_presses_within_its_minute(self):
        self.app.game.video = "clip.mp4"
        self.idle_for(self.app.IDLE_STILL_S + 10)                # (the bob rests; the clip has its full minute)
        self.app._rest = (self.app.game.key, time.monotonic() - 5)
        self.assertIs(self.wanted(), self.app.game)

    def test_no_video_snap_while_a_game_starts(self):
        app = self.app
        game = app.game
        game.video = "clip.mp4"
        with mock.patch.object(type(app), "video_mode", return_value="label"):
            app._rest = (game.key, time.monotonic() - 5)
            app.loading = {"game": game, "start": time.monotonic(), "error": None, "wait": True}
            self.assertIsNone(app._video_wanted(time.monotonic()))
            app.loading = None

    def test_the_bob_rests_after_30_s(self):
        self.assertEqual(self.app.IDLE_STILL_S, 30.0)

    def test_no_video_snap_under_the_screensaver(self):
        app = self.app
        game = app.game
        game.video = "clip.mp4"
        with mock.patch.object(type(app), "video_mode", return_value="label"),                 mock.patch.object(type(app.saver), "active", new_callable=mock.PropertyMock, return_value=True):
            app._rest = (game.key, time.monotonic() - 5)
            self.assertIsNone(app._video_wanted(time.monotonic()))
