"""Video snaps (owner, 2026-11-22): finding each game's video, and the ffmpeg pipe player
(tested with a stand-in for ffmpeg that writes plain frames)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import library, video  # noqa: E402

FAKE = ("import sys, time\n"
        "frame = bytes([200, 30, 30]) * ({w} * {h})\n"
        "while True:\n"
        "    sys.stdout.buffer.write(frame); sys.stdout.buffer.flush(); time.sleep(0.02)\n")


class FindVideoTests(unittest.TestCase):
    def test_skraper_media_gamelist_and_own_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            roms, labels = Path(tmp) / "roms", Path(tmp) / "data" / "labels"
            gba = roms / "gba"
            (gba / "videos").mkdir(parents=True)
            (gba / "media" / "videos").mkdir(parents=True)
            (gba / "clips").mkdir()
            (Path(tmp) / "data" / "videos" / "gba").mkdir(parents=True)
            for n in ("Skraper", "Media", "Listed", "Own", "None"):
                (gba / f"{n}.gba").write_bytes(b"x")
            (gba / "videos" / "Skraper-video.mp4").write_bytes(b"v")
            (gba / "media" / "videos" / "Media.MP4").write_bytes(b"v")
            (gba / "clips" / "l.mp4").write_bytes(b"v")
            (Path(tmp) / "data" / "videos" / "gba" / "Own.webm").write_bytes(b"v")
            (gba / "gamelist.xml").write_text(
                "<gameList><game><path>./Listed.gba</path><video>./clips/l.mp4</video></game></gameList>",
                encoding="utf-8")
            got = {g.title: g.video.name if g.video else None
                   for g in library.scan(roms, labels)["gba"]}
            self.assertEqual(got, {"Skraper": "Skraper-video.mp4", "Media": "Media.MP4",
                                   "Listed": "l.mp4", "Own": "Own.webm", "None": None})

    def found(self, tmp, files):
        """The clip found for Game.gba when `files` are there."""
        tmp = Path(tmp)
        (tmp / "roms" / "gba").mkdir(parents=True, exist_ok=True)
        (tmp / "roms" / "gba" / "Game.gba").write_bytes(b"x")
        for f in files:
            (tmp / f).parent.mkdir(parents=True, exist_ok=True)
            (tmp / f).write_bytes(b"v")
        return library.scan(tmp / "roms", tmp / "data" / "labels")["gba"][0].video

    def test_the_users_own_clip_wins_over_the_mp4_in_cartshelfs_folder(self):
        for ext in (".mkv", ".webm", ".avi"):
            with tempfile.TemporaryDirectory() as tmp:
                got = self.found(tmp, ["data/videos/gba/Game.mp4", "data/videos/gba/Game" + ext])
                self.assertEqual(got.name, "Game" + ext)

    def test_mp4_only_is_found_as_before(self):
        for f in ("data/videos/gba/Game.mp4", "roms/gba/videos/Game-video.mp4", "roms/gba/media/videos/Game.mp4"):
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(self.found(tmp, [f]), Path(tmp) / f)
        with tempfile.TemporaryDirectory() as tmp:          # CartShelf's folder still beats the others
            got = self.found(tmp, ["data/videos/gba/Game.mp4", "roms/gba/videos/Game-video.mkv",
                                   "roms/gba/media/videos/Game.mkv"])
            self.assertEqual(got, Path(tmp) / "data/videos/gba/Game.mp4")

    def test_mp4_still_wins_in_every_other_folder(self):
        for stem in ("roms/gba/videos/Game-video", "roms/gba/media/videos/Game"):
            with tempfile.TemporaryDirectory() as tmp:
                self.assertEqual(self.found(tmp, [stem + ".mkv", stem + ".mp4"]).suffix, ".mp4", stem)
        with tempfile.TemporaryDirectory() as tmp:
            library.EXTRA_MEDIA[:] = [Path(tmp) / "esde"]
            try:
                stem = "esde/gba/videos/Game"
                self.assertEqual(self.found(tmp, [stem + ".mkv", stem + ".mp4"]), Path(tmp) / (stem + ".mp4"))
            finally:
                library.EXTRA_MEDIA[:] = []

    def test_kept_originals_are_never_played(self):
        with tempfile.TemporaryDirectory() as tmp:
            got = self.found(tmp, ["data/videos/gba/Game.mp4", "data/videos/_originals/gba/Game.mkv"])
            self.assertEqual(got, Path(tmp) / "data/videos/gba/Game.mp4")


class PlayerTests(unittest.TestCase):
    def setUp(self):
        pygame.display.init()

    def tearDown(self):
        pygame.quit()

    def test_frames_arrive_and_stop_kills_the_process(self):
        cmd = [sys.executable, "-c", FAKE.format(w=video.W, h=video.H)]
        p = video.Player("k", "clip.mp4", time.monotonic(), cmd=cmd)
        try:
            end = time.monotonic() + 5
            while p.frame() is None and time.monotonic() < end:
                time.sleep(0.02)
            f = p.frame()
            self.assertIsNotNone(f)
            self.assertEqual(f.get_size(), (video.W, video.H))
            self.assertEqual(tuple(f.get_at((5, 5)))[:3], (200, 30, 30))
            self.assertGreater(p.alpha(time.monotonic() + 1), 250)
        finally:
            proc = p.proc
            p.stop()
        self.assertFalse(p.playing)
        end = time.monotonic() + 3                 # killed at once, reaped on a thread
        while proc.poll() is None and time.monotonic() < end:
            time.sleep(0.02)
        self.assertIsNotNone(proc.poll())          # the child is gone

    # starting ffmpeg and reaping it are slow on the RG SP: never on the thread that draws (2026-11-22). Checked by
    # WHICH thread does it and by holding it up, not by the clock (a 20 ms limit failed on a busy PC, 2026-11-23)

    def on_caller(self, work):
        """Run work() on a thread of its own; it must come back while the slow step is held up. Its thread's id."""
        got = {}

        def run():
            got["id"] = threading.get_ident()
            got["result"] = work()
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(10)                                 # only so a mistake fails instead of hanging
        self.assertFalse(t.is_alive(), "the caller waited")
        return got["id"], got["result"]

    class Proc:
        """A made-up ffmpeg: no frames; reaping it (wait) is held up until `gate` opens."""

        def __init__(self, gate):
            self.gate, self.killed, self.waits, self.stdout = gate, 0, [], mock.Mock()
            self.stdout.read.side_effect = lambda n: b""

        def kill(self):
            self.killed += 1

        def wait(self, timeout=None):
            self.waits.append(threading.get_ident())
            self.gate.wait(10)

    def until(self, what):
        end = time.monotonic() + 10
        while not what() and time.monotonic() < end:
            time.sleep(0.005)
        self.assertTrue(what())

    def test_starting_never_waits_on_the_caller_nor_does_stopping_meanwhile(self):
        gate, reap = threading.Event(), threading.Event()
        self.addCleanup(gate.set)
        self.addCleanup(reap.set)
        proc, started_on = self.Proc(reap), []

        def slow_popen(*args, **kw):
            started_on.append(threading.get_ident())
            gate.wait(10)
            return proc
        with mock.patch.object(video.subprocess, "Popen", slow_popen):
            caller, p = self.on_caller(lambda: video.Player("k", "clip.mp4", time.monotonic(), cmd=["ffmpeg"]))
            self.until(lambda: started_on)
            self.assertNotEqual(started_on, [caller])
            self.assertIsNone(p.proc)               # still starting
            stopper, _ = self.on_caller(p.stop)     # even before ffmpeg has started
            self.assertFalse(p.playing)
            self.assertEqual(proc.waits, [])
            gate.set()                              # now it started: killed and reaped at once, once, on its own thread
            self.until(lambda: proc.waits)
        reap.set()
        self.assertTrue(proc.killed)
        self.assertEqual(len(proc.waits), 1)
        self.assertNotIn(proc.waits[0], (caller, stopper))
        self.assertEqual(len(started_on), 1)

    def test_reaping_never_waits_on_the_caller(self):
        reap = threading.Event()
        self.addCleanup(reap.set)
        proc = self.Proc(reap)
        with mock.patch.object(video.subprocess, "Popen", lambda *a, **k: proc):
            p = video.Player("k", "clip.mp4", time.monotonic(), cmd=["ffmpeg"])
            self.until(lambda: p.proc is proc)
        stopper, _ = self.on_caller(p.stop)         # comes back while the reap is held up
        self.assertTrue(proc.killed)                # (the kill itself is a signal: at once)
        self.until(lambda: proc.waits)
        self.assertNotEqual(proc.waits, [stopper])
        self.assertFalse(reap.is_set())
        reap.set()
        self.until(lambda: proc.stdout.close.called)
        self.assertEqual(len(proc.waits), 1)
        self.assertFalse(p.playing)

    def test_no_ffmpeg_means_no_player(self):
        p = video.Player("k", "clip.mp4", 0.0, cmd=None) if video.ffmpeg() is None else None
        if p is not None:
            self.assertFalse(p.playing)
            self.assertIsNone(p.frame())
            p.stop()

    def test_helpers_fill_the_size(self):
        img = pygame.Surface((video.W, video.H))
        self.assertEqual(video.cover(img, 100, 30).get_size(), (100, 30))
        cmd = video.command("ffmpeg", "x.mp4", behind=True)
        vf = cmd[cmd.index("-vf") + 1]
        self.assertIn("boxblur", vf)                    # ffmpeg blurs and dims the background...
        self.assertIn("scale=720:480", vf)              # ...and sends it full size
        self.assertNotIn("boxblur", video.command("ffmpeg", "x.mp4")[-6])


