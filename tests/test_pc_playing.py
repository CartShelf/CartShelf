"""PC: an emulator game isn't waited for (owner, 2026-11-23; pc/playing.py, slot_show.py). Fake emulators (python -c ...), a fake window; no real game,
no real window, nothing is ever closed."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import config, launcher, romdelete, slot_show  # noqa: E402
from cartshelf.pc import pause, playing  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

ROOT = Path(__file__).resolve().parent.parent
WAITS = "import sys; sys.stdin.readline()"


class Api:
    """Windows, as pause.Watch asks."""
    front = True

    def foreground(self): return 1 if self.front else 2
    def minimised(self, h): return False
    def cloaked(self, h): return False
    def rect(self, h): return (0, 0, 10, 10)
    def above(self, h): return []
    def visible(self, h): return True
    def solid(self, h): return True


class PlayingTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import pointer, scale
        from cartshelf.app import App
        self.addCleanup(scale.set_scale, scale.S)
        self.addCleanup(pointer.enable, False)
        self.addCleanup(pygame.quit)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        from cartshelf.pc import report_zip
        self.addCleanup(lambda: self.assertTrue(report_zip.wait(10.0)))   # (before the folder goes: a scan's report zip may still be being written)
        roms = Path(tmp.name, "roms")
        for sid, ext in (("gba", "gba"), ("psx", "cue")):
            (roms / sid).mkdir(parents=True)
            for n in "ABC":
                (roms / sid / f"{n}.{ext}").write_bytes(b"x")
        with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch("cartshelf.pc.esde_install", return_value=None), \
                mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            self.app = App(config.load_config(str(roms), str(Path(tmp.name, "data")), False, True, 1, False), headless=True)
        self.assertEqual(self.app.build, "pc")
        self.api = Api()
        self.app.nap = pause.Nap(self.app, pause.Watch(self.app.cfg, 1, self.api))
        for p in (mock.patch.object(pause, "WAKE", 0.02), mock.patch.object(pause, "CHECK", 0.0),
                  mock.patch.object(launcher, "plan", lambda cfg, game, pads=None: self.cmd),
                  mock.patch.object(launcher, "run", side_effect=AssertionError("waited for"))):
            p.start()
            self.addCleanup(p.stop)
        self.procs = []
        real = subprocess.Popen

        def popen(cmd, **kw):
            p = real(cmd, stdin=subprocess.PIPE, **kw)
            self.procs.append(p)
            return p
        p = mock.patch.object(playing.subprocess, "Popen", side_effect=popen)
        self.popen = p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.finish)
        self.shelf("gba")
        self.cmd = launcher.Command([sys.executable, "-c", WAITS])

    def finish(self):
        for p in self.procs:
            try:
                p.stdin.close()
            except OSError:
                pass
            p.wait(10)

    def shelf(self, sid):
        a = self.app
        a.enter_shelf(next(i for i, s in enumerate(a.shelves) if s.id == sid))
        a.fx.items.clear()
        a.set_index(0)
        a.cam = 0.0

    def steps(self, secs):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            self.app.step()

    def start(self, loading=False):
        g = self.app.game
        self.app.launch(g)
        self.app.fx.items.clear()
        if not loading:
            self.app.loading = None
        return g

    def end(self):
        self.procs[-1].stdin.close()
        t = time.monotonic()
        while self.app.playing.ended is None and time.monotonic() - t < 10:
            time.sleep(0.01)

    # -- launching ----------------------------------------------------------------------------------------------------------
    def test_not_waited_for_and_nothing_is_drawn_behind_it(self):
        t = time.monotonic()
        g = self.start(loading=True)
        self.assertLess(time.monotonic() - t, 2)
        self.assertIs(self.app.playing.game, g)
        self.assertTrue(self.app.loading["wait"])                        # Loading until the game takes the screen
        self.app.loading = None
        for mode in ("hidden", "unfocused", "never"):
            self.app.cfg.pause_when = mode
            self.api.front = False
            with mock.patch.object(self.app, "present") as shown, mock.patch.object(self.app, "update") as up:
                self.steps(0.2)
                self.assertFalse(shown.called or up.called, mode)
            self.api.front = True
            with mock.patch.object(self.app, "present") as shown:
                self.steps(0.2)
                self.assertTrue(shown.called, mode)                      # brought back: usable, the game runs on
        self.assertIsNone(self.procs[-1].poll())

    def test_a_pad_press_meant_for_the_game_does_nothing_here(self):
        self.start()
        self.api.front = False
        self.steps(0.1)
        with mock.patch.object(self.app, "on_action") as act:
            pygame.event.post(pygame.event.Event(pygame.JOYBUTTONDOWN, instance_id=0, joy=0, button=0))
            self.steps(0.15)
            self.assertFalse(act.called)

    def test_the_press_that_left_the_game_is_not_for_us(self):
        """Found by the owner's pad check: A on the emulator's own "Quit" arrived here 0.1 s after CartShelf came back."""
        def a():
            pygame.event.post(pygame.event.Event(pygame.JOYBUTTONDOWN, instance_id=0, joy=0, button=0))
        self.app.input.joy_map = {"b0": "a"}
        self.start()
        self.api.front = False
        self.steps(0.1)
        for ended in (False, True):
            with mock.patch.object(self.app, "on_action") as act, mock.patch.object(launcher, "plan", side_effect=AssertionError("started again")):
                if ended:
                    self.end()
                self.api.front = True
                self.steps(0.1)
                a()
                self.steps(0.1)
                self.assertFalse(act.called)
                self.steps(0.5)
                a()                                                      # half a second later it counts
                self.steps(0.1)
                self.assertEqual(act.call_args[0], ("a",))
            self.app.fx.items.clear()
            if not ended:
                self.api.front = False
                self.steps(0.1)

    def test_sleep_is_not_play_time(self):
        clock = [5000.0]
        with mock.patch.object(playing.awake, "now", lambda: clock[0]):
            self.start()
            p = self.app.playing
            p.started -= 9 * 3600                                        # nine hours by the wall clock
            clock[0] += 3600                                             # one of them awake
            self.end()
            self.assertEqual(p.secs, 3600)
            with mock.patch.object(self.app.state, "played") as played:
                self.app._playing_tick()
        played.assert_called_once_with(p.game.key, 3600)
        self.assertGreater(self.app.last_game[1] - self.app.last_game[0], 8 * 3600)      # the wall clock stays for the rest

    def test_the_awake_clock_runs(self):
        a = playing.awake.now()
        time.sleep(0.05)
        self.assertTrue(0.02 < playing.awake.since(a) < 5)

    def test_one_at_a_time_and_back(self):
        g = self.start()
        n = len(self.procs)
        self.app.set_index(1)
        self.app.launch(self.app.game)
        self.assertEqual(len(self.procs), n)
        self.assertIn("still running", self.app.toast[0])
        self.app.set_index(0)
        with mock.patch.object(playing, "back", return_value=True) as back:
            self.app.launch(g)
            self.assertTrue(back.called)
        self.app.toast = None
        with mock.patch.object(playing, "back", return_value=None):      # just closing: nothing to say
            self.app.launch(g)
        self.assertIsNone(self.app.toast)
        with mock.patch.object(playing, "back", return_value=False):     # Windows says no
            self.app.launch(g)
        self.assertIn("Alt+Tab", self.app.toast[0])
        self.assertEqual(len(self.procs), n)
        with mock.patch.object(launcher, "open_uri", side_effect=AssertionError("opened")):      # a store game neither
            self.cmd = [launcher.OPEN_URI, "steam://rungameid/1"]
            self.app.set_index(2)
            self.app.launch(self.app.game)

    def test_pressing_it_plays_no_animation(self):
        g = self.start()
        self.app.cfg.animations = True
        with mock.patch.object(playing, "back", return_value=True) as back:
            self.app.on_action("a")
        self.assertTrue(back.called)
        self.assertIsNone(self.app.pending)
        self.assertFalse(self.app.fx.get("insert", self.app.t, g.key))

    # -- the end ------------------------------------------------------------------------------------------------------------
    def test_the_end_as_after_a_launch_that_was_waited_for(self):
        g = self.start()
        self.api.front = False
        with mock.patch.object(self.app.state, "played") as played, mock.patch.object(self.app, "_fetch_awards") as awards:
            self.end()
            took, secs = self.app.playing.ended - self.app.playing.started, self.app.playing.secs
            time.sleep(0.6)                                              # nobody looks for a while
            self.assertFalse(played.called)
            self.api.front = True
            self.steps(0.2)
            self.assertEqual(played.call_count, 1)
            self.assertEqual(played.call_args[0][0], g.key)
            self.assertEqual(played.call_args[0][1], secs)                      # the game's own time, not the 0.6 s
            self.assertAlmostEqual(secs, took, delta=0.1)                       # (two clocks, each a millisecond or more coarse)
            self.assertEqual(awards.call_count, 1)
        self.assertIsNone(self.app.playing)
        fx = self.app.fx.get("eject", self.app.t, g.key)
        self.assertTrue(fx)
        self.assertGreaterEqual(fx.progress(self.app.t), 0.2)
        self.assertIsNone(self.app.loading)

    def test_a_press_before_the_end_was_noticed_loses_nothing(self):
        g = self.start()
        self.end()
        with mock.patch.object(self.app.state, "played") as played:
            self.app.set_index(1)
            self.app.launch(self.app.game)                               # at once: no frame in between
            self.assertEqual(played.call_args[0][0], g.key)
        self.assertEqual(len(self.procs), 2)
        self.assertIsNot(self.app.playing.game, g)
        self.assertFalse(self.app.fx.get("eject", self.app.t, g.key))

    def test_no_eject_into_another_launch(self):
        g = self.start()
        self.end()
        self.app.pending = (self.app.game, self.app.t + 5)
        self.app._playing_tick()
        self.assertFalse(self.app.fx.get("eject", self.app.t, g.key))
        self.app.pending = None

    def test_no_screensaver_beside_it(self):
        with mock.patch.object(self.app.saver, "update") as saver:
            self.app.update(1 / 30, time.monotonic())
            self.assertFalse(saver.call_args[1]["busy"])
            self.start()
            self.app.update(1 / 30, time.monotonic())
            self.assertTrue(saver.call_args[1]["busy"])

    def test_the_eject_starts_where_it_sat(self):
        from cartshelf import motion, shelf_fx
        a = self.app
        a.theme.bar_style = "system"
        a.renderer.reset_theme()
        for doors in ((), ("door",)):
            with mock.patch.dict(motion.MOVES, pc=tuple(m for m in motion.MOVES["pc"] if m != "door") + doors):
                for sid in ("gba", "psx"):
                    with self.subTest(sid=sid, doors=doors):
                        self.shelf(sid)
                        a.cfg.motion = "calm"                            # (no turning: only places)
                        self.start()
                        seen = []

                        class Canvas:
                            def blit(s, pic, rect): seen.append(rect.centery - pic.get_height() / 2)
                            def get_height(s): return a.canvas.get_height()
                            def get_width(s): return a.canvas.get_width()
                            def get_clip(s): return a.canvas.get_rect()
                            def set_clip(s, r): pass
                        st = {"x": 0, "h": 300, "lift": 0, "dim": False, "i": 0, "real": False}
                        slot_show._in_slot(a.renderer, Canvas(), a, a.game, "cart" if sid == "gba" else "disc", st)
                        self.end()
                        a._playing_tick()
                        fx = a.fx.get("eject", a.t, a.game.key)
                        a.cfg.motion = "full"
                        for p in (slot_show.SEATED, 0.215):
                            e = {"h": 300, "w": 300, "x": 0, "rest_cy": 100, "cy": 100, "lift": 0, "angle": 0.0}
                            bar_h = a.canvas.get_height() - (seen[0] - slot_show.depth())
                            out = shelf_fx._slot_focus(e, fx, p, "cart" if sid == "gba" else "disc", 1280, a.canvas.get_height(), bar_h, 400, 14,
                                                       sid=sid, top=lambda tall: 0.5)
                            self.assertLess(abs(e["cy"] - e["h"] * e["zoom"] / 2 - seen[0]), 2)
                            self.assertLess(out["fade"], 0.05)           # no black
                        a.fx.items.clear()

    def test_no_eject_on_another_game_or_page(self):
        g = self.start()
        self.app.set_index(1)
        self.end()
        self.steps(0.1)
        self.assertFalse(self.app.fx.get("eject", self.app.t, g.key))

    def test_errors(self):
        self.cmd = launcher.Command([sys.executable, "-c", "raise SystemExit(3)"])
        self.start()
        self.end()
        with mock.patch.object(self.app.state, "played") as played:
            self.steps(0.2)
            self.assertFalse(played.called)
        self.assertIn("code 3", self.app.loading["error"])
        self.app.loading = None
        self.cmd = launcher.Command(["no-such-emulator-here.exe"])
        self.app.launch(self.app.game)
        self.assertIsNone(self.app.playing)
        self.assertIn("not found", self.app.loading["error"])

    def test_the_folder_and_environment_it_starts_in(self):
        self.cmd.cwd = tempfile.gettempdir()
        self.start()
        kw = self.popen.call_args[1]
        self.assertEqual(kw["cwd"], tempfile.gettempdir())
        self.assertIsInstance(self.popen.call_args[0][0], list)          # an argument list, no shell
        self.assertNotIn("shell", kw)

    def test_closing_cartshelf_leaves_the_game_and_keeps_its_time(self):
        self.start()
        self.app.running = False
        self.app.run()
        self.assertIsNone(self.procs[-1].poll())                         # still runs
        self.end()
        with mock.patch.object(self.app.state, "played") as played:
            self.app.run()
            self.assertEqual(played.call_count, 1)                       # it ended while CartShelf rested

    def test_never_closes_anything(self):
        text = (ROOT / "cartshelf/pc/playing.py").read_text(encoding="utf-8") + (ROOT / "cartshelf/slot_show.py").read_text(encoding="utf-8")
        for word in (".kill(", ".terminate(", "TerminateProcess", "PostMessage", "SendMessage", "taskkill", "0x10,"):
            self.assertNotIn(word, text)

    # -- what must wait -----------------------------------------------------------------------------------------------------
    def test_no_trash_and_no_clips_meanwhile(self):
        self.assertEqual(romdelete.busy(self.app), "")
        self.start()
        self.assertIn("running", romdelete.busy(self.app))
        with mock.patch.object(self.app, "_video_wanted", side_effect=AssertionError("looked for")):
            self.app._update_video(1.0)

    # -- the look -----------------------------------------------------------------------------------------------------------
    def draw(self):
        for _ in range(3):
            self.app.update(1 / 30, time.monotonic())
        self.app.render()
        return pygame.image.tobytes(self.app.canvas, "RGB")

    def test_the_slot(self):
        a = self.app
        a.theme.bar_style = "system"
        a.renderer.reset_theme()
        for sid in ("gba", "psx"):
            with self.subTest(sid):
                self.shelf(sid)
                for mode in ("off", "carts", "all"):
                    a.theme.bar_mode = mode
                    self.start()
                    self.assertTrue(slot_show.chosen(a))
                    self.assertTrue(a.renderer.bar_visible(a), mode)     # the bar comes up for it
                    with mock.patch("cartshelf.shelf_fx._draw_item") as item:
                        self.draw()
                        self.assertNotIn(a.game.key, [x[0][2].key for x in item.call_args_list])     # an outline in its place
                    a.set_index(1)
                    a.cam = 1.0
                    self.assertFalse(slot_show.chosen(a))
                    with mock.patch.object(slot_show, "_in_slot", side_effect=AssertionError("drawn")):
                        self.draw()
                    a.mode = "home"
                    self.assertFalse(slot_show.chosen(a) or a.renderer.bar_visible(a))     # never on the Systems page
                    a.mode = "shelf"
                    a.set_index(0)
                    a.cam = 0.0
                    self.end()
                    a._playing_tick()
                    a.fx.items.clear()

    def test_it_ends_exactly_as_it_was(self):
        a = self.app
        a.cfg.animations = False
        a.theme.bar_style, a.theme.bar_mode = "system", "carts"
        a.renderer.reset_theme()
        self.draw()
        a.state.played = lambda *x: None                                  # (the time played would be in the title line)
        before = self.draw()
        self.start()
        self.assertNotEqual(self.draw(), before)
        self.end()
        a._playing_tick()
        a.time_chip = a.toast = None
        self.assertEqual(self.draw(), before)

    def test_not_in_a_narrow_window(self):
        self.start()
        self.assertTrue(slot_show.chosen(self.app))
        wide, self.app.canvas = self.app.canvas, pygame.Surface((700, 720))
        self.assertFalse(slot_show.chosen(self.app))
        self.app.canvas = wide

    def test_the_hint(self):
        self.assertEqual(slot_show.hints((("A", "Play"), ("B", "Back"))), (("A", "Back to game"), ("B", "Back")))

    def test_the_disc_turns_a_little_then_stops(self):
        self.shelf("psx")
        self.start()
        now = [100.0]
        with mock.patch("cartshelf.motion.now", lambda: now[0]):
            self.app.cfg.motion = "full"
            seen = []
            for _ in range(int(80 / 0.5)):
                seen.append(slot_show.angle(self.app))
                now[0] += 0.5
            self.assertGreater(len(set(seen)), 50)
            self.assertEqual(len(set(seen[-20:])), 1)                     # still
            now[0] += 10                                                  # away and back
            self.assertEqual(slot_show.angle(self.app), 0)
            self.app.cfg.motion = "calm"
            self.assertEqual(slot_show.angle(self.app), 0)

    def test_a_click_on_the_slot_is_that_game(self):
        from cartshelf import pointer
        a = self.app
        a.theme.bar_style = "system"
        a.renderer.reset_theme()
        self.start()
        self.draw()
        w, h = a.canvas.get_size()
        a.render()
        hit = pointer.at((w // 2, h - 20))
        self.assertEqual(hit[1:], ("item", 0))


class BackTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_only_its_own_process(self):
        self.assertEqual(playing.windows_of(2 ** 31 - 5), [])
        p = mock.Mock(ended=None)
        p.proc.pid = 2 ** 31 - 5
        self.assertIsNone(playing.back(p))
        p.ended = 1.0
        with mock.patch.object(playing, "windows_of", side_effect=AssertionError("looked")):
            self.assertIsNone(playing.back(p))

    def test_other_builds_never_load_it(self):
        code = ("import os,sys,tempfile;os.environ.update(SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy');sys.path.insert(0,%r);"
                "from cartshelf import config;from cartshelf.app import App;d=tempfile.mkdtemp();"
                "a=App(config.load_config(d,d,True,True,1,False,profile='rg34xx-sp'),headless=True);a.render();"
                "print(a.playing,[m for m in sys.modules if m.endswith(('slot_show','pc.playing'))])" % str(ROOT))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "None []", out.stderr[-600:])


if __name__ == "__main__":
    unittest.main()
