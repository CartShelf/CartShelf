"""The sound system looked at before CartShelf opens the device (sound_guard.py; SP 4 2026-12-29: it hung there for good)."""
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

from cartshelf import sound_guard as guard  # noqa: E402
from cartshelf import sounds  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.proc = Path(d.name) / "proc"
        self.manager = Path(d.name) / "wireplumber"
        self.manager.write_text("")
        self.process(10, "pipewire", b"XDG_RUNTIME_DIR=/var/run\0HOME=/there\0")
        self.process(11, "wireplumber")
        self.started, self.asked = [], []
        self.loud = "80"
        for p in (mock.patch.object(guard, "PROC", self.proc), mock.patch.object(guard, "MANAGER", str(self.manager)),
                  mock.patch.object(guard, "NOTE", Path(d.name) / "volume"), mock.patch.object(guard, "NOTE_AFTER", 600.0),
                  mock.patch.object(guard, "ON", [False]), mock.patch.object(guard, "_now", [None]), mock.patch.object(guard, "_stuck", [0]),
                  mock.patch.object(guard.subprocess, "Popen", self.popen), mock.patch.object(guard, "_ask", self.ask),
                  mock.patch.object(guard, "_settings", lambda: {"device": "auto", "volume": "40"}),
                  mock.patch("cartshelf.device.helper", lambda n: f"knulli-{n}")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.threads_end)          # (before the patches go: a late one worked in the next test's pretend system)

    @staticmethod
    def threads_end():
        for t in threading.enumerate():
            if t.name in ("sound-guard", "sound-watch"):
                t.join(5)

    def process(self, pid, name, env=b""):
        (self.proc / str(pid)).mkdir(parents=True)
        (self.proc / str(pid) / "comm").write_text(name + "\n")
        (self.proc / str(pid) / "environ").write_bytes(env)

    def end_manager(self):
        (self.proc / "11" / "comm").write_text("gone\n")

    def popen(self, cmd, **k):
        self.started.append((cmd, k["env"]))
        self.process(20 + len(self.started), "wireplumber")

    def ask(self, *cmd, timeout=0):
        self.asked.append(cmd)
        if cmd[0] == "pactl":
            if cmd[1] == "get-default-sink":
                return "alsa_output.x\n"
            return "1\tauto_null\tPipeWire\n" if guard.manager_gone() else "58\talsa_output.x\tPipeWire\n"
        return self.loud + "\n" if cmd[1:] == ("getSystemVolume",) else ""

    def opened(self):
        return mock.patch.object(sounds.pygame.mixer, "init"), mock.patch.object(sounds.pygame.mixer, "get_init", return_value=None)