class StopFreesThePicture(unittest.TestCase):
    def test_the_drawing_thread_frees_it_not_the_reading_one(self):
        """SP 4 2026-12-24: a segfault as the reading thread ended and freed the last picture while the screen was drawn."""
        import pygame
        from cartshelf import video
        p = video.Player("k", "/nowhere", 0.0, cmd=[sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(p.stop)
        p._raw, p._seq = bytes(p.size[0] * p.size[1] * 3), 1
        self.assertIsInstance(p.frame(), pygame.Surface)
        p.stop()
        self.assertIsNone(p._surf)
        self.assertIsNone(p.frame())
        self.assertEqual(p.alpha(99.0), 0)


class ShelfVideoTests(unittest.TestCase):
    """Resting 1 s on a game with a video starts it; anything else stops it; it draws on the label."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba" / "videos").mkdir(parents=True)
        for n in ("Alpha", "Bravo"):
            (roms / "gba" / f"{n}.gba").write_bytes(b"x")
        (roms / "gba" / "videos" / "Alpha-video.mp4").write_bytes(b"v")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.app.set_index(0)
        self.app.cam = 0.0
        self.started = []
        from unittest import mock
        self.patches = [mock.patch.object(video, "ffmpeg", return_value="ffmpeg"),
                        mock.patch.object(video, "Player", self.fake_player)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        pygame.quit()
        self.tmp.cleanup()

    def fake_player(self, key, path, now, behind=False):
        frame = pygame.Surface(video.size_for(behind))
        frame.fill((250, 0, 250))
        p = type("P", (), {})()
        p.key, p.path, p.stopped, p.behind, p.seq = key, path, False, behind, 1
        p.frame = lambda: frame
        p.alpha = lambda now: 255
        p.stop = lambda: setattr(p, "stopped", True)
        self.started.append(p)
        return p

    def test_starts_after_resting_and_stops_on_a_move(self):
        app = self.app
        app._update_video(100.0)
        app._update_video(100.5)
        self.assertIsNone(app.video)                    # not yet: under 1 s
        app._update_video(101.1)
        self.assertEqual(app.video.key, app.game.key)
        self.assertTrue(str(app.video.path).endswith("Alpha-video.mp4"))
        p = app.video
        app.set_index(1)                                # Bravo has no video
        app.cam = 1.0
        app._update_video(101.2)
        self.assertIsNone(app.video)
        self.assertTrue(p.stopped)

    def test_menu_and_off_setting_stop_it(self):
        app = self.app
        app._update_video(0.0)
        app._update_video(2.0)
        self.assertIsNotNone(app.video)
        app.open_menu()
        app._update_video(2.1)
        self.assertIsNone(app.video)
        app.menu = None
        app.cfg.video_snaps = "off"
        app._update_video(5.0)
        app._update_video(9.0)
        self.assertIsNone(app.video)

    def test_label_shows_the_video(self):
        app = self.app
        app._update_video(0.0)
        app._update_video(2.0)
        app.render()
        c = app.canvas
        magenta = sum(1 for x in range(0, 720, 4) for y in range(0, 400, 4)
                      if tuple(c.get_at((x, y)))[:3] == (250, 0, 250))
        self.assertGreater(magenta, 100)               # the frame is on screen
        self.assertEqual(tuple(c.get_at((20, 20)))[:3] != (250, 0, 250), True)   # not behind
        app.cfg.video_snaps = "behind"
        app._update_video(2.1)                         # the style changed: a new full-screen player
        self.assertTrue(app.video.behind)
        app.render()
        corner = tuple(app.canvas.get_at((20, 20)))[:3]
        self.assertEqual(corner, (250, 0, 250))        # the background is the video now
        label = sum(1 for x in range(260, 460, 4) for y in range(150, 260, 4)
                    if tuple(app.canvas.get_at((x, y)))[:3] == (250, 0, 250))
        self.assertLess(label, 20)                     # and the cart's label shows its art again


class WindowsDemoTests(unittest.TestCase):
    def test_ffmpeg_found_beside_the_program_or_by_env(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "ffmpeg.exe"
            exe.write_bytes(b"")
            with mock.patch("shutil.which", return_value=None),                     mock.patch.dict(os.environ, {"CARTSHELF_FFMPEG": str(exe)}):
                self.assertEqual(video.ffmpeg(), str(exe))
            with mock.patch("shutil.which", return_value=None),                     mock.patch.dict(os.environ, {}, clear=False),                     mock.patch.object(video.sys, "argv", [str(Path(tmp) / "RetroShelf.exe")]):  # RENAME-STEP2
                os.environ.pop("CARTSHELF_FFMPEG", None)
                self.assertEqual(video.ffmpeg(), str(exe))


class OwnFfmpegTests(unittest.TestCase):
    """The built PC program uses the ffmpeg it came with, whatever the PATH has (2026-11-24)."""

    def which_one(self, frozen, env=True, there=True):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(tmp) / "ffmpeg" / "ffmpeg.exe"
            own.parent.mkdir()
            if there:
                own.write_bytes(b"")
            with mock.patch("shutil.which", return_value="path's"), mock.patch.dict(os.environ, {"CARTSHELF_FFMPEG": str(own)}), \
                    mock.patch.object(video.sys, "frozen", frozen, create=True):
                if not env:
                    del os.environ["CARTSHELF_FFMPEG"]
                return "own" if video.ffmpeg() == str(own) else video.ffmpeg()

    def test_built(self):
        self.assertEqual(self.which_one(True), "own")

    def test_built_without_it(self):
        self.assertEqual(self.which_one(True, there=False), "path's")
        self.assertEqual(self.which_one(True, env=False), "path's")          # the demo, Scrape Helper

    def test_from_source_and_on_the_handheld_as_before(self):
        self.assertEqual(self.which_one(False), "path's")

    def test_the_built_program_names_it(self):
        text = (Path(__file__).resolve().parent.parent / "tools" / "pc_main.py").read_text(encoding="utf-8")
        self.assertIn('if getattr(sys, "frozen", False) and _FF.is_file():\n    os.environ.setdefault("CARTSHELF_FFMPEG", str(_FF))', text)


class DemoLaunchTests(unittest.TestCase):
    def test_demo_plays_insert_then_eject_and_says_nothing(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            roms = Path(tmp.name) / "roms"
            (roms / "gb").mkdir(parents=True)
            (roms / "gb" / "A.gb").write_bytes(b"x")
            from cartshelf.app import App
            from cartshelf.config import load_config
            cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True)
            cfg.demo = True
            app = App(cfg, headless=True)
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index("gb"))
            t = 0.0
            while app.fx.active(app.t) and t < 5:
                app.update(1 / 30, t); t += 1 / 30
            app.toast = None
            app.on_action("a")                          # start the game
            kinds = set()
            for _ in range(240):
                app.update(1 / 30, 0)
                kinds |= {e.kind for e in app.fx.items}
            self.assertIn("insert", kinds)
            self.assertIn("eject", kinds)               # straight back out, as if the game closed
            self.assertIsNone(app.toast)                # no "Dry run: emulatorlauncher ..." message
        finally:
            pygame.quit()
            tmp.cleanup()


class CacheWriteTests(unittest.TestCase):
    """The .exe demo on Windows: two loader threads writing the same label cache file."""

    def test_a_refused_replace_of_an_existing_file_is_quiet_and_leaves_no_part_file(self):
        from unittest import mock
        from cartshelf import art
        pygame.display.init()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "label.rsc"
                dest.write_bytes(b"already there")
                surf = pygame.Surface((4, 4), pygame.SRCALPHA)
                with mock.patch("os.replace", side_effect=PermissionError(13, "Access is denied")),                         mock.patch("time.sleep"):   # safe_fs.replace retries first (2026-11-22)
                    art.ArtCache._write_raw(surf, dest)          # no error: the file is there
                self.assertEqual([p.name for p in Path(tmp).iterdir()], ["label.rsc"])
                dest.unlink()
                with mock.patch("os.replace", side_effect=PermissionError(13, "Access is denied")),                         mock.patch("time.sleep"):   # safe_fs.replace retries first (2026-11-22)
                    with self.assertRaises(PermissionError):    # nothing there: a real failure
                        art.ArtCache._write_raw(surf, dest)
                self.assertEqual(list(Path(tmp).iterdir()), [])  # and still no .part left
        finally:
            pygame.quit()


if __name__ == "__main__":
    unittest.main()


class PortAndDiscVideoTests(unittest.TestCase):
    """Label mode also plays on Ports cartridges (in the cover window) and on discs (round face,
    hub left showing) (owner, 2026-11-22: "I also want previews on discs if possible")."""

    def _app(self, sid, name, ext):
        self.tmp = tempfile.TemporaryDirectory()
        roms, data = Path(self.tmp.name) / "roms", Path(self.tmp.name) / "data"
        (roms / sid / "videos").mkdir(parents=True)
        (roms / sid / f"{name}{ext}").write_bytes(b"x")
        (roms / sid / "videos" / f"{name}-video.mp4").write_bytes(b"v")
        if sid == "ports":   # a portrait cart picture like make_carts.py's (see-through corners)
            pygame.init()
            pic = pygame.Surface((600, 900), pygame.SRCALPHA)
            pygame.draw.rect(pic, (30, 30, 33, 255), (4, 4, 592, 892), border_radius=40)
            (data / "cartphotos" / "ports").mkdir(parents=True)
            pygame.image.save(pic, str(data / "cartphotos" / "ports" / f"{name}.png"))
        from unittest import mock
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(data), dry_run=True, windowed=True)
        cfg.animations = False
        frame = pygame.Surface(video.size_for(False)); frame.fill((250, 0, 250))

        def player(key, path, now, behind=False):
            p = type("P", (), {})()
            p.key, p.behind, p.seq = key, behind, 1
            p.frame, p.alpha, p.stop = (lambda: frame), (lambda now: 255), (lambda: None)
            return p
        self.patches = [mock.patch.object(video, "ffmpeg", return_value="ffmpeg"),
                        mock.patch.object(video, "Player", player)]
        for p in self.patches:
            p.start()
        app = App(cfg, headless=True)
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.set_index(0)
        app.cam = 0.0
        for _ in range(80):                 # let the pictures load, then rest 1 s
            app.update(0.016, time.monotonic())
            app.render()
            time.sleep(0.02)
        app._update_video(time.monotonic()); app._update_video(time.monotonic() + 2)
        app.render()
        return app

    def tearDown(self):
        for p in self.patches:
            p.stop()
        pygame.quit()
        self.tmp.cleanup()

    def magenta(self, c, xs, ys):
        return [(x, y) for x in xs for y in ys if tuple(c.get_at((x, y)))[:3] == (250, 0, 250)]

    def test_ports_cart_plays_in_its_cover_window(self):
        app = self._app("ports", "Some Port", ".sh")
        hits = self.magenta(app.canvas, range(0, 720, 4), range(0, 400, 4))
        self.assertGreater(len(hits), 50)
        xs = [x for x, _ in hits]
        self.assertLess(max(xs) - min(xs), 200)        # inside the narrow portrait cart, not wider

    def test_disc_plays_round_with_the_hub_showing(self):
        app = self._app("psx", "Some Disc", ".cue")
        hits = self.magenta(app.canvas, range(0, 720, 2), range(0, 400, 2))
        self.assertGreater(len(hits), 200)
        cx = (min(x for x, _ in hits) + max(x for x, _ in hits)) // 2
        cy = (min(y for _, y in hits) + max(y for _, y in hits)) // 2
        self.assertNotEqual(tuple(app.canvas.get_at((cx, cy)))[:3], (250, 0, 250))   # hub
