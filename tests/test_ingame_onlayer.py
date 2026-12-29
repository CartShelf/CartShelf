"""The in-game menu on the hardware layer (plan 2026-12-03, steps 2-4): the menu as one pre-multiplied picture (kit.layer_alpha,
kit.with_alpha, kit.Sweep) that the display engine blends over the game to today's look, and the watcher's opening on the layer
(layer.py against tests/test_ingame_layer.FakeKernel): freeze -> fill -> SET on, close = off -> free -> unfreeze; fb0 for an
opening the layer refuses, for the boot after two refusals, and when the hidden setting says so. The game's page is never touched."""
import json
import os
import random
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

from cartshelf.ingame import blend, geom, kit, layer, menu as menu_mod, pad, procs, screen, themed, watcher  # noqa: E402
import test_ingame_layer as tl  # noqa: E402
import test_ingame_stage3 as t3  # noqa: E402
import test_ingame_themed as tt  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402

W, H, S = tw.W, tw.H, tw.STRIDE
INFO = {"stride": S, "xres": W, "yres": H}
ST1 = {"clock": "21:47", "level": 85, "charging": False}
ST2 = {"clock": "9:48 PM", "level": 12, "charging": True}
TOLERANCE = 2          # the display engine's blend vs today's veil + see-through pieces: rounding only


