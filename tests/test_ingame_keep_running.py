"""In-game menu "Keep running" (owner 2026-12-03, for once the menu was on the hardware layer; watcher.RUN_KEY): the game is never
frozen while the menu is open on the layer, the pad is the menu's before anything shows (no press reaches the game) and is given
back only when every key is up, no "Game paused" tag over the running game, and an opening drawn into fb0 (the layer refused, its
hidden setting) pauses the game anyway and says so. Pause game stays the default."""
import json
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

from cartshelf.ingame import geom, kit, layer, pad, procs, screen, watcher  # noqa: E402
import test_ingame_onlayer as to  # noqa: E402
import test_ingame_stage3 as t3  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402

S, H = tw.STRIDE, tw.H


class KeepRunning(tw.Base):
    def setUp(self):
        super().setUp()
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        self.fails = self.tmp / "layer-fails"
        self.levels = type("Same", (tw.FakeLevels,), {"read": lambda self: (50, 50)})()
        kit.prepare(self.data, "Kirby", "", dict(t3.INFO_GAME), panel=None)
        self.config(run=True)

    def config(self, **values):
        keys = {"run": watcher.RUN_KEY, "layer": watcher.LAYER_KEY}
        (self.data / "config.json").write_text(json.dumps({keys[k]: v for k, v in values.items()}))

    def watcher(self, pad_, tree=tw.GBA, k=None):
        w = super().watcher(pad_, tree)
        self.k = k or to.Kernel()
        w.layer_open, w.layer_fails = (lambda: layer.Layer.open(kernel=self.k)), str(self.fails)
        w.kill = lambda p, s: (self.sent.append((p, s)), self.k.log.append(("kill", p, s)))
        real_take, real_release = pad_.take, pad_.release
        pad_.take = lambda: (self.k.log.append(("take",)), real_take())
        pad_.release = lambda: (self.k.log.append(("release",)), real_release())
        return w

    def open_(self, batches, k=None, want="resume"):
        p = tw.FakePad(batches)
        w = self.watcher(p, k=k)
        with mock.patch.object(kit, "status_now", lambda *a, **kw: to.ST1), mock.patch.object(watcher, "_minute", lambda: 1), \
                self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(w.open(time.time()), want)
        self.assertFalse(p.grabbed)
        self.assertFalse(w.menu_open)
        return w, p, "\n".join(logs.output)

    def test_on_the_layer_nothing_is_frozen_and_the_controls_are_the_menus_first(self):
        w, p, text = self.open_([[(pad.DOWN, 1), (pad.DOWN, 0)], [], [(pad.B, 1)]])
        self.assertEqual(self.sent, [])                                       # no SIGSTOP, no SIGCONT: the game ran all along
        self.assertIn("menu: retroarch game, 2 processes left running (Keep running)", text)
        self.assertIn("(hardware layer;", text)
        self.assertNotIn("paused", text)
        self.assertIn("menu data: pad ", text)                                # (D's split: the pad taken, nothing frozen)
        self.assertNotIn("menu data: freeze", text)
        log = self.k.log
        self.assertEqual(p.log, ["take", "all up", "release"])               # taken once, given back when every key is up
        self.assertLess(log.index(("take",)), log.index(("alloc",)))         # the pad before anything is on the screen ...
        self.assertLess(log.index(("alloc",)), log.index(("SET", 1)))
        off = len(log) - 1 - log[::-1].index(("SET", 0))
        self.assertLess(off, log.index(("release",)))                        # ... and kept until the layer is off
        self.assertTrue(self.k.all_back(), log)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)       # the game's pages: never read or written
        self.assertFalse(self.fails.exists())

    def test_pause_game_is_the_default_and_the_setting_reads_only_true(self):
        for words in (None, '{"ingame_keep_running": false}', '{"ingame_keep_running": "true"}', "not json at all"):
            with self.subTest(words):
                if words is None:
                    (self.data / "config.json").unlink()
                else:
                    (self.data / "config.json").write_text(words)
                self.assertFalse(watcher.keep_running(self.data))
                self.sent.clear()
                self.open_([[(pad.B, 1)]])
                self.assertEqual(self.sent, [(10, procs.SIGSTOP), (11, procs.SIGSTOP), (11, procs.SIGCONT), (10, procs.SIGCONT)])
        for words in ('{"ingame_keep_running": true}', '{"ingame_menu": true, "ingame_keep_running" :  true}'):
            (self.data / "config.json").write_text(words)
            self.assertTrue(watcher.keep_running(self.data))
            self.assertTrue(watcher.config_true(self.data, watcher.SETTING))      # (the menu itself still On)
        self.assertFalse(watcher.keep_running(self.tmp / "nowhere"))

    def test_no_game_paused_tag_over_a_running_game(self):
        def picture():
            seen = []
            self.open_([[], [(pad.B, 1)]], k=to.Kernel(seen))
            return seen[-1]
        running = picture()
        self.config()                                                         # Pause game
        paused = picture()
        pieces, _ = kit.load_kit(kit.folder(self.data) / kit.BASE)
        tw_, th, _ = pieces["tag"]
        x0, y0 = tw.W - tw_ - 18, geom.TAG_TOP
        diff = [(i % S // 4, i // S) for i in range(0, len(paused), 4) if paused[i:i + 4] != running[i:i + 4]]
        self.assertTrue(diff)
        self.assertTrue(all(x0 <= x < x0 + tw_ and y0 <= y < y0 + th for x, y in diff), diff[:5])   # only the tag's place

    def test_a_kept_still_part_is_never_the_other_modes(self):
        w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
        with mock.patch.object(watcher, "_minute", lambda: 1):
            w.open(time.time())
            running_key = w.still[0]
            self.config()
            w.pad = tw.FakePad([[(pad.B, 1)]])
            w.open(time.time())
        self.assertEqual(running_key[-1], "running")
        self.assertEqual(w.still[0], running_key[:-1])                        # made anew for Pause, under the plain key

    def test_a_refused_layer_pauses_that_opening_and_says_so(self):
        w, p, text = self.open_([[(pad.B, 1)]], k=to.Kernel(fail="set_on"))
        self.assertIn("WARNING:cartshelf.ingame:menu: Keep running, but this opening is drawn into fb0 (no hardware layer): the game "
                      "is paused for it (2 processes frozen)", text)
        self.assertEqual(self.sent, [(10, procs.SIGSTOP), (11, procs.SIGSTOP), (11, procs.SIGCONT), (10, procs.SIGCONT)])
        self.assertEqual(p.log, ["take", "all up", "release"])               # the pad stayed the menu's: never let go between
        log = self.k.log
        self.assertLess(log.index(("take",)), log.index(("kill", 10, procs.SIGSTOP)))
        self.assertLess(log.index(("release",)), log.index(("kill", 11, procs.SIGCONT)))   # given back, then the game runs
        self.assertTrue(self.k.all_back(), log)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)       # fb0 drew it over the frozen game and put it back
        self.assertEqual(self.fails.read_text().strip(), "1")

    def test_the_hidden_fb0_setting_pauses_too(self):
        self.config(run=True, layer=False)
        writes = []
        real = screen.Screen.write
        with mock.patch.object(screen.Screen, "write", lambda scr, off, data: (writes.append(off), real(scr, off, data))):
            w, p, text = self.open_([[(pad.B, 1)]])
        self.assertTrue(writes)
        self.assertIn("Keep running, but this opening is drawn into fb0", text)
        self.assertEqual([s for _, s in self.sent], [procs.SIGSTOP] * 2 + [procs.SIGCONT] * 2)
        self.assertNotIn(("alloc",), self.k.log)
        self.assertFalse(self.fails.exists())                                 # (not a layer failure)

    def test_a_failure_gives_the_pad_back_and_never_freezes(self):
        class Broken(tw.FakePad):
            def events(self):
                raise RuntimeError("the pad broke")
        p = Broken([[(pad.A, 1)]])
        w = self.watcher(p)
        with self.assertRaises(RuntimeError):
            w.open(time.time())
        self.assertEqual(self.sent, [])
        self.assertFalse(p.grabbed)
        self.assertFalse(w.menu_open)
        self.assertTrue(self.k.all_back(), self.k.log)

    def test_save_and_load_state_with_retroarch_running(self):
        """Save / Load state already go to RetroArch after the menu closes, with the game running (a frozen RetroArch reads no
        commands): with Keep running the same commands, the same check of the file written, and nothing frozen or unfrozen."""
        import shutil
        saves = self.tmp / "saves"
        (saves / "gba").mkdir(parents=True)
        w = self.watcher(tw.FakePad([]))
        w.saves = str(saves)
        self.ra.folder, self.ra.stem = str(saves / "gba"), "Kirby"

        def run(keys):
            shutil.rmtree(self.proc, True)
            tw.fake_proc(self.proc, tw.GBA)
            self.ra.sent.clear()
            w.pad = tw.FakePad([[(k, 1)] for k in keys])
            return w.open(time.time())
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(run([pad.DOWN, pad.A]), "save")
        self.assertEqual(self.ra.sent[-1], "SAVE_STATE")
        self.assertIn("retroarch save slot 1: written", "\n".join(logs.output))
        self.assertEqual(self.ra.saved, [1])
        self.assertEqual(run([pad.DOWN, pad.DOWN, pad.A]), "load")
        self.assertEqual(self.ra.sent, ["LOAD_STATE_SLOT 1"])
        self.assertEqual(self.sent, [])

    def test_hold(self):
        sent = []
        h = procs.Hold([1, 2, 3], kill=lambda p, s: sent.append((p, s)))
        self.assertFalse(h.on)
        h.thaw()                                                              # nothing frozen: nothing sent
        self.assertEqual(h.freeze(), [1, 2, 3])
        self.assertEqual(h.freeze(), [1, 2, 3])                               # once
        self.assertTrue(h.on)
        h.thaw()
        h.thaw()
        self.assertEqual(sent, [(1, procs.SIGSTOP), (2, procs.SIGSTOP), (3, procs.SIGSTOP),
                                (3, procs.SIGCONT), (2, procs.SIGCONT), (1, procs.SIGCONT)])


if __name__ == "__main__":
    unittest.main()