class Tests(Case):
    def test_nothing_is_done_while_all_is_well(self):
        self.assertFalse(guard.repair())
        self.assertEqual((self.started, self.asked), ([], []))

    def test_the_manager_is_started_again_as_at_power_on_and_never_louder(self):
        self.end_manager()
        self.assertTrue(guard.repair())
        (cmd, env), = self.started
        self.assertEqual((cmd, env), ([str(self.manager)], {"XDG_RUNTIME_DIR": "/var/run", "HOME": "/there"}))
        self.assertIn(("knulli-audio", "set", "auto"), self.asked)
        self.assertIn(("knulli-audio", "setSystemVolume", "40"), self.asked)
        self.asked, self.loud = [], "20"
        (self.proc / "21" / "comm").write_text("gone\n")
        guard.repair()
        self.assertNotIn("setSystemVolume", [c[1] for c in self.asked])

    def test_the_volume_is_put_back_as_it_was(self):
        self.loud = "0"
        was = guard.level()
        self.end_manager()
        self.loud = "40"                                                 # (what SP 4 came back with)
        guard.repair(was)
        self.assertIn(("knulli-audio", "setSystemVolume", "0"), self.asked)

    def test_the_last_volume_known_counts_more_than_the_setting(self):
        guard.note("65")                                                 # by the volume keys; KNULLI's setting still says 40
        self.end_manager()
        self.loud = "65"
        guard.repair()
        self.assertNotIn("setSystemVolume", [c[1] for c in self.asked])
        (self.proc / "21" / "comm").write_text("gone\n")
        self.loud = "80"                                                 # came back louder than it was
        guard.repair()
        self.assertIn(("knulli-audio", "setSystemVolume", "65"), self.asked)
        (self.proc / "22" / "comm").write_text("gone\n")
        self.asked, self.loud = [], "0"                                  # turned down meanwhile by someone else: never raised
        guard.repair()
        self.assertNotIn("setSystemVolume", [c[1] for c in self.asked])

    def test_the_volume_is_noted_once_after_the_start(self):
        with mock.patch.object(guard, "NOTE_AFTER", 0.05), mock.patch.object(guard, "opens", lambda: True):
            guard.begin()
            end = time.monotonic() + 5
            while not guard.noted() and time.monotonic() < end:
                time.sleep(0.02)
        self.assertEqual(guard.noted(), "80")
        for bad in ("", None, "mute"):
            guard.note(bad)
        self.assertEqual(guard.noted(), "80")

    def test_the_volume_keys_and_the_slider_are_noted(self):
        from cartshelf import osd
        levels = osd.LevelWatcher(lambda: 0, lambda: 0)
        levels._post("volume", 35, "test")
        levels._post("brightness", 90, "test")
        self.assertEqual(guard.noted(), "35")

    def test_an_ended_manager_that_is_still_listed_is_gone(self):
        (self.proc / "11" / "stat").write_text("11 (wire) plumber) S 1 11")
        self.assertFalse(guard.manager_gone())
        (self.proc / "11" / "stat").write_text("11 (wire) plumber) Z 1 11")
        self.assertTrue(guard.manager_gone())

    def test_no_pipewire_is_none_of_our_business(self):
        self.end_manager()
        (self.proc / "10" / "comm").write_text("gone\n")
        self.assertFalse(guard.manager_gone())

    def test_a_device_that_never_answers_leaves_cartshelf_silent_not_stuck(self):
        never = threading.Event()
        self.addCleanup(never.set)
        init, got = self.opened()
        with mock.patch.object(guard, "opens", never.wait), mock.patch.object(guard, "START_WAIT", 0.1), init as opened, got:
            guard.begin()
            began = time.monotonic()
            s = sounds.Sounds("all")
            for _ in range(50):
                s.play("move")
            self.assertLess(time.monotonic() - began, 1.0)
            self.assertFalse(s.ok)
            opened.assert_not_called()
            with mock.patch.object(guard, "AGAIN", 0.0):              # tries that never come back are not piled up for ever
                for _ in range(50):
                    s.play("move")
            self.assertEqual(guard._stuck[0], guard.MOST)
            self.assertLessEqual(sum(t.name == "sound-guard" for t in threading.enumerate()), guard.MOST)

    def test_the_sound_comes_with_the_first_press_after_the_repair(self):
        self.end_manager()
        go = threading.Event()
        init, got = self.opened()
        with mock.patch.object(guard, "opens", lambda: go.wait(5)), mock.patch.object(guard, "START_WAIT", 0.05), init as opened, got:
            guard.begin()
            s = sounds.Sounds("all")
            opened.assert_not_called()
            go.set()
            guard._now[0].thread.join(5)
            s._maker = object()                                          # (no sounds are made here)
            s.play("move")
            opened.assert_called_once()
            self.assertTrue(s.ok)
        self.assertEqual(len(self.started), 1)

    def test_after_a_game_a_missing_manager_is_seen_before_the_device_is_opened(self):
        init, got = self.opened()
        with mock.patch.object(guard, "opens", lambda: True), init as opened, got:
            guard.begin()
            guard._now[0].thread.join(5)
            s = sounds.Sounds("off")
            s.mode, s._maker = "all", object()
            self.end_manager()
            s.resume()
            opened.assert_not_called()
            guard._now[0].thread.join(5)
            s.play("move")
            opened.assert_called_once()

    def test_a_mixer_stuck_in_closing_does_not_keep_the_sound_away(self):
        never, released = threading.Event(), threading.Event()
        self.addCleanup(never.set)

        def close():                                                     # waits for WirePlumber, as SDL does
            while not self.started and not never.wait(0.01):
                pass
            released.set()
        with mock.patch.object(guard, "opens", lambda: True), mock.patch.object(sounds, "_CLOSERS", []), \
                mock.patch.object(sounds.pygame.mixer, "init") as opened, mock.patch.object(sounds.pygame.mixer, "quit", close), \
                mock.patch.object(sounds.pygame.mixer, "get_init", side_effect=lambda: None if released.is_set() else (44100, -16, 2)):
            guard.begin()
            guard._now[0].thread.join(5)
            s = sounds.Sounds("off")
            s.mode, s._maker = "all", object()
            self.end_manager()
            s.suspend(0.05)
            self.assertTrue(s.closing())
            s.resume()                                                   # after the game: asks, though it is still closing
            opened.assert_not_called()
            guard._now[0].thread.join(5)
            s._closer.join(5)
            self.assertEqual(len(self.started), 1)
            s.play("move")
            opened.assert_called_once()
            self.assertTrue(s.ok)

    def test_a_stuck_mixer_asks_once_a_second_not_at_every_press(self):
        s = sounds.Sounds("off")
        s.mode, s._reopen, s._closer = "all", True, mock.Mock(is_alive=lambda: True)
        with mock.patch.object(sounds.sound_guard, "ready", return_value=True) as asked:
            for _ in range(30):
                s.play("move")
        self.assertEqual(asked.call_count, 1)

    def test_before_a_game(self):
        with mock.patch.object(guard, "opens", lambda: True):
            self.end_manager()
            self.assertTrue(guard.before_game())                         # (begin() wasn't called: not a handheld)
            self.assertEqual(self.started, [])
            guard.ON[0] = True
            self.assertTrue(guard.before_game())
            self.assertEqual(len(self.started), 1)
            looked = guard._now[0]
            self.assertTrue(guard.before_game())                         # all is well: nothing is started or opened
            self.assertIs(guard._now[0], looked)
        never = threading.Event()
        self.addCleanup(never.set)
        (self.proc / "21" / "comm").write_text("gone\n")
        with mock.patch.object(guard, "opens", never.wait):              # never holds a game's start for long
            began = time.monotonic()
            self.assertFalse(guard.before_game(0.1))
            self.assertLess(time.monotonic() - began, 1)

    def test_every_way_into_a_game_asks_before_the_sound_is_let_go(self):
        code = (Path(__file__).resolve().parent.parent / "cartshelf" / "app.py").read_text(encoding="utf-8")
        launch = code[code.index("ingame.end_old_games(self.cfg)"):]
        self.assertLess(launch.index("sound_guard.before_game()"), launch.index("handoff.mode("))
        menu = code[code.index("def open_retroarch("):]
        self.assertLess(menu.index("sound_guard.before_game()"), menu.index("self.sounds.suspend()"))

    def test_the_watch_after_a_switch(self):
        guard.watch(1.5)
        self.end_manager()
        end = time.monotonic() + 5
        while not self.started and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(len(self.started), 1)

    def test_an_open_mixer_that_never_closes_does_not_hold_the_end(self):
        never = threading.Event()
        self.addCleanup(never.set)
        with mock.patch.object(sounds, "_CLOSERS", []), mock.patch.object(sounds.pygame.mixer, "get_init", return_value=(44100, -16, 2)), \
                mock.patch.object(sounds.pygame.mixer, "quit", never.wait):
            began = time.monotonic()
            self.assertFalse(sounds.let_go(0.1))
            self.assertFalse(sounds.let_go(5))                           # (stuck already: not asked again)
            self.assertLess(time.monotonic() - began, 2)
        with mock.patch.object(sounds, "_CLOSERS", []), mock.patch.object(sounds.pygame.mixer, "get_init", return_value=(44100, -16, 2)), \
                mock.patch.object(sounds.pygame.mixer, "quit") as closed:
            self.assertTrue(sounds.let_go())
            closed.assert_called_once()

    def test_other_systems_have_no_guard(self):
        self.manager.unlink()
        guard.begin()
        self.assertTrue(guard.ready())


if __name__ == "__main__":
    unittest.main()
