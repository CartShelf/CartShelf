"""Steam games on Linux and Windows: when one runs and when it has ended (pc/steam_playing.py). Made-up process folders; nothing is started."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cartshelf.app import App
from cartshelf.pc import steam_playing as sp


class Processes(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.proc = Path(t.name)

    def add(self, pid, *words, env=()):
        d = self.proc / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes("\0".join(words).encode() + b"\0")
        (d / "environ").write_bytes("\0".join(env).encode() + b"\0")

    def test_the_links_number(self):
        for uri, want in (("steam://rungameid/774181", 774181), ("steam://run/10//x", 10), (f"steam://rungameid/{(3000000001 << 32) | (2 << 24)}", 3000000001),
                          ("steam://uninstall/10", None), ("com.epicgames.launcher://apps/x", None), ("", None)):
            self.assertEqual(sp.number(uri), want)

    def test_steams_reaper(self):
        self.add(5, "/s/ubuntu12_32/reaper", "SteamLaunch", "AppId=7741810", "--", "other")
        self.add(6, "grep", "AppId=774181")
        self.assertIsNone(sp.running(774181, str(self.proc)))
        self.add(7, "/s/ubuntu12_32/reaper", "SteamLaunch", "AppId=774181", "--", "game")
        self.assertEqual(sp.running(774181, str(self.proc)), 7)
        self.assertEqual(sp.running(774181, str(self.proc), known=5), 7)

    def test_without_one_the_number_steam_gave_it(self):
        self.add(8, "game", env=("HOME=/h", "SteamGameId=774181"))
        self.add(9, "game", env=("SteamGameId=77",))
        self.assertEqual(sp.running(774181, str(self.proc)), 8)
        self.assertIsNone(sp.running(5, str(self.proc)))


class Registry(unittest.TestCase):
    def test_steams_notes_on_windows(self):
        apps, one = r"Software\Valve\Steam\Apps\774181", r"Software\Valve\Steam"
        for notes, want in (({(apps, "Running"): 1}, 774181), ({(one, "RunningAppID"): 774181}, 774181), ({(apps, "Running"): 0}, None),
                            ({(one, "RunningAppID"): 77}, None), ({}, None)):
            self.assertEqual(sp.running_windows(774181, value=lambda k, n, notes=notes: notes.get((k, n))), want)


class Watching(unittest.TestCase):
    def watch(self, seen, step=1.0):
        clock = [0.0]
        looks = iter(seen)

        def sleep(s):
            clock[0] += step
        p = sp.SteamPlaying(mock.Mock(), 1, look=lambda n, known=None: next(looks, None), sleep=sleep, clock=lambda: clock[0])
        end = time.monotonic() + 5
        while p.ended is None and time.monotonic() < end:
            time.sleep(0.005)
        return p

    def test_it_ends_when_the_process_has_gone(self):
        p = self.watch([None, None, 7, 7, None, 9, None, None])          # 9: a launcher handed over
        self.assertTrue(p.there)
        self.assertFalse(p.never)
        self.assertEqual(p.code, 0)
        self.assertIsNotNone(p.secs)

    def test_never_seen(self):
        p = self.watch([], step=60.0)
        self.assertTrue(p.never)
        self.assertFalse(p.there)

    def test_which_way(self):
        with mock.patch.object(sp, "SteamPlaying") as made:
            sp.start("steam://rungameid/1", None, platform="win32")
            self.assertEqual(made.call_args[1], {"look": sp.running_windows, "trusted": False})
            sp.start("steam://rungameid/1", None, platform="linux")
            self.assertEqual(made.call_args[1], {})
        self.assertIsNone(sp.start("steam://rungameid/1", None, platform="darwin"))
        self.assertIsNone(sp.start("com.epicgames.launcher://x", None, platform="win32"))

    def test_only_a_game_seen_for_sure_keeps_another_from_starting(self):
        for there, trusted, want in ((False, True, False), (True, True, True), (True, False, False)):
            p = sp.SteamPlaying(mock.Mock(), 1, look=lambda n, known=None: None, clock=lambda: 0.0, trusted=trusted)
            p.drop()
            p.there = there
            self.assertEqual(p.holds, want)

        self.assertIsNone(sp.start("com.epicgames.launcher://x", None, platform="linux"))


class InTheApp(unittest.TestCase):
    def app(self, **p):
        game = mock.Mock(key="steam:1")
        a = mock.Mock(spec=App, playing=mock.Mock(game=game, code=0, started=1.0, ended=2.0, secs=1.0, holds=True, never=False, **p), cfg=mock.Mock(animations=True),
                      mode="shelf", game=game, pending=None, loading=None, t=5.0, sounds=mock.Mock(), fx=mock.Mock())
        a.fx.blocking.return_value = False
        return a, game

    def test_the_cart_comes_out_at_the_end(self):
        a, game = self.app()
        App._playing_tick(a)
        self.assertIsNone(a.playing)
        self.assertEqual((a.fx.add.call_args[0][0], a.fx.add.call_args[1]["key"]), ("eject", "steam:1"))
        a._game_ended.assert_called_once()

    def test_never_started(self):
        a, _ = self.app()
        a.playing.never = True
        App._playing_tick(a)
        self.assertIsNone(a.playing)
        a.fx.add.assert_not_called()
        a._game_ended.assert_not_called()

    def test_waiting_for_steam_keeps_nobody_from_another_game(self):
        a, _ = self.app()
        a.playing.holds, a.playing.ended, waiting = False, None, a.playing
        self.assertFalse(App._playing_first(a, mock.Mock(key="gb:2")))
        waiting.drop.assert_called_once()
        self.assertIsNone(a.playing)


if __name__ == "__main__":
    unittest.main()