def composite(pic: bytes, game: bytes) -> bytearray:
    """What the display engine shows: the pre-multiplied picture + the game * (255 - alpha) / 255 (BGR; the 4th byte ignored)."""
    out = bytearray(pic)
    a = pic[3::4]
    for p in range(len(a)):
        k = 255 - a[p]
        if k:
            i = p * 4
            for c in (i, i + 1, i + 2):
                out[c] = min(255, pic[c] + (game[c] * k + 127) // 255)
    return out


def worst(ours: bytes, theirs: bytes) -> int:
    return max(max(abs(x - y) for x, y in zip(ours[c::4], theirs[c::4])) for c in range(3))


def layer_picture(pieces, meta, header, view, kind="port", ach=None, apieces=None, status=ST1):
    frame = kit.compose(kit.frame_base(kit.black_page(INFO), INFO, pieces, header), S, {**view, "status": status}, kind, pieces,
                        meta, ach=ach, apieces=apieces)
    return kit.with_alpha(frame, kit.layer_alpha(frame, INFO, pieces, status))


def todays(game, pieces, meta, header, view, kind="port", ach=None, apieces=None, status=ST1):
    return kit.compose(kit.frame_base(game, INFO, pieces, header), S, {**view, "status": status}, kind, pieces, meta, ach=ach,
                       apieces=apieces)


class Picture(t3.Pygame):
    """The layer's picture blended over a game against today's frame drawn into that game's page: the same to +-2."""

    def kits(self, look):
        panel = themed.panel(tt.scene()) if look == "themed" else None
        kit.prepare(self.data, "Kirby & The Amazing Mirror", "", {**t3.INFO_GAME, "ach": t3.PORT_ACH}, panel=panel)
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        return pieces, meta, kit.load(kit.folder(self.data) / kit.GAME_KIT).get("header")

    def test_menu_and_achievements_both_looks(self):
        game = tt.game_page()
        for look in ("plain", "themed"):
            pieces, meta, header = self.kits(look)
            self.assertEqual(kit.themed(pieces, INFO), look == "themed")
            ach = {**t3.PORT_ACH, "themed": True} if look == "themed" else dict(t3.PORT_ACH)
            apieces = kit.draw_ach_pieces(ach)
            cases = [("menu", geom.TAB_MENU, 0, ST1), ("menu, cursor down, 12 % charging", geom.TAB_MENU, 0, ST2),
                     ("achievements", geom.TAB_ACH, 5, ST1), ("no clock", geom.TAB_MENU, 0, None)]
            for name, tab, asel, st in cases:
                with self.subTest(look=look, case=name):
                    m = menu_mod.Menu(menu_mod.rows("port"))
                    m.ach = list(ach["items"])
                    m.tab, m.asel = tab, asel
                    if "down" in name:
                        m.key(pad.DOWN)
                    view = m.view()
                    pic = layer_picture(pieces, meta, header, view, ach=ach, apieces=apieces, status=st)
                    want = todays(game, pieces, meta, header, view, ach=ach, apieces=apieces, status=st)
                    self.assertLessEqual(worst(composite(pic, game), want), TOLERANCE)
                    x0 = kit.opaque_w(pieces, INFO)
                    self.assertEqual(set(pic[3::4][:x0]), {255})                          # the panel: opaque
                    self.assertLess(min(pic[3::4]), 255)                                 # the game shows on the right

    def test_the_game_is_never_part_of_the_picture(self):
        pieces, meta, header = self.kits("themed")
        view = menu_mod.Menu(menu_mod.rows("port")).view()
        a = layer_picture(pieces, meta, header, view)
        self.assertEqual(a, layer_picture(pieces, meta, header, view))
        for game in (bytes(W * H * 4), bytes([255, 255, 255, 0]) * (W * H), tt.game_page()):
            self.assertLessEqual(worst(composite(a, game), todays(game, pieces, meta, header, view)), TOLERANCE)

    def test_the_sweep_frames(self):
        """R1 on the layer: each sweep frame over the game = today's reveal_page over the game's page."""
        game = tt.game_page()
        pieces, meta, header = self.kits("themed")
        view = menu_mod.Menu(menu_mod.rows("port")).view()
        settled = layer_picture(pieces, meta, header, view)
        settled_today = todays(game, pieces, meta, header, view)
        sweep = kit.Sweep(settled, INFO, pieces)
        for part in (0.0, 0.05, 0.3, 0.6, 0.95):
            with self.subTest(part=part):
                want = kit.reveal_page(game, settled_today, INFO, pieces, part)
                self.assertLessEqual(worst(composite(sweep.frame(part), game), want), TOLERANCE)

    def test_the_still_part_made_before_the_menu_opens_gives_the_same_bytes(self):
        """kit.layer_static (made in the tap wait) + status_alpha (only the clock / battery corner per opening and minute) =
        byte for byte what frame_base + layer_alpha over the whole frame give, both looks, every status, both tabs; the
        sweep's strips made beforehand = the sweep's own."""
        for look in ("plain", "themed"):
            pieces, meta, header = self.kits(look)
            st = kit.layer_static(INFO, pieces, header)
            self.assertEqual(st["base"], kit.frame_base(kit.black_page(INFO), INFO, pieces, header))
            self.assertEqual((st["strips"] is not None), look == "themed")
            ach = {**t3.PORT_ACH, "themed": True} if look == "themed" else dict(t3.PORT_ACH)
            apieces = kit.draw_ach_pieces(ach)
            for tab in (geom.TAB_MENU, geom.TAB_ACH):
                for status in (ST1, ST2, None, {"clock": "12:00", "level": None, "charging": False},
                               {"clock": "23:59", "level": 100, "charging": True}, {"clock": "", "level": 50}):
                    with self.subTest(look=look, tab=tab, status=status):
                        m = menu_mod.Menu(menu_mod.rows("retroarch", [(1, 1.0)], now=2.0))
                        m.ach, m.tab = list(ach["items"]), tab
                        frame = kit.compose(st["base"], S, {**m.view(), "status": status}, "retroarch", pieces, meta, ach=ach,
                                            apieces=apieces)
                        self.assertEqual(kit.status_alpha(st, frame, INFO, pieces, status),
                                         kit.layer_alpha(frame, INFO, pieces, status))
            if look == "themed":
                settled = layer_picture(pieces, meta, header, menu_mod.Menu(menu_mod.rows("port")).view())
                for part in (0.0, 0.4, 0.99):
                    self.assertEqual(kit.Sweep(settled, INFO, pieces, st["strips"]).frame(part),
                                     kit.Sweep(settled, INFO, pieces).frame(part))

    def test_what_is_kept_between_openings_gives_the_same_bytes(self):
        """kit.keep (A, manager 2026-12-04: the still part kept for the game's next opening) drops the white strip's rows below
        the clock / battery corner: status_alpha gives byte for byte the same from it, every status (12 h and 24 h clocks, every
        battery width, charging, none), both tabs, both looks; nothing else of the still part is copied."""
        statuses = [ST1, ST2, None, {"clock": "12:00", "level": None, "charging": False}, {"clock": "", "level": 50}]
        statuses += [{"clock": c, "level": lv, "charging": ch} for c in ("0:00", "23:59", "12:59 AM", "10:10 PM")
                     for lv in (0, 5, 42, 100) for ch in (False, True)]
        for look in ("plain", "themed"):
            pieces, meta, header = self.kits(look)
            st = kit.layer_static(INFO, pieces, header)
            kept = kit.keep(st, INFO)
            if st["white"] is not None:
                _, cy, _, ch = kit.status_rect(S)
                self.assertEqual(len(kept["white"]), (W - st["x0"]) * 4 * (cy + ch))
                self.assertLess(len(kept["white"]), len(st["white"]) // 4)
            for k in ("base", "alpha", "strips"):
                self.assertIs(kept[k], st[k])
            ach = {**t3.PORT_ACH, "themed": True} if look == "themed" else dict(t3.PORT_ACH)
            apieces = kit.draw_ach_pieces(ach)
            for tab in (geom.TAB_MENU, geom.TAB_ACH):
                for status in statuses:
                    with self.subTest(look=look, tab=tab, status=status):
                        m = menu_mod.Menu(menu_mod.rows("retroarch", [(1, 1.0)], now=2.0))
                        m.ach, m.tab = list(ach["items"]), tab
                        frame = kit.compose(st["base"], S, {**m.view(), "status": status}, "retroarch", pieces, meta, ach=ach,
                                            apieces=apieces)
                        self.assertEqual(kit.status_alpha(kept, frame, INFO, pieces, status),
                                         kit.status_alpha(st, frame, INFO, pieces, status))

    def test_the_still_part_s_cuts_give_the_same_bytes(self):
        """Still-part plan 2026-12-05 (the first opening's "picture: still part made", 194-216 ms on the SP): cut 2, frame_base from
        no page = over a black page, both looks, with and without the header; cut 3, the sweep's strips from the shadow's own
        colours and levels = mixing it over a black and a white strip: the wall's real shadow, a made-up one with every alpha,
        clear gaps inside and between runs and runs at both edges, and an opaque piece (the mixing way)."""
        for look in ("plain", "themed"):
            pieces, meta, header = self.kits(look)
            for head in (header, None):
                with self.subTest(look=look, header=head is not None):
                    self.assertEqual(kit.frame_base(None, INFO, pieces, head),
                                     kit.frame_base(kit.black_page(INFO), INFO, pieces, head))
        pieces, _, _ = self.kits("themed")
        self.assertTrue(blend.is_see(pieces["theme_shadow"][2]))
        self.assertEqual(kit.Sweep.strips(INFO, pieces), kit.Sweep._strips_mixed(INFO, pieces))
        rnd, sw = random.Random(5), 37
        rgba = bytearray()
        for y in range(H):
            for x in range(sw):
                gap = (x + 3 * y) % 41
                a = 0 if gap < 2 or 20 <= gap < 40 else (255, 1, 128, rnd.randrange(256))[x % 4]
                rgba += bytes((rnd.randrange(256), rnd.randrange(256), rnd.randrange(256), a))
        alphas = set(rgba[3::4])
        self.assertTrue({0, 1, 128, 255} <= alphas and len(alphas) > 200)
        made = {**pieces, "theme_shadow": (sw, H, blend.encode(bytes(rgba), sw, H))}
        runs = blend.runs_of(made["theme_shadow"][2])[0]
        self.assertTrue(any(runs[i + 1] == 0 for i in range(0, len(runs), 3)))
        self.assertTrue(any(runs[i + 1] + runs[i + 2] == sw for i in range(0, len(runs), 3)))
        self.assertEqual(kit.Sweep.strips(INFO, made), kit.Sweep._strips_mixed(INFO, made))
        opaque = {**pieces, "theme_shadow": (sw, H, bytes(rgba))}
        self.assertEqual(kit.Sweep.strips(INFO, opaque), kit.Sweep._strips_mixed(INFO, opaque))
        st = kit.layer_static(INFO, pieces, None)
        self.assertEqual(st["strips"], kit.Sweep._strips_mixed(INFO, pieces))


class FakeLay:
    def __init__(self):
        self.on, self.writes, self.shows = False, 0, 0

    def write(self, offset, data):
        self.writes += 1

    def show(self, win=None, crop=None):
        self.on, self.shows = True, self.shows + 1


class Watcher(tw.Base):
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
        self.opened = 0
        self.levels = type("Same", (tw.FakeLevels,), {"read": lambda self: (50, 50)})()     # (no slider change mid-test)

    def prepare(self, look="plain", animate=True):
        panel = themed.panel(tt.scene()) if look == "themed" else None
        kit.prepare(self.data, "Kirby", "", {**t3.INFO_GAME, "animate": animate}, panel=panel)

    def watcher(self, pad_, tree=tw.GBA, k=None):
        w = super().watcher(pad_, tree)
        self.k = k or Kernel()

        def open_():
            self.opened += 1
            return layer.Layer.open(kernel=self.k)
        w.layer_open, w.layer_fails = open_, str(self.fails)
        w.kill = lambda p, s: (self.sent.append((p, s)), self.k.log.append(("kill", p, s)))
        real_release = pad_.release
        pad_.release = lambda: (self.k.log.append(("release",)), real_release())
        return w

    def fb0_final(self, batches, **patches):
        """Today's last frame for the same keys: the fb0 path's writes over the game's page (all but the restore)."""
        (self.data / "config.json").write_text(json.dumps({"ingame_layer": False}))
        writes = []
        real = screen.Screen.write

        def record(scr, off, data):
            writes.append((off, bytes(data)))
            return real(scr, off, data)
        try:
            with mock.patch.object(screen.Screen, "write", record), self.pinned(**patches):
                w = self.watcher(tw.FakePad(batches))
                self.assertEqual(w.open(time.time()), "resume")
        finally:
            (self.data / "config.json").unlink()
        self.assertEqual(self.opened, 0)
        page = bytearray(self.page1)
        top = 480 * S
        for off, data in writes[:-1]:
            page[off - top:off - top + len(data)] = data
        self.assertEqual(writes[-1], (top, self.page1))                     # (the restore)
        self.fb.write_bytes(self.page0 + self.page1)
        return bytes(page)

    def pinned(self, statuses=(ST1,), minute_after=None):
        """The clock / battery and the minute, the same in both runs."""
        calls = {"status": 0, "minute": 0}

        def status(*a, **k):
            calls["status"] += 1
            return statuses[min(calls["status"], len(statuses)) - 1]

        def minute():
            calls["minute"] += 1
            return 1 if minute_after is None or calls["minute"] <= minute_after else 2
        from contextlib import ExitStack
        stack = ExitStack()
        stack.enter_context(mock.patch.object(kit, "status_now", status))
        stack.enter_context(mock.patch.object(watcher, "_minute", minute))
        stack.enter_context(mock.patch.object(geom, "CLOSE_S", 0))      # the close sweep (tested on its own): the open menu last
        return stack

    def layer_final(self, batches, **patches):
        """The layer's picture as it was when it went off, and the run's kernel log."""
        seen = []
        k = Kernel(seen)
        with mock.patch.object(screen, "Screen", side_effect=AssertionError("fb0 touched")), self.pinned(**patches):
            w = self.watcher(tw.FakePad(batches), k=k)
            self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)        # the game's pages: never read or written
        self.assertTrue(k.all_back(), k.log)
        return seen[-1], k

    def test_the_order_and_today_s_look(self):
        self.prepare()
        keys = [[(pad.DOWN, 1), (pad.DOWN, 0)]] + [[]] * 4 + [[(pad.B, 1)]]
        want = self.fb0_final(keys)
        pic, k = self.layer_final(keys)
        self.assertLessEqual(worst(composite(pic, self.page1), want), TOLERANCE)
        log = k.log
        kills = [i for i, e in enumerate(log) if e[0] == "kill"]
        stops = [i for i in kills if log[i][2] == procs.SIGSTOP]
        conts = [i for i in kills if log[i][2] == procs.SIGCONT]
        on = log.index(("SET", 1))
        off = len(log) - 1 - log[::-1].index(("SET", 0))
        self.assertEqual([log[i][1] for i in stops], [10, 11])
        self.assertLess(max(stops), log.index(("alloc",)))                    # frozen, then the buffer
        self.assertLess(log.index(("alloc",)), on)
        self.assertEqual(log.count(("SET", 1)), 1)                           # one SET on; the rows change in the mmap
        self.assertLess(on, off)
        self.assertLess(off, log.index(("free",)))                           # off, then freed ...
        self.assertLess(log.index(("devices closed",)), log.index(("release",)))     # ... the pad given back ...
        self.assertLess(log.index(("release",)), min(conts))                 # ... and only then the game runs
        self.assertEqual([log[i][1] for i in conts], [11, 10])
        self.assertFalse(self.fails.exists())

    def test_its_own_pictures_only_with_the_test_folder(self):
        """shots.py: with "ingame-shots" in the data folder each page the menu shows is kept as a PNG, the last one = the layer; without
        it the module isn't even imported."""
        self.prepare()
        keys = [[(pad.R1, 1), (pad.R1, 0)], [], [(pad.R1, 1), (pad.R1, 0)], [], [(pad.B, 1)]]
        sys.modules.pop("cartshelf.ingame.shots", None)
        self.layer_final(keys)
        self.assertNotIn("cartshelf.ingame.shots", sys.modules)
        folder = self.data / "ingame-shots"
        folder.mkdir()
        pic, _ = self.layer_final(keys)
        names = sorted(p.name for p in folder.iterdir())
        self.assertEqual((names[0], names[-1][3:]), ("01-menu.png", "controls.png"))
        self.assertTrue(any(n[3:] == "achievements.png" for n in names), names)
        got = pygame.image.load(str(folder / names[-1]))
        self.assertEqual(pygame.image.tobytes(got, "RGB"), pygame.image.tobytes(pygame.image.frombuffer(bytes(pic), (W, H), "BGRA"), "RGB"))
        from cartshelf.ingame import shots
        with mock.patch.object(shots, "MOST", len(names)):                       # (a forgotten switch never fills the card)
            self.layer_final(keys)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), names)

    PORT = {20: (1, 5, tw.LAUNCHER + ["-system", "ports", "-rom", "/r/A Port.sh"]), 21: (20, 6, ["/bin/bash", "/r/A Port.sh"]),
            22: (21, 7, ["./game"])}

    def quit(self, batches, fails=False):
        """Quit for a port: what the layer said while the game was being closed. The launcher's end is noted in the kernel's log."""
        self.prepare()
        seen, views = [], []

        def close_port(t, tree, **kw):
            seen.append((self.k.all_back(), len(self.k.log)))
            self.k.log.append(("closing",))
            if fails:
                raise OSError("no")
            import shutil
            shutil.rmtree(self.proc)
        real = kit.compose

        def compose(base, stride, view, *a, **k):
            views.append(view)
            return real(base, stride, view, *a, **k)
        with mock.patch.object(procs, "close_port", close_port), mock.patch.object(kit, "compose", compose), self.pinned():
            w = self.watcher(tw.FakePad(batches), tree=self.PORT)
            if fails:
                with self.assertRaises(OSError):
                    w.open(time.time())
            else:
                self.assertEqual(w.open(time.time()), "quit")
        self.assertIsNone(w.closing)
        return seen, views

    def test_a_quit_says_closing_until_the_game_is_gone(self):
        """2026-12-28: a port's launcher gets time for its clean-up, so the menu stays up and says so from the press on."""
        for name, keys in (("the row", [[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]]),
                           ("MENU + START from another tab", [[(pad.R1, 1), (pad.R1, 0)], [], [(pad.MENU, 1), (pad.START, 1)]])):
            with self.subTest(name):
                seen, views = self.quit(keys)
                self.assertEqual([b for b, _ in seen], [False])                  # still on the screen when the closing starts
                last = views[-1]
                self.assertEqual((last["closing"], last["tab"], last["rows"][last["sel"]]["key"]), (True, geom.TAB_MENU, "quit"))
                self.assertEqual(last["rows"][last["sel"]]["right"], menu_mod.CLOSING)
                self.assertGreater(self.k.log.index(("SET", 0)), self.k.log.index(("closing",)))
                self.assertTrue(self.k.all_back(), self.k.log)                   # and off, freed, once it is gone
                conts = [i for i, e in enumerate(self.k.log) if e[0] == "kill" and e[2] == procs.SIGCONT]
                self.assertLess(max(conts), self.k.log.index(("closing",)))      # the game runs again: it can act on TERM

    def test_the_layer_goes_off_when_the_closing_fails(self):
        self.quit([[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]], fails=True)
        self.assertTrue(self.k.all_back(), self.k.log)

    def test_a_quit_on_fb0_says_closing_too(self):
        (self.data / "config.json").write_text(json.dumps({"ingame_layer": False}))
        self.quit([[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]])
        self.assertEqual(self.opened, 0)
        self.assertNotEqual(self.fb.read_bytes(), self.page0 + self.page1)       # the menu stays; the game's old picture isn't put back

    def test_themed_with_the_sweep_and_a_new_minute(self):
        self.prepare("themed")
        keys = [[]] * 8 + [[(pad.B, 1)]]
        pin = {"statuses": (ST1, ST2), "minute_after": 3}
        want = self.fb0_final(keys, **pin)
        pic, k = self.layer_final(keys, **pin)
        self.assertLessEqual(worst(composite(pic, self.page1), want), TOLERANCE)
        self.assertEqual(k.log.count(("SET", 1)), 1)                         # on with the first sweep frame, once
        cx, cy, cw, ch = kit.status_rect(S)
        self.assertNotEqual(want[cy * S + cx * 4:(cy + ch) * S], self.page1[cy * S + cx * 4:(cy + ch) * S])

    def test_a_refused_layer_means_fb0_for_that_opening_then_for_the_boot(self):
        self.prepare()
        for n in (1, 2):
            with self.subTest(opening=n):
                k = Kernel(fail="set_on")
                with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
                    w = self.watcher(tw.FakePad([[(pad.B, 1)]]), k=k)
                    self.assertEqual(w.open(time.time()), "resume")
                self.assertIn(f"fb0 for this opening ({n} failure", "\n".join(logs.output))
                self.assertTrue(k.all_back(), k.log)
                self.assertEqual(self.fails.read_text().strip(), str(n))
                self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)     # fb0 drew it and put the page back
                self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)
                self.assertFalse(w.pad.grabbed)
                self.sent.clear()
        before = self.opened
        writes = []
        real = screen.Screen.write
        with mock.patch.object(screen.Screen, "write", lambda scr, off, data: (writes.append(off), real(scr, off, data))):
            w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
            self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.opened, before)                                 # not even tried: fb0 until the next start
        self.assertTrue(writes)

    def test_no_cma_memory_left_means_fb0_and_cmafree_is_logged(self):
        """G2 (2026-12-04): under RetroArch CmaFree was ~2 MB. An ION ALLOC the kernel refuses: nothing taken, that opening on fb0,
        CmaFree in the log line; a working opening logs CmaFree too."""
        self.prepare()
        (self.tmp / "meminfo").write_text("MemTotal: 973000 kB\nMemAvailable:   340000 kB\nCmaFree:        2320 kB\n")
        k = Kernel(fail="alloc")
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            w = self.watcher(tw.FakePad([[(pad.B, 1)]]), k=k)
            self.assertEqual(w.open(time.time()), "resume")
        text = "\n".join(logs.output)
        self.assertIn("fb0 for this opening (CmaFree 2320 kB)", text)
        self.assertFalse(self.fails.exists())                       # (never one of the two refusals that switch the layer off till power-on)
        self.assertNotIn("(hardware layer", text)
        self.assertTrue(k.all_back(), k.log)
        self.assertNotIn(("SET", 1), k.log)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)
        self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)
        self.sent.clear()
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
            self.assertEqual(w.open(time.time()), "resume")
        self.assertIn("(hardware layer; CmaFree 2320 kB)", "\n".join(logs.output))
        self.assertEqual(watcher.cma_kb(str(self.tmp / "none")), "CmaFree ?")

    def test_a_layer_that_cannot_open_and_one_that_breaks(self):
        self.prepare()
        w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
        w.layer_open = lambda: (_ for _ in ()).throw(layer.LayerError(16, "ch0 lyr0 is on"))
        with self.assertLogs("cartshelf.ingame", "WARNING"):
            self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.fails.read_text().strip(), "1")
        self.sent.clear()

        with mock.patch.object(kit, "status_alpha", side_effect=ValueError("a drawing bug")), \
                self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
            self.assertEqual(w.open(time.time()), "resume")                   # fb0 drew this opening
        self.assertIn("a drawing bug: fb0 for this opening (2 failure", "\n".join(logs.output))
        self.assertTrue(self.k.all_back())
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)
        self.fails.write_text("1\n")
        self.sent.clear()

        class Broken(tw.FakePad):
            def events(self):
                raise RuntimeError("the pad broke")
        w = self.watcher(Broken([[(pad.A, 1)]]))
        with self.assertRaises(RuntimeError):
            w.open(time.time())
        self.assertTrue(self.k.all_back(), self.k.log)
        log = self.k.log
        self.assertLess(log.index(("free",)), [i for i, e in enumerate(log) if e[:1] == ("kill",) and e[2] == procs.SIGCONT][0])
        self.assertFalse(w.pad.grabbed)
        self.assertEqual(self.fails.read_text().strip(), "1")                   # (not a layer failure)

    def test_the_hidden_setting_and_no_display_engine(self):
        self.prepare()
        (self.data / "config.json").write_text('{"ingame_menu": true, "ingame_layer": false}')
        w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
        self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.opened, 0)
        self.assertTrue(watcher.config_true(self.data, "ingame_menu"))
        self.assertFalse(watcher.config_true(self.data, watcher.LAYER_KEY))
        self.assertTrue(watcher.config_true(self.tmp / "nowhere", watcher.LAYER_KEY))
        if not os.path.exists("/dev/disp"):
            plain = tw.Base.watcher(self, tw.FakePad())
            (self.data / "config.json").unlink()
            self.assertIsNone(plain._layer())                                 # (a PC: no display engine, fb0, no error)
            self.assertFalse(self.fails.exists())

    def test_a_suspend_from_outside_with_the_menu_on_the_layer(self):
        self.prepare()
        self.suspending(False)

        class Late(tw.FakePad):
            def __init__(self, fire):
                super().__init__([[] for _ in range(40)])
                self.n, self.fire = 0, fire

            def wait(self, timeout):
                self.n += 1
                if self.n == 4:
                    self.fire()
                return super().wait(timeout)
        p = Late(self.suspending)
        w = self.watcher(p)
        self.assertEqual(w.open(time.time()), "resume")
        self.assertTrue(self.k.all_back())
        self.assertLess(p.n, 12)
        self.assertEqual(self.ran, [])

    def test_sleep_runs_after_the_layer_is_gone_and_the_game_runs(self):
        self.prepare()
        with mock.patch.object(menu_mod, "SLEEP", True), mock.patch.object(watcher, "SLEEP_SETTLE_S", 0):
            w = self.watcher(tw.FakePad([[(pad.UP, 1)], [(pad.UP, 1)], [(pad.UP, 1)], [(pad.A, 1)]]))   # (past RetroArch menu)
            w._run = lambda cmd: self.k.log.append(("run", tuple(cmd)))
            self.assertEqual(w.open(time.time()), "sleep")
        log = self.k.log
        run = log.index(("run", tuple(watcher.SLEEP_CMD)))
        self.assertLess(log.index(("free",)), run)
        self.assertLess(max(i for i, e in enumerate(log) if e[:1] == ("kill",) and e[2] == procs.SIGCONT), run)
        self.assertTrue(self.k.all_back())

    def test_reveal_layer_is_timed_by_the_clock_and_shows_once(self):
        self.prepare("themed")
        pieces, _ = kit.load_kit(kit.folder(self.data) / kit.BASE)
        ticks = iter([0.0] + [geom.REVEAL_S * f for f in (0.0, 0.2, 0.5, 0.9, 1.0)])
        lay = FakeLay()
        w = self.watcher(tw.FakePad())
        firsts = []
        n = w.reveal_layer(lay, bytes(S * H), pieces, INFO, clock=lambda: next(ticks), first=lambda: firsts.append(lay.on))
        # frames at 0, 0.2, 0.5 of the time; at 0.9 the last frame took 0.4 of it, so one more would end past REVEAL_S: not started
        self.assertEqual((n, lay.writes, lay.shows, firsts), (3, 3, 1, [True]))
        quick = iter([0.0] + [geom.REVEAL_S * f / 10 for f in range(11)])          # short frames: every one up to the end
        lay = FakeLay()
        self.assertEqual(w.reveal_layer(lay, bytes(S * H), pieces, INFO, clock=lambda: next(quick)), 10)

    def test_close_layer_runs_the_sweep_backwards_within_close_s(self):
        """The close (owner 2026-12-18: "make sure it is quick still"): the open's frames backwards, never past CLOSE_S."""
        self.prepare("themed")
        pieces, _ = kit.load_kit(kit.folder(self.data) / kit.BASE)
        w = self.watcher(tw.FakePad())
        ticks = iter([0.0] + [geom.CLOSE_S * f for f in (0.0, 0.2, 0.5, 0.9, 1.0)])
        parts = []
        real = kit.Sweep.frame
        with mock.patch.object(kit.Sweep, "frame", lambda self_, part: parts.append(part) or real(self_, part)):
            n = w.conceal_layer(FakeLay(), bytes(S * H), pieces, INFO, clock=lambda: next(ticks))
        self.assertEqual(n, 3)                                   # as reveal_layer: no frame that would end past CLOSE_S
        self.assertEqual(parts, sorted(parts, reverse=True))     # the edge goes back left
        self.assertEqual(parts[0], 1.0)
        with mock.patch.object(geom, "CLOSE_S", 0):
            self.assertEqual(w.conceal_layer(FakeLay(), bytes(S * H), pieces, INFO), 0)

    def test_the_close_sweeps_on_the_layer_before_it_goes_off(self):
        self.prepare("themed")
        seen = []
        k = Kernel(seen)
        with mock.patch.object(screen, "Screen", side_effect=AssertionError("fb0 touched")), self.pinned(), \
                mock.patch.object(geom, "CLOSE_S", 0.3):
            with self.assertLogs("cartshelf.ingame", "INFO") as logs:
                self.assertEqual(self.watcher(tw.FakePad([[]] * 4 + [[(pad.B, 1)]]), k=k).open(time.time()), "resume")
        line = next(x for x in logs.output if "close (" in x)
        self.assertIn("hardware layer", line)
        self.assertNotIn("close (0 frames)", line)
        self.assertTrue(k.all_back(), k.log)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def opening(self, look, hidden=False, again=False):
        """One themed / plain opening (B after a moment), each after the tap wait's prefetch; with `again` a second opening of
        the same game by the same watcher. (the layer's last picture or None, the last timing line, its w.timings, w)."""
        self.prepare(look)
        if hidden:
            (self.data / "config.json").write_text(json.dumps({"ingame_layer": False}))
        seen, opened0 = [], self.opened
        k = Kernel(seen)
        made = []
        real_static = kit.layer_static
        try:
            with self.pinned(), self.assertLogs("cartshelf.ingame", "INFO") as logs, \
                    mock.patch.object(kit, "layer_static", lambda *a: made.append(1) or real_static(*a)):
                w = self.watcher(tw.FakePad([[]] * 3 + [[(pad.B, 1)]]), k=k)
                for n in range(2 if again else 1):
                    if n:
                        seen.clear()
                        w.timings.clear()
                        w.pad = tw.FakePad([[]] * 3 + [[(pad.B, 1)]])
                    w.prefetch()
                    self.assertEqual(len(w.prefetched), 4)                     # (B: the tap wait only reads; + its own ms, D)
                    self.assertIsInstance(w.prefetched[3], float)
                    self.assertEqual(made, [1] if n and not hidden else [])    # nothing made in the tap wait
                    self.assertEqual(w.open(time.time()), "resume")
        finally:
            if hidden:
                (self.data / "config.json").unlink()
        self.assertEqual(made, [] if hidden else [1])                          # once per game, on the layer only
        line = [ln for ln in logs.output if "timing: decided" in ln][-1]
        if hidden:
            self.assertEqual(self.opened, opened0)                            # fb0: the layer never opened
            self.assertNotIn(("alloc",), k.log)
            self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)    # and the game's page put back
            self.assertIsNone(w.still)                                         # (and nothing kept)
        else:
            self.assertTrue(k.all_back(), k.log)
        return (seen[-1] if seen else None), line, dict(w.timings), w

    def test_the_still_part_is_made_after_the_freeze_and_kept_for_the_game_s_next_opening(self):
        """Manager 2026-12-04 (G3c: made in the tap wait, the still part held up the tap's decision to 235-280 ms): B, the tap wait
        only reads, the still part is made after the freeze; A, it is kept (kit.keep) for the same game's next opening, which
        then makes the same last picture. The timing line splits "picture" (C): still part made / kept, menu, corner, alpha.
        "first pixel" is the first sweep frame, "full menu" the settled one, on the layer and on fb0 alike."""
        for look in ("themed", "plain"):
            with self.subTest(look=look):
                first, line1, _, _ = self.opening(look)
                second, line, timings, w = self.opening(look, again=True)
                self.assertEqual(second, first)
                self.assertIn("picture: still part made ", line1)
                self.assertNotIn("kept", line1)
                self.assertIn("layer open ", line)
                self.assertIn("picture (still part kept) ", line)
                for part in ("picture: still part kept ", "picture: menu ", "picture: corner ", "picture: alpha "):
                    self.assertIn(part, line)
                self.assertIn("gates+kit (prefetched) ", line)
                self.assertNotIn("prefetched", line.split("gates+kit (prefetched)", 1)[1])
                self.assertIsNotNone(w.still)
                self.assertEqual(list(timings), ["first pixel", "full menu"])
                if look == "themed":
                    self.assertIn("reveal (", line)
                    self.assertGreater(timings["full menu"] - timings["first pixel"], 1000 * geom.REVEAL_S / 2)
                else:
                    self.assertLess(timings["full menu"] - timings["first pixel"], 1000 * geom.REVEAL_S / 2)
        _, line, timings, _ = self.opening("themed", hidden=True, again=True)     # fb0: nothing made or kept for the layer
        self.assertNotIn("layer open", line)
        self.assertIn("reveal (", line)
        self.assertGreater(timings["full menu"] - timings["first pixel"], 1000 * geom.REVEAL_S / 2)

    def test_a_lean_opening_on_the_layer_keeps_no_still_part(self):
        """A big port 2026-12-07: an opening that got through the memory gate only with zram counted makes its still part for itself
        and keeps nothing (1.8 MB less held while the game plays); the next one with memory to spare keeps it again."""
        self.prepare()
        (self.tmp / "meminfo").write_text("MemAvailable:   70656 kB\n")
        (self.tmp / "swaps").write_text(tw.SWAPS_HEAD + tw.zram(768, 0))
        w = self.watcher(tw.FakePad([[(pad.B, 1)]]))
        w.still = ("an older opening's", {"geo": "kept"})
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(w.open(time.time()), "resume")
        text = "\n".join(logs.output)
        self.assertIn("(hardware layer", text)
        self.assertIn("picture: still part made ", text)
        self.assertIsNone(w.still)
        self.assertTrue(self.k.all_back(), self.k.log)
        self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)
        (self.tmp / "meminfo").write_text("MemAvailable:   340000 kB\n")
        w.pad = tw.FakePad([[(pad.B, 1)]])
        self.assertEqual(w.open(time.time()), "resume")
        self.assertFalse(w.lean)
        self.assertIsNotNone(w.still)

    def test_the_timing_line_splits_the_first_opening_s_extra_costs(self):
        """D (manager 2026-12-05, after sc1: a game's first opening is ~180 ms slower than its next ones, ~60 ms of that in "menu
        data" and "layer open"): the timing line also gives the prefetch's own time (part of "decided"), "menu data" in levels,
        saves, rows, freeze and the log line (and whether that line loaded logging), and "layer open" in the layer module's import
        (marked the first) and the layer's own open. Only numbers on the line: the opening itself is unchanged."""
        def ms(line, part):
            bits = [b for b in line.split("timing: ", 1)[1].split(", ") if b.startswith(part + " ") and b.endswith(" ms")]
            self.assertEqual(len(bits), 1, (part, line))
            return float(bits[0][len(part) + 1:-3])

        def parts(line):
            menu = ["menu data: levels", "menu data: saves", "menu data: rows", "menu data: freeze", "menu data: log"]
            layer = ["layer open: import", "layer open: open"]
            for p in ("decided", "prefetch", "gates+kit (prefetched)", "menu data", "layer open", *menu, *layer):
                self.assertGreaterEqual(ms(line, p), 0)
            self.assertLessEqual(abs(sum(ms(line, p) for p in menu) - ms(line, "menu data")), len(menu))   # (each rounded)
            self.assertLessEqual(sum(ms(line, p) for p in layer), ms(line, "layer open") + len(layer))
            order = [b.split(" ", 1)[0] for b in line.split("timing: ", 1)[1].split(", ")]
            self.assertEqual(order[:2], ["decided", "prefetch"])
        _, line, _, _ = self.opening("themed")
        parts(line)
        for flag in ("(logging loaded)", "(first)"):
            self.assertNotIn(flag, line)                       # (both imported long before, here)
        with mock.patch.object(watcher, "_loaded", lambda name: False):      # as on a game's first opening on the SP
            _, line, _, _ = self.opening("plain")
        self.assertIn("menu data: log (logging loaded) ", line)
        self.assertIn("layer open: import (first) ", line)
        line = line.replace("menu data: log (logging loaded)", "menu data: log").replace("layer open: import (first)",
                                                                                         "layer open: import")
        parts(line)
        _, line, _, _ = self.opening("themed", hidden=True)    # fb0: menu data split too, no layer parts
        self.assertIn("menu data: freeze ", line)
        self.assertNotIn("layer open", line)

    def test_a_kept_still_part_belongs_to_one_game_and_its_pieces(self):
        """Another game (another emulatorlauncher, or the same pid started again), or kits CartShelf drew again: made anew, the
        old one let go first. A tap with no game running lets it go too."""
        self.prepare("themed")
        w = self.watcher(tw.FakePad())
        t = procs.table(str(self.proc))
        tree = procs.game_tree(t)
        key = w.still_key(t, tree)
        self.assertIsNotNone(key)
        w.still = (key, {"geo": "kept"})
        self.assertEqual(w._kept_still(w.still_key(t, tree)), {"geo": "kept"})
        again = {**t, tree[0]: (t[tree[0]][0], t[tree[0]][1] + 1, t[tree[0]][2])}           # the same pid, started later
        self.assertNotEqual(w.still_key(again, tree), key)
        self.assertNotEqual(w.still_key({**t, 99: t[tree[0]]}, [99] + tree[1:]), key)       # another launcher
        base = kit.folder(self.data) / kit.BASE
        st = os.stat(base)
        os.utime(base, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))                  # the kits drawn again
        self.assertNotEqual(w.still_key(t, tree), key)
        self.assertIsNone(w._kept_still(w.still_key(t, tree)))
        self.assertIsNone(w.still)                                                           # (let go)
        w.still = (key, {"geo": "kept"})
        self.assertIsNone(w._kept_still(None))
        self.assertIsNone(w.still)
        w.still = (key, {"geo": "kept"})
        empty = self.watcher(tw.FakePad(), tree={})
        empty.still = w.still
        with self.assertLogs("cartshelf.ingame", "INFO"):
            self.assertIsNone(empty.gates())
        self.assertIsNone(empty.still)


