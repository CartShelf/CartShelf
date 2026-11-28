"""Sharper clips on the PC (pc/clips.py, owner 2026-11-23); made-up players, no ffmpeg."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import shelf_fx, video  # noqa: E402
from cartshelf.pc import clips, steam_trailers as st  # noqa: E402


class Inner:
    made = []

    def __init__(self, key, path, started, behind=False, want=None):
        self.key, self.path, self.want, self.size = key, path, want, tuple(want[:2])
        self.pic, self.playing, self.seq = None, True, 0
        Inner.made.append(self)

    def frame(self):
        return self.pic

    def alpha(self, now):
        return 0 if self.pic is None else 255

    def stop(self):
        self.playing = False


class Sizes(unittest.TestCase):
    def setUp(self):
        Inner.made, self.t = [], 100.0
        self.p = clips.Player("k", "c.mp4", 1.0, cls=Inner, clock=lambda: self.t)

    def test_nothing_starts_before_the_label_is_known(self):
        self.assertEqual(Inner.made, [])
        self.assertTrue(self.p.playing)
        self.assertEqual((self.p.frame(), self.p.seq, self.p.alpha(5.0)), (None, 0, 0))

    def test_the_labels_own_size_and_rate(self):
        self.p.fit(433, 291)
        self.p.fit(434, 291)                                        # a pixel of rounding is no other size
        self.assertEqual([x.want for x in Inner.made], [(433, 291, 30)])

    def test_the_cap_keeps_the_shape(self):
        self.assertEqual(clips.size(1920, 1080), (960, 540))
        self.assertEqual(clips.size(1000, 1500), (480, 720))
        self.assertEqual(clips.size(300, 200), (300, 200))

    def test_another_size_once_it_holds_and_the_old_picture_meanwhile(self):
        self.p.fit(300, 200)
        a = Inner.made[0]
        a.pic = "old"
        for w in (310, 330, 350):                                   # growing: no ffmpeg for each step
            self.p.fit(w, 200)
            self.t += 0.1
        self.assertEqual(len(Inner.made), 1)
        self.t += 0.3
        self.p.fit(350, 200)
        b = Inner.made[1]
        self.assertEqual((b.want, self.p.frame(), a.playing), ((350, 200, 30), "old", True))
        b.pic = "new"
        self.assertEqual((self.p.frame(), a.playing), ("new", False))
        self.p.stop()
        self.assertFalse(b.playing or self.p.playing)

    def test_back_to_the_old_size_in_time_changes_nothing(self):
        self.p.fit(300, 200)
        self.p.fit(400, 200)
        self.t += 0.1
        self.p.fit(300, 200)
        self.t += 5
        self.p.fit(400, 200)
        self.assertEqual(len(Inner.made), 1)

    def test_two_changes_before_a_frame(self):
        self.p.fit(300, 200)
        Inner.made[0].pic = "old"
        for w in (400, 500):
            self.p.fit(w, 200)
            self.t += 0.3
            self.p.fit(w, 200)
        self.assertEqual([x.playing for x in Inner.made], [True, False, True])
        self.assertEqual(self.p.frame(), "old")
        self.p.stop()
        self.assertFalse(any(x.playing for x in Inner.made))

    def test_battery_is_as_before(self):
        for battery, want in ((True, video.Player), (False, clips.Player)):
            with mock.patch.object(st, "on_battery", return_value=battery):
                self.assertIs(clips.maker(), want)


class Decoding(unittest.TestCase):
    def test_the_command(self):
        cmd = video.command("ffmpeg", "c.mp4", False, (433, 291, 30))
        vf = cmd[cmd.index("-vf") + 1]
        self.assertEqual(vf, "fps=30,scale=433:291:force_original_aspect_ratio=increase:flags=lanczos,crop=433:291")

    def test_without_a_size_of_its_own_word_for_word_as_before(self):
        for behind in (False, True):
            self.assertEqual(video.command("ffmpeg", "c.mp4", behind), video.command("ffmpeg", "c.mp4", behind, None))
        cmd = video.command("ffmpeg", "c.mp4")
        self.assertEqual(cmd[cmd.index("-vf") + 1], "fps=12,scale=240:160:force_original_aspect_ratio=increase,crop=240:160")

    def test_frames_of_that_size_and_repeats_are_not_news(self):
        pygame.display.init()
        self.addCleanup(pygame.quit)
        code = ("import sys, time\n"
                "for n in (10, 10, 10, 99):\n    sys.stdout.buffer.write(bytes([n]) * (6 * 4 * 3)); sys.stdout.buffer.flush(); time.sleep(0.05)\n"
                "time.sleep(5)\n")
        p = video.Player("k", "c.mp4", 0.0, cmd=[sys.executable, "-c", code], want=(6, 4, 30))
        self.addCleanup(p.stop)
        end = time.monotonic() + 8
        while time.monotonic() < end and (p.frame() is None or p.frame().get_at((0, 0))[0] != 99):
            time.sleep(0.02)
        self.assertEqual((p.frame().get_size(), p.seq), ((6, 4), 2))

    def test_a_picture_of_the_right_size_is_not_scaled(self):
        s = pygame.Surface((30, 20))
        self.assertIs(video.cover(s, 30, 20), s)
        self.assertEqual(video.cover(s, 31, 20).get_size(), (31, 20))


class OnTheLabel(unittest.TestCase):
    def test_the_drawing_says_the_size_and_waits_for_the_frame(self):
        from cartshelf import anim, art
        from cartshelf.app import App
        from cartshelf.config import load_config
        # at rest, as a clip plays (Renderer.draw says so every frame): another test's last frame may have left "moving" behind
        for name, value in (("DRAFT", [False]), ("EXACT_LEFT", [2]), ("MOVING_SMOOTH", [1])):
            p = mock.patch.object(art, name, value)
            p.start()
            self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        roms = Path(tmp.name, "roms")
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "A.gba").write_bytes(b"x")
        app = App(load_config(str(roms), str(Path(tmp.name, "data")), dry_run=True, windowed=True, profile="desktop-dev"), headless=True)
        g = app.library["gba"][0]
        c = pygame.Surface((720, 480))
        place = {"x": 360.0, "h": 220.0, "zoom": 1.0, "lift": 0.0, "dim": False, "angle": 0.0, "squash": 1.0}
        Inner.made = []
        p = clips.Player(g.key, "c.mp4", 0.0, cls=Inner)
        shelf_fx._label_video(app.renderer, c, g, place, 400, p, anim.kind_of(g.system.media))
        self.assertEqual(len(Inner.made), 1)
        w, h = Inner.made[0].size
        Inner.made[0].pic = pygame.Surface((w, h))
        Inner.made[0].pic.fill((255, 0, 255))
        with mock.patch.object(pygame.transform, "scale", side_effect=AssertionError("stretched")):
            shelf_fx._label_video(app.renderer, c, g, place, 400, p, anim.kind_of(g.system.media))
        self.assertEqual(len(Inner.made), 1)
        self.assertTrue(any(c.get_at((x, 290))[:3] == (255, 0, 255) for x in range(720)))

    def test_a_player_without_fit_is_drawn_as_before(self):
        p = mock.Mock(spec=["frame", "alpha", "key"])
        p.frame.return_value = None
        r = mock.Mock()
        with mock.patch("cartshelf.art.template", return_value=mock.Mock()):
            shelf_fx._label_video(r, None, mock.Mock(), {}, 400, p)
        r.art.get.assert_not_called()


class Trailers(unittest.TestCase):
    MASTER = "https://v.steamstatic.com/a/master.m3u8"

    def get(self, *rows):
        text = "#EXTM3U\n" + "".join(f"#EXT-X-STREAM-INF:BANDWIDTH={bw},RESOLUTION={w}x{h}\n{name}\n" for bw, w, h, name in rows)
        return lambda url: text.encode()

    def test_the_smallest_that_is_big_enough(self):
        rows = ((2500000, 1280, 720, "c"), (1000000, 640, 360, "a"), (1400000, 854, 480, "b"), (5000000, 1920, 1080, "d"))
        self.assertEqual(st.variant(self.MASTER, self.get(*rows)), "https://v.steamstatic.com/a/b")
        self.assertEqual(st.variant(self.MASTER, self.get(*rows), 500), "https://v.steamstatic.com/a/c")

    def test_none_big_enough_is_the_best_below_and_never_above_the_cap(self):
        self.assertEqual(st.variant(self.MASTER, self.get((1, 426, 240, "x"), (9, 640, 360, "y"), (8, 640, 360, "z"))), "https://v.steamstatic.com/a/z")
        self.assertEqual(st.variant(self.MASTER, self.get((1, 426, 240, "x"), (9, 1920, 1080, "y"))), "https://v.steamstatic.com/a/x")

    def test_sizes_not_told_is_the_lowest(self):
        text = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=9\nhigh\n#EXT-X-STREAM-INF:BANDWIDTH=2\nlow\n"
        self.assertEqual(st.variant(self.MASTER, lambda u: text), "https://v.steamstatic.com/a/low")

    def test_the_stream_says_its_size_on(self):
        s = st.StreamPlayer.__new__(st.StreamPlayer)
        s._inner, s._over = None, False
        s.fit(10, 10)                                                # not found yet
        s._inner = mock.Mock()
        s.fit(30, 20)
        s._inner.fit.assert_called_once_with(30, 20)

    def test_on_battery_the_lowest_stream_as_before(self):
        for battery, height in ((True, 0), (False, st.HEIGHT)):
            with mock.patch.object(st, "on_battery", return_value=battery), mock.patch.object(st, "REST", 0),                     mock.patch.object(st, "is_metered", return_value=False), mock.patch.object(video, "ffmpeg", return_value="ffmpeg"),                     mock.patch.object(st, "link_for", return_value=None) as link:
                s = st.StreamPlayer("k", st.TrailerSource("7"), 0.0)
                s.thread.join(5)
            self.assertEqual(link.call_args.args[2], height)

    def test_both_heights_are_remembered_apart(self):
        self.addCleanup(st._LINKS.clear)
        st._LINKS.clear()
        with mock.patch.object(st, "trailer_masters", return_value=[self.MASTER]):
            get = self.get((1, 640, 360, "a"), (2, 854, 480, "b"))
            self.assertEqual((st.link_for("7", get), st.link_for("7", get, 480)), ("https://v.steamstatic.com/a/a", "https://v.steamstatic.com/a/b"))


if __name__ == "__main__":
    unittest.main()
