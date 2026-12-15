"""The volume / brightness card over a running game (levelbar.py; owner 2026-12-04, "Brightness + volume (Recommended)"): the shelf's
own card byte for byte from levels.kit, top right on a 400 x 48 layer, the game never frozen or touched; nothing runs while no level
key is pressed; Knulli still changes the level (only read here); MENU + Vol never opens the menu; a refused layer = no card."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf.ingame import kit, layer, levelbar, pad, taps, watcher  # noqa: E402
import test_ingame_layer as tl  # noqa: E402
import test_ingame_stage3 as t3  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402


class Pieces(t3.Pygame):
    def test_every_card_is_the_shelf_s_own_card(self):
        """levels.kit's pieces put together = ui.py's own card (_level_base + _level_blocks) for that kind and value, pre-multiplied,
        byte for byte: every value 0-100, volume (muted at 0) and brightness."""
        pieces, meta = levelbar.draw_pieces()
        for kind in levelbar.KINDS:
            for v in range(101):
                with self.subTest(kind=kind, value=v):
                    self.assertEqual(bytes(levelbar.compose(kind, v, pieces, meta)),
                                     levelbar.premultiplied(levelbar.card(kind, v)))
        chip = slice(levelbar.W * 4 * 10, levelbar.W * 4 * 38)                         # the chip's rows
        self.assertNotEqual(levelbar.compose("volume", 0, pieces, meta)[chip], levelbar.compose("volume", 1, pieces, meta)[chip])
        self.assertIsNone(levelbar.compose("volume", 5, {}, meta))                     # (no pieces: no card)

    def test_premultiplied_and_faded(self):
        s = pygame.Surface((2, 1), pygame.SRCALPHA)
        s.set_at((0, 0), (200, 100, 50, 128))
        s.set_at((1, 0), (255, 255, 255, 0))
        self.assertEqual(levelbar.premultiplied(s), bytes([25, 50, 100, 128, 0, 0, 0, 0]))     # B G R A, colour x alpha
        pic = bytes([25, 50, 100, 128])
        self.assertEqual(levelbar.faded(pic, 1.0), pic)
        self.assertEqual(levelbar.faded(pic, 0.0), bytes(4))
        half = levelbar.faded(pic, 0.5)
        self.assertEqual(list(half), [13, 25, 50, 64])                                 # colour and alpha alike

    def test_prepare_draws_once_and_again_for_another_look(self):
        folder = self.data / "ingame"
        folder.mkdir()
        levelbar.prepare(folder)
        path = folder / levelbar.KIT
        self.assertTrue(path.exists())
        pieces, meta = kit.load_kit(path)
        self.assertIn("pct_100", pieces)
        self.assertEqual(meta["look"], levelbar.look_key())
        with mock.patch.object(levelbar, "draw_pieces", side_effect=AssertionError("drawn again")):
            levelbar.prepare(folder)                                                   # the same look: kept
        other = {**levelbar.look_key(), "v": -1}
        with mock.patch.object(levelbar, "look_key", return_value=other):
            levelbar.prepare(folder)
        self.assertEqual(kit.load_kit(path)[1]["look"], other)
        from cartshelf import scale
        path.unlink()
        with mock.patch.object(scale, "S", 1.5):
            levelbar.prepare(folder)                                                   # not the handheld's units: none
        self.assertFalse(path.exists())

    def test_kit_prepare_draws_it_and_a_failure_never_stops_a_launch(self):
        kit.prepare(self.data, "Kirby", "", dict(t3.INFO_GAME))
        self.assertTrue((kit.folder(self.data) / levelbar.KIT).exists())
        with mock.patch.object(levelbar, "draw_pieces", side_effect=RuntimeError("boom")), \
                self.assertLogs("cartshelf.ingame.kit", "WARNING"):
            (kit.folder(self.data) / levelbar.KIT).unlink()
            kit.prepare(self.data, "Kirby", "", dict(t3.INFO_GAME))
        self.assertTrue((kit.folder(self.data) / kit.GAME_KIT).exists())


class Steps(unittest.TestCase):
    def test_the_steps_volume_key_sh_makes(self):
        self.assertEqual([levelbar.step(v, "volume", True) for v in (0, 50, 98, 100)], [5, 55, 100, 100])
        self.assertEqual([levelbar.step(v, "volume", False) for v in (0, 3, 50)], [0, 0, 45])
        self.assertEqual([levelbar.step(v, "brightness", True) for v in (1, 3, 5, 97)], [5, 5, 10, 100])
        self.assertEqual([levelbar.step(v, "brightness", False) for v in (1, 5, 6, 50)], [1, 1, 1, 45])


class FakeLayer:
    def __init__(self, w, h, log, refuse=False):
        if refuse:
            raise layer.LayerError(16, "ch0 lyr0 is already on")
        self.w, self.h, self.log = w, h, log
        self.buf, self.win, self.on, self.closed = bytearray(w * h * 4), None, False, False
        log.append(("open", w, h))

    def write(self, off, data):
        self.buf[off:off + len(data)] = data
        self.log.append(("write", bytes(data)))

    def show(self, win=None, crop=None):
        self.on, self.win = True, win
        self.log.append(("show", win))

    def close(self):
        self.on, self.closed = False, True
        self.log.append(("close",))


class SyncReader:
    """levelbar.Reader without its thread: ask() reads at once."""

    def __init__(self, values):
        self.values, self.busy, self.answer, self.asked = list(values), False, None, 0

    def ask(self):
        self.asked += 1
        self.answer = (self.values.pop(0) if self.values else None,)

    def take(self):
        got, self.answer = self.answer, None
        return got

    def forget(self):
        self.answer = None


class BarTests(t3.Pygame):
    def setUp(self):
        super().setUp()
        folder = kit.folder(self.data)
        folder.mkdir(parents=True)
        levelbar.prepare(folder)
        self.pieces, self.meta = kit.load_kit(folder / levelbar.KIT)
        self.now = [100.0]
        self.log = []
        self.light = [40]
        self.refuse = False

    def bar(self, volumes=()):
        b = levelbar.Bar(self.data, lambda w, h: FakeLayer(w, h, self.log, self.refuse), light=lambda: self.light[0],
                         clock=lambda: self.now[0], log=watcher.log)
        b.reader = SyncReader(volumes)
        return b

    def run_for(self, b, seconds, step=0.01):
        end = self.now[0] + seconds
        while self.now[0] < end - 1e-9:
            self.now[0] = round(self.now[0] + step, 6)
            w = b.wake_at()
            if w is not None and w <= self.now[0] + 1e-9:
                b.tick()

    def shown(self):
        return [e[1] for e in self.log if e[0] == "write"]

    def card(self, kind, v):
        return bytes(levelbar.compose(kind, v, self.pieces, self.meta))

    def test_nothing_runs_until_a_level_key(self):
        b = self.bar()
        self.assertIsNone(b.wake_at())                       # the watcher sleeps on the pad: no time-out at all
        self.run_for(b, 1.0)
        self.assertEqual(self.log, [])

    def test_volume_the_first_press_reads_then_steps_and_fades_away(self):
        b = self.bar([60, 65])
        b.press("volume", True)
        self.assertEqual(self.log, [])                       # the level isn't known yet: read first (beside the game)
        self.run_for(b, 0.02)
        self.assertEqual(self.log[:3], [("open", 400, 48), ("write", self.card("volume", 65)), ("show", (306, 14, 400, 48))])
        b.release()
        self.run_for(b, levelbar.VOLUME_AFTER + 0.05)
        self.assertEqual(b.reader.asked, 2)                  # once at the press, once after the release
        self.assertEqual(len(self.shown()), 1)               # the read after it agreed: nothing drawn again
        self.run_for(b, levelbar.SHOW_S + levelbar.FADE_S + 0.1)
        fades = self.shown()[1:]
        self.assertEqual(len(fades), levelbar.FADE_FRAMES - 1)
        alphas = [max(f[3::4]) for f in fades]
        self.assertEqual(alphas, sorted(alphas, reverse=True))
        self.assertEqual(self.log[-1], ("close",))
        self.assertIsNone(b.wake_at())                       # down again: nothing more until the next key
        self.assertIsNone(b.lay)

    def test_quick_presses_step_at_once_and_a_late_read_never_takes_one_back(self):
        b = self.bar([50, 55, 65, 70])
        b.press("volume", True)
        self.run_for(b, 0.02)                                # read 50 (before the step lands): shows 55
        b.release()
        self.now[0] += 0.05
        b.press("volume", True)                              # shows 60 at once (the step)
        self.assertEqual(self.shown()[-1], self.card("volume", 60))
        b.release()
        self.now[0] += 0.05
        b.press("volume", True)                              # 65, and held
        self.run_for(b, 0.35)                                # a read 0.3 s in says 55 (Knulli is behind): not believed yet
        self.assertEqual(b.reader.asked, 2)
        b.release()
        self.run_for(b, levelbar.VOLUME_AFTER + 0.05)        # after the release: 65, as shown
        self.assertEqual(b.reader.asked, 3)
        self.assertEqual(self.shown(), [self.card("volume", v) for v in (55, 60, 65)])
        b.press("volume", True)
        b.release()
        self.run_for(b, levelbar.VOLUME_AFTER + 0.05)
        self.assertEqual(self.shown()[-1], self.card("volume", 70))           # (the step and Knulli agree)
        self.assertNotIn(self.card("volume", 50), self.shown())

    def test_brightness_is_read_from_the_screen_while_the_key_is_down(self):
        b = self.bar()
        self.light[0] = 40
        b.press("brightness", False)                         # 40 read at the press: 35 shown at once
        self.assertEqual(self.shown(), [self.card("brightness", 35)])
        self.light[0] = 35
        self.run_for(b, 0.5)
        self.light[0] = 30                                    # held: the level goes on
        self.run_for(b, 0.3)
        b.release()
        self.run_for(b, levelbar.LIGHT_AFTER + 0.05)
        self.assertEqual(self.shown()[-1], self.card("brightness", 30))
        self.run_for(b, levelbar.SHOW_S + levelbar.FADE_S + 0.1)
        self.assertEqual(self.log[-1], ("close",))
        self.assertIsNone(b.wake_at())

    def test_the_first_showing_is_logged_once_per_game(self):
        b = self.bar()
        self.light[0] = 40
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            for _ in range(2):                               # shown, faded and closed; then shown again
                b.press("brightness", True)
                b.release()
                self.run_for(b, levelbar.LIGHT_AFTER + levelbar.SHOW_S + levelbar.FADE_S + 0.1)
                self.assertIsNone(b.lay)
            b.press("brightness", True)
            b.release()
        self.assertEqual(sum(1 for e in self.log if e[0] == "open"), 3)
        lines = [m for m in logs.output if "level card" in m]
        self.assertEqual(len(lines), 1, logs.output)
        self.assertIn("level card: first shown in this game (brightness, on the layer at 306,14 400x48)", lines[0])

    def test_a_read_still_running_when_the_menu_takes_the_layer_never_brings_the_card_back(self):
        """2026-12-04 (the manager's MENU-tap-over-the-card check): the menu closes the card while knulli-audio still answers; that
        answer, taken after the menu closed, showed the card again. The real Reader (a thread) here."""
        import threading
        asked, answer = threading.Event(), threading.Event()

        def slow():
            asked.set()
            answer.wait(5)
            return 55
        b = levelbar.Bar(self.data, lambda w, h: FakeLayer(w, h, self.log), light=lambda: 40, volume=slow,
                         clock=lambda: self.now[0], log=watcher.log)
        b.known["volume"] = 50
        b.press("volume", True)                              # 55 shown at once; a read 0.3 s later
        b.release()
        self.run_for(b, levelbar.VOLUME_AFTER + 0.02)
        self.assertTrue(asked.wait(5))
        self.assertTrue(b.reader.busy)
        b.close()                                            # the menu takes the layer (watcher.open)
        self.assertEqual(self.log[-1], ("close",))
        answer.set()
        end = time.monotonic() + 5
        while b.reader.busy and time.monotonic() < end:
            time.sleep(0.01)
        self.now[0] += 2.0                                   # the menu was open a while
        n = len(self.log)
        self.run_for(b, 1.0)
        self.assertEqual(self.log[n:], [])                   # nothing opened or drawn after the menu closed
        self.assertIsNone(b.lay)
        self.assertIsNone(b.wake_at())

    def test_the_reader_answers_after_a_forget_only_for_a_new_read(self):
        import threading
        go = threading.Event()
        r = levelbar.Reader(lambda: (go.wait(5), 70)[1])
        r.ask()
        r.forget()
        go.set()
        end = time.monotonic() + 5
        while r.busy and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIsNone(r.take())
        r.ask()
        while r.busy and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(r.take(), (70,))

    def test_volume_then_brightness_uses_the_same_layer(self):
        b = self.bar([50])
        b.press("volume", False)
        self.run_for(b, 0.02)
        b.release()
        b.press("brightness", True)
        self.assertEqual(sum(1 for e in self.log if e[0] == "open"), 1)
        self.assertEqual(self.shown()[-1], self.card("brightness", 45))

    def test_a_refused_layer_means_no_card_for_this_game(self):
        self.refuse = True
        b = self.bar()
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            b.press("brightness", True)
        self.assertIn("level card: the layer was refused", logs.output[0])
        self.assertTrue(b.disabled)
        self.refuse = False
        b.press("brightness", True)
        self.run_for(b, 1.0)
        self.assertEqual(self.log, [])                       # never tried again, nothing drawn anywhere
        self.assertIsNone(b.wake_at())

    def test_close_takes_it_down_at_once(self):
        b = self.bar()
        b.press("brightness", True)
        b.close()
        self.assertEqual(self.log[-1], ("close",))
        self.assertIsNone(b.lay)
        self.assertIsNone(b.wake_at())

    def test_no_kit_no_card(self):
        (kit.folder(self.data) / levelbar.KIT).unlink()
        b = self.bar()
        with self.assertLogs("cartshelf.ingame", "WARNING"):
            b.press("brightness", True)
        self.assertTrue(b.disabled)
        self.assertEqual(self.log, [])


class InTheWatcher(tw.Base):
    """The watcher's side: the keys from the pad it already reads, the card's wake-ups only while it is up, MENU + Vol never a
    tap, the In-game menu Off / fb0 only = no card, the menu takes the layer from the card."""

    def setUp(self):
        super().setUp()
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()                                    # (fonts made before an earlier test's pygame.quit are dead)
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        levelbar.prepare(kit.folder(self.data))
        self.events, self.opened = [], []

    def watcher(self, pad_, tree=tw.GBA, **kw):
        w = super().watcher(pad_, tree)
        log = self.events
        w.layer_open = lambda: layer.Layer.open(kernel=tl.FakeKernel())
        w.layer_fails = str(self.tmp / "layer-fails")
        w.bar_layer_open = lambda wd, ht: FakeLayer(wd, ht, log)
        w.bar_kw = {"light": lambda: 50, "volume": lambda: 50}
        w.open = lambda tap_wall=None: self.opened.append(tap_wall)
        return w

    def run_w(self, w, seconds=0.4):
        end = time.monotonic() + seconds
        w.run(until=lambda: time.monotonic() > end)

    def test_vol_shows_the_volume_menu_vol_the_brightness_and_never_the_menu(self):
        w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)], [], [],
                                     [(taps.MENU, 1)], [(pad.VOL_DOWN, 1)], [(pad.VOL_DOWN, 0)], [(taps.MENU, 0)], [], [], []]))
        kinds = []
        real_press = levelbar.Bar.press
        with mock.patch.object(levelbar.Bar, "press", lambda b, kind, up: (kinds.append((kind, up)), real_press(b, kind, up))):
            self.run_w(w, 0.6)
        self.assertEqual(kinds, [("volume", True), ("brightness", False)])
        self.assertEqual(self.opened, [])                    # MENU + Vol: never a MENU tap
        self.assertIn(("open", 400, 48), self.events)
        self.assertEqual([e[1] for e in self.events if e[0] == "show"][0], (306, 14, 400, 48))
        self.assertEqual(self.events[-1], ("close",))        # the watcher's end gives the layer back

    def test_a_menu_tap_with_the_card_up_still_opens_the_menu(self):
        w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)], [], [(taps.MENU, 1)], [(taps.MENU, 0)], [], [], [], []]))
        self.run_w(w, 0.6)
        self.assertEqual(len(self.opened), 1)                # (the real open() closes the card first: next test)

    def test_the_real_open_closes_the_card_first(self):
        w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
        del w.open                                           # (the real one)
        bar = mock.Mock()
        w.bar = bar
        order = []
        bar.close.side_effect = lambda: order.append("card closed")
        real_layer = w._layer
        w._layer = lambda: (order.append("menu takes the layer"), real_layer())[1]
        kit.prepare(self.data, "Kirby", "", dict(t3.INFO_GAME))
        self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(order[:2], ["card closed", "menu takes the layer"])

    def test_no_card_with_the_menu_off_or_fb0_only(self):
        for config in ({"ingame_menu": False}, {"ingame_layer": False}):
            with self.subTest(config=config):
                import json
                (self.data / "config.json").write_text(json.dumps(config))
                w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)], [(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)]]))
                self.events.clear()
                self.run_w(w, 0.3)
                self.assertIsNone(w.bar)
                self.assertTrue(w.bar_tried)                 # (decided once: not read again at every press)
                self.assertEqual(self.events, [])
        (self.data / "config.json").unlink()

    # -- the mark: volume-key.sh leaves RetroArch's own message out while the card can show (manager, 2026-12-04) ---------------

    def marked_run(self, w, seconds=0.3):
        mark = self.tmp / "level-bar"
        w.bar_mark = str(mark)
        seen = []
        real_wait = w.pad.wait
        w.pad.wait = lambda t: (seen.append(mark.read_text() if mark.exists() else None), real_wait(t))[1]
        self.run_w(w, seconds)
        return mark, seen

    def test_the_mark_holds_the_watchers_pid_while_it_runs_and_goes_at_its_end(self):
        w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)]]))
        mark, seen = self.marked_run(w)
        self.assertTrue(seen)
        self.assertEqual(set(seen), {f"{os.getpid()}\n"})   # there from the start (before any key), the whole time
        self.assertFalse(mark.exists())
        self.assertFalse(w.marked)

    def test_no_mark_when_the_card_cant_show(self):
        import json
        for config in ({"ingame_menu": False}, {"ingame_layer": False}, None):
            with self.subTest(config=config):
                if config is None:
                    (self.data / "config.json").unlink()
                    (kit.folder(self.data) / levelbar.KIT).unlink()          # (no levels.kit)
                else:
                    (self.data / "config.json").write_text(json.dumps(config))
                w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)]]))
                mark, seen = self.marked_run(w, 0.2)
                self.assertEqual(set(seen), {None})
                self.assertFalse(mark.exists())

    def test_a_refused_card_takes_the_mark_away_at_once(self):
        def refuse(wd, ht):
            raise layer.LayerError(12, "ALLOC failed")
        w = self.watcher(tw.FakePad([[], [(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)], [], []]))
        w.bar_layer_open = refuse
        w.bar_kw = {"light": lambda: 50, "volume": lambda: 50}
        with self.assertLogs("cartshelf.ingame", "WARNING"):
            mark, seen = self.marked_run(w, 0.4)
        self.assertEqual(seen[0], f"{os.getpid()}\n")
        self.assertIsNone(seen[-1])                          # gone while the watcher still runs: the message shows again
        self.assertFalse(w.marked)

    def test_a_mark_naming_another_watcher_is_left_alone(self):
        w = self.watcher(tw.FakePad([]))
        mark = self.tmp / "level-bar"
        w.bar_mark = str(mark)
        w.mark()
        self.assertTrue(w.marked)
        mark.write_text("99999\n")                           # (another watcher wrote its own since)
        w.unmark()
        self.assertEqual(mark.read_text(), "99999\n")

    def test_an_unwritable_mark_only_keeps_retroarchs_message(self):
        w = self.watcher(tw.FakePad([[(pad.VOL_UP, 1)], [(pad.VOL_UP, 0)]]))
        w.bar_mark = str(self.tmp / "no-such-folder" / "level-bar")
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            self.run_w(w, 0.2)
        self.assertIn("mark not written", logs.output[0])
        self.assertFalse(w.marked)
        self.assertIn(("open", 400, 48), self.events)       # the card itself still shows

    def test_the_real_watcher_marks_and_tests_dont(self):
        import inspect
        self.assertEqual(watcher.LEVEL_BAR_MARK, "/var/run/cartshelf-level-bar")
        self.assertIn("bar_mark=LEVEL_BAR_MARK", inspect.getsource(watcher.main))
        self.assertIsNone(watcher.Watcher(str(self.data)).bar_mark)
        self.assertEqual(watcher.BAR_KIT, os.path.join(kit.FOLDER, levelbar.KIT))

    def test_without_a_level_key_the_wait_has_no_time_out(self):
        timeouts = []
        p = tw.FakePad()
        real_wait = p.wait
        p.wait = lambda t: (timeouts.append(t), real_wait(t))[1]
        w = self.watcher(p)
        self.run_w(w, 0.15)
        self.assertTrue(timeouts)
        self.assertEqual(set(timeouts), {None})              # select() on the pad with no time-out: nothing runs during play


if __name__ == "__main__":
    unittest.main()