class Setting(unittest.TestCase):
    """CartShelf's side: a stray layer off at its start and after a "Stay open" watcher that didn't end cleanly."""

    class Proc:
        def __init__(self, code, hangs=False):
            self.code, self.hangs, self.returncode, self.calls = code, hangs, None, []

        def terminate(self):
            self.calls.append("TERM")

        def kill(self):
            self.calls.append("KILL")
            self.returncode = -9

        def wait(self, timeout=None):
            if self.hangs and "KILL" not in self.calls:
                raise __import__("subprocess").TimeoutExpired("watcher", timeout)
            if self.returncode is None:
                self.returncode = self.code
            return self.returncode

    def test_stop_clears_only_after_an_unclean_end(self):
        from cartshelf.ingame import setting
        for name, proc, want in (("clean", self.Proc(0), 0), ("died", self.Proc(-9), 1), ("hung", self.Proc(0, hangs=True), 1)):
            with self.subTest(name):
                cleared = []
                setting.stop(proc, clear=lambda: cleared.append(1) or True)
                self.assertEqual(len(cleared), want)
                self.assertEqual(proc.calls[0], "TERM")
        setting.stop(None, clear=lambda: self.fail("nothing to stop"))

    def test_clear_layer(self):
        from cartshelf.ingame import setting
        self.assertFalse(setting.clear_layer(disp=os.path.join(os.path.dirname(__file__), "no-such-disp")))   # a PC: nothing
        k = tl.FakeKernel(ours_on=True)
        with self.assertLogs("cartshelf.ingame.layer", "WARNING"):
            self.assertTrue(setting.clear_layer(clear=lambda: layer.clear_stray(k)))
        self.assertFalse(k.on)
        with self.assertLogs("cartshelf.ingame.setting", "WARNING"):
            self.assertFalse(setting.clear_layer(clear=lambda: (_ for _ in ()).throw(OSError(19, "no display engine"))))


class Kernel(tl.FakeKernel):
    """The fake display engine; `seen` gets a copy of the picture each time the layer goes off."""

    def __init__(self, seen=None, **kw):
        super().__init__(**kw)
        self.seen = seen if seen is not None else []

    def disp(self, cmd, cfg):
        if cmd == layer.SET2 and not layer.fields(cfg)["enable"] and self.on:
            fd = next(iter(self.fds), None)
            if fd is not None:
                self.seen.append(bytes(self.buffers[fd][:S * H]))
        return super().disp(cmd, cfg)


if __name__ == "__main__":
    unittest.main()
