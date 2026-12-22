"""Start-up frames split into small pieces (SP 4 sampled stacks, 2026-12-19). The same pictures and the same result, only spread:
- a pad reopen closes the old event devices on a thread (an evdev close was 50-110 ms of the first moving frame);
- one console's bottom bar is warmed in pieces, one per still frame (bars.warm_steps; it was 145-270 ms in one frame);
- the shelves without a system (Recently Played, New Games, All Games...) have their drawings made before the Systems page shows
  them (190-230 ms in the first Systems-page frame);
- the background rescan's result is swapped in a piece per update (160-190 ms in one update)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf import bars  # noqa: E402
from cartshelf import real_buttons as rb  # noqa: E402
from test_stuck_buttons import FakeEvdev, FakeJoy  # noqa: E402


def pixels(s):
    return pygame.image.tobytes(s, "RGBA")


class PadReopen(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
            f.write('N: Name="Anbernic RG34XX-SP Controller"\nH: Handlers=event1 js0\n\n')
        self.devices = f.name
        self.addCleanup(os.unlink, self.devices)

    def test_a_reopen_hands_the_old_devices_to_a_closer_and_opens_new_ones(self):
        later = []
        r = rb.RealPads(devices=self.devices, opener=lambda p, f: -1, ioctl=FakeEvdev(), close_later=later.append)
        joy = FakeJoy()
        r.open([joy])
        first = r.pads[0][1]
        self.assertEqual(later, [])                       # nothing open before: nothing to close
        with mock.patch.object(rb.Device, "close", side_effect=AssertionError("closed on the main thread")):
            r.open([joy])
        self.assertEqual(later, [first])                  # the old ones, for the thread
        self.assertIsNot(r.pads[0][1], first)
        self.assertEqual(r.pads[0][2], "bah")             # the new ones read as before
        self.assertEqual(r.down(), set())

    def test_the_thread_closes_them(self):
        closed, done = [], threading.Event()

        class Dev:
            def __init__(self, n):
                self.n = n

            def close(self):
                closed.append(self.n)
                if len(closed) == 2:
                    done.set()
        rb.close_on_thread([Dev(1), Dev(2)])
        self.assertTrue(done.wait(5))
        self.assertEqual(closed, [1, 2])

    def test_close_itself_still_closes_at_once(self):
        r = rb.RealPads(devices=self.devices, opener=lambda p, f: -1, ioctl=FakeEvdev(),
                        close_later=lambda d: self.fail("close() must not wait"))
        r.open([FakeJoy()])
        r.close()
        self.assertEqual(r.pads, [])


def theme(**systems):
    return SimpleNamespace(bar_style="system", console_systems=systems)


class BarPieces(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.clear()

    def tearDown(self):
        self.clear()

    def clear(self):
        bars._console_bars.clear()
        bars._bases.clear()
        bars._inks.clear()

    def check(self, th, sid):
        whole = bars.bar_layers(th, sid)
        want = {k: pixels(whole[k]) for k in ("back", "front", "plugged")}
        text = (whole["text"], whole.get("battery"))
        self.clear()
        steps = bars.warm_steps(None, th, 720, sid)
        self.assertGreater(len(steps), 2)
        steps[0]()
        self.assertEqual(bars._bases, {})                 # piece 1: only which bar and its opening
        steps[1]()
        self.assertEqual(len(bars._bases), 1)             # piece 2: the plastic
        self.assertEqual(bars._console_bars, {})
        for step in steps[2:]:
            step()
        got = bars.bar_layers(th, sid)
        self.assertEqual({k: pixels(got[k]) for k in want}, want)
        self.assertEqual((got["text"], got.get("battery")), text)
        return steps

    def test_the_pieces_make_the_same_bar(self):
        for sid in ("gba", "n64", "psx", "snes"):
            with self.subTest(sid=sid):
                self.clear()
                self.check(theme(), sid)

    def test_a_chosen_colour_its_ink_on_its_own_piece(self):
        th = theme(gba={"colour": "#b92a30", "finish": "solid"})
        self.clear()
        steps = bars.warm_steps(None, th, 720, "gba")
        steps[0]()
        steps[1]()
        self.assertEqual(bars._inks, {})
        steps[2]()
        self.assertEqual(len(bars._inks), 1)
        self.clear()
        self.check(th, "gba")

    def test_a_drawn_bar_style_has_nothing_to_build_but_the_last_piece(self):
        th = SimpleNamespace(bar_style="charcoal", console_systems={})
        steps = bars.warm_steps(None, th, 720, "gba")
        for step in steps[:-1]:
            step()
        self.assertEqual(bars._bases, {})
        with mock.patch.object(bars, "warm_up") as warm:
            steps[-1]()
        warm.assert_called_once_with(None, th, 720, ["gba"])


class AppPieces(unittest.TestCase):
    """The app's side: special shelves' drawings and the quiet rescan's swap."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.roms = Path(self.tmp.name) / "roms"
        self.data = Path(self.tmp.name) / "data"
        (self.roms / "gb").mkdir(parents=True)
        for n in ("Bravo", "Delta"):
            (self.roms / "gb" / f"{n}.gb").write_bytes(b"x")
        (self.roms / "nes").mkdir()
        (self.roms / "nes" / "Echo.nes").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()

    def app(self, quick=True, **more):
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        cfg.animations = False
        cfg.quick_start = quick
        cfg.all_games_shelf = True
        for k, v in more.items():
            setattr(cfg, k, v)
        return App(cfg, headless=True)

    def done(self, app):
        end = time.monotonic() + 5
        while app._quiet is not None and not app._quiet["done"] and time.monotonic() < end:
            time.sleep(0.01)

    def test_the_systems_page_warm_up_makes_every_shelfs_picture(self):
        app = self.app(quick=False)
        app.mode = "home"
        app.renderer.consoles.base.clear()
        app.renderer.warm_up(app)
        ids = {s.id for s in app.shelves}
        self.assertIn("all", ids)
        self.assertLessEqual(ids, set(app.renderer.consoles.base))      # "all" too (no system)

    def test_on_a_shelf_one_picture_a_piece(self):
        app = self.app(quick=False)
        app.enter_shelf([s.id for s in app.shelves].index("gb"))
        app.renderer.consoles.base.clear()
        later = []
        app.renderer.warm_up(app, later=later)
        self.assertNotIn("all", app.renderer.consoles.base)
        n = len(later)
        for job in later:
            job()
        self.assertGreaterEqual(n, len(app.shelves))
        self.assertLessEqual({s.id for s in app.shelves}, set(app.renderer.consoles.base))

    def test_the_systems_pages_first_visit_has_its_words_and_stand_ins(self):
        """SP 6 0.9.18 t2 (2026-12-22): 260 ms in its first moving frame, 46-80 ms more for a stand-in at the first rest."""
        from cartshelf import art
        app = self.app(quick=False)
        app.enter_shelf([s.id for s in app.shelves].index("gb"))
        app.renderer.art.placeholders.clear()
        art._texts.clear()
        later = []
        app.renderer.warm_up(app, later=later)
        app.render()                                                    # (the shelf's own words: the first frame)
        place = (app.mode, app.home_i, app.shelf_i)
        while later:
            later.pop(0)()
        self.assertEqual((app.mode, app.home_i, app.shelf_i), place)
        self.assertLessEqual({"gb", "nes"}, set(app.renderer.art.placeholders))
        kept = set(art._texts)
        app.mode = "home"
        for i in range(len(app.shelves)):
            app.home_i, app.home_cam = i, float(i)
            app.render()
        clock = time.strftime("%H:%M")
        self.assertEqual([k for k in set(art._texts) - kept if clock not in map(str, k)], [])

    def test_a_stand_in_made_ahead_is_in_the_prefetch_time(self):
        app = self.app(quick=False)
        app.mode, app.home_cam, app.renderer.prefetch_ms = "home", float(app.home_i), 0.0
        app.renderer.art.placeholders.clear()
        app.renderer.prefetch(app)
        self.assertTrue(app.renderer.art.placeholders)
        self.assertGreater(app.renderer.prefetch_ms, 0.0)

    def test_the_rescan_result_comes_in_pieces_with_the_same_end(self):
        self.app()
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")
        app = self.app()
        self.assertEqual(len(app.library["gb"]), 2)
        self.done(app)
        app.renderer.consoles.base.clear()
        with mock.patch.object(app, "build_shelves", wraps=app.build_shelves) as build:
            app._finish_quiet_scan()
            self.assertEqual(len(app.library["gb"]), 3)        # the library at once
            build.assert_not_called()                          # the shelves later
            n = 0
            while app._quiet_steps and n < 20:
                app._finish_quiet_scan()
                n += 1
            build.assert_called_once()
        self.assertGreaterEqual(n, 3)
        self.assertIn("all", app.renderer.consoles.base)        # its drawing made on a piece of its own, before the shelves
        gb = next(s for s in app.shelves if s.id == "gb")
        self.assertEqual([g.title for g in gb.games], ["Alpha", "Bravo", "Delta"])

    def test_a_menu_pauses_the_pieces(self):
        self.app()
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")
        app = self.app()
        self.done(app)
        app._finish_quiet_scan()
        left = len(app._quiet_steps)
        self.assertGreater(left, 0)
        app.open_menu()
        app._finish_quiet_scan()
        self.assertEqual(len(app._quiet_steps), left)
        app.menu = None
        app._finish_quiet_scan()
        self.assertEqual(len(app._quiet_steps), left - 1)

    def test_a_library_replaced_meanwhile_drops_the_rest(self):
        self.app()
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")
        app = self.app()
        self.done(app)
        app._finish_quiet_scan()
        app.library = dict(app.library)                        # a full rescan's own library
        with mock.patch.object(app, "build_shelves") as build:
            app._finish_quiet_scan()
        build.assert_not_called()
        self.assertEqual(app._quiet_steps, [])

    def test_a_long_chore_is_named_in_the_log(self):
        """SP 6 2026-12-22: 181-258 ms updates that no log line explained."""
        app = self.app()
        with self.assertLogs("cartshelf.app", "INFO") as logs:
            app._timed("the test's chore", lambda: __import__("time").sleep(0.06))
            app._timed("a short one", lambda: None)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("main thread: the test's chore took ", logs.output[0])

    def test_the_art_download_is_imported_ahead(self):
        """Download art by itself starts on a frame 20 s after the start: importing it there held that frame."""
        from cartshelf.app import START_IMPORTS
        self.assertLessEqual({"port_origins", "scraper"}, set(START_IMPORTS))


if __name__ == "__main__":
    unittest.main()


class Round2(unittest.TestCase):
    """SP 4 round 2 (2026-12-19): a quiet rescan that finds nothing, carts.json read once, the battery read off the frame,
    the first frame's fonts / bottom line / stand-ins made in the warm-up."""

    def test_a_game_in_a_picked_shape_is_not_a_change(self):
        from cartshelf import library_cache
        from cartshelf.library import Game
        from cartshelf.systems import BY_ID
        own = (("box", Path("/l/box.png")), ("label", Path("/l/label.png")))

        def game():
            return Game(BY_ID["ports"], Path("/r/x.sh"), "X", Path("/l/box.png"), "ports:x.sh", "box", own)
        shown, fresh = game(), game()
        d = shown.__dict__                       # what shapes._pictures_for leaves on a shaped game
        d["_choices0"], d["_label0"] = tuple(shown.choices), (shown.label_kind, shown.label)
        shown.choices = (own[1], own[0])
        shown.label_kind, shown.label = own[1]
        shown.__dict__["_title0"], shown.title = "X", "My X"      # and a name of the user's
        self.assertEqual(library_cache.signature({"ports": [shown]}), library_cache.signature({"ports": [fresh]}))
        fresh.year = 1999                                          # a real change still is one
        self.assertNotEqual(library_cache.signature({"ports": [shown]}), library_cache.signature({"ports": [fresh]}))

    def test_carts_json_is_read_once_until_the_folders_change(self):
        from cartshelf import art
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "carts.json").write_text('{"gb": {"label": [1, 2, 3, 4]}}', encoding="utf-8")
            was = list(art._cart_dirs)
            self.addCleanup(art.set_cart_dirs, was)
            art.set_cart_dirs([folder])
            real, reads = Path.read_text, []

            def counted(self, *a, **k):
                reads.append(self)
                return real(self, *a, **k)
            with mock.patch.object(Path, "read_text", counted):
                for _ in range(3):
                    self.assertEqual(art.cart_spec(folder, "gb")["label"], [1, 2, 3, 4])
            self.assertEqual(len(reads), 1)
            (folder / "carts.json").write_text('{"gb": {"label": [5, 6, 7, 8]}}', encoding="utf-8")
            art.set_cart_dirs([folder])                              # new folders: read again
            art.warm_specs().join(5)
            with mock.patch.object(Path, "read_text", side_effect=AssertionError("read on the main thread")):
                self.assertEqual(art.cart_spec(folder, "gb")["label"], [5, 6, 7, 8])

    def test_the_battery_after_the_first_read_is_read_on_a_thread(self):
        from cartshelf import ui
        r = ui.Renderer.__new__(ui.Renderer)
        r.cfg, r._battery = SimpleNamespace(profile="rg34xx-sp"), (0.0, (None, False))
        with mock.patch.object(ui, "_battery", return_value=(80, False)):
            self.assertEqual(r.battery(), 80)                        # the first: at once (the warm-up's)
        gate, read = threading.Event(), threading.Event()

        def slow():
            read.set()
            gate.wait(5)
            return (60, True)
        r._battery = (ui._since_boot() - 31, r._battery[1])
        with mock.patch.object(ui, "_battery", side_effect=slow):
            self.assertEqual(r.battery(), 80)                        # the last level while it reads
            self.assertTrue(read.wait(5))
            self.assertEqual(r.battery(), 80)                        # (no second read meanwhile)
            gate.set()
            end = time.monotonic() + 5
            while r.battery() != 60 and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(r.battery(), 60)
        self.assertTrue(r.charging())

    def test_a_sleep_counts_toward_the_30_s_so_a_wake_reads_the_battery_again(self):
        """SP 1 2026-12-20: slept 16 h at 41 %, woke showing 41 % while the LED was red; time.monotonic() stops in a suspend."""
        from cartshelf import ui
        r = ui.Renderer.__new__(ui.Renderer)
        r.cfg, r._battery = SimpleNamespace(profile="rg34xx-sp"), (0.0, (None, False))
        clock = [1000.0]
        with mock.patch.object(ui, "_since_boot", side_effect=lambda: clock[0]), \
                mock.patch.object(time, "monotonic", return_value=1000.0):       # the clock that stops in a sleep
            with mock.patch.object(ui, "_battery", return_value=(41, False)):
                self.assertEqual(r.battery(), 41)
            clock[0] += 57599                                               # 16 h asleep
            with mock.patch.object(ui, "_battery", return_value=(0, False)):
                r.battery()                                                 # the wake's first frame starts a read
                end = 50
                while r.battery() != 0 and end:
                    threading.Event().wait(0.01)
                    end -= 1
        self.assertEqual(r.battery(), 0)

    def test_since_boot_counts_sleep_on_linux(self):
        from cartshelf import ui
        if hasattr(time, "CLOCK_BOOTTIME"):
            self.assertAlmostEqual(ui._since_boot(), time.clock_gettime(time.CLOCK_BOOTTIME), delta=1)
        else:
            self.assertIsInstance(ui._since_boot(), float)


class FirstFrame(AppPieces):
    def test_the_warm_up_makes_the_first_frames_fonts_and_stand_ins(self):
        from cartshelf import art
        from cartshelf.scale import px as P
        app = self.app(quick=False)
        app.enter_shelf([s.id for s in app.shelves].index("gb"))
        art._fonts.clear()
        app.renderer.art.placeholders.clear()
        app.renderer.warm_up(app, later=[])
        for size in app.renderer.FIRST_SIZES:
            self.assertIn(max(6, int(round(P(size) * art.TEXT_SCALE[0]))), art._fonts)
        self.assertIn("gb", app.renderer.art.placeholders)          # this shelf's stand-in cart
        self.assertNotIn("nes", app.renderer.art.placeholders)      # (another shelf's: later, as before)


class Round3(AppPieces):
    """SP 4 round 3 (2026-12-19): the start's quiet rescan waits for the first frame + QUIET_AFTER_S; the start-up imports wait
    START_IMPORTS_AFTER_S; (self_update's what's new / ok marks on a thread: test_self_update)."""

    def screen_app(self):
        from cartshelf import app as app_mod
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        cfg.quick_start = True
        with mock.patch.object(app_mod, "on_device", return_value=False):
            a = app_mod.App(cfg, headless=False)
        self.addCleanup(lambda: a.renderer.art.stop(10.0))
        return a

    def test_the_quiet_rescan_waits_for_the_first_frame(self):
        from cartshelf import app as app_mod
        self.app()                                    # the saved library
        pygame.quit()
        began = []
        real = app_mod.scan

        def scan(*a, **k):
            began.append(time.monotonic())
            return real(*a, **k)
        with mock.patch.object(app_mod, "scan", scan), mock.patch.object(app_mod.App, "QUIET_AFTER_S", 0.2):
            app = self.screen_app()
            self.assertIsNotNone(app._quiet)
            time.sleep(0.4)
            self.assertEqual(began, [])               # no frame yet: no rescan
            names = {t.name for t in threading.enumerate()}
            self.assertIn("quiet-rescan-soon", names)   # waiting is no job yet (handoff.busy: a launch still hands over)
            app.opening = None
            shown = time.monotonic()
            app.render()
            end = time.monotonic() + 5
            while not app._quiet["done"] and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(len(began), 1)
        self.assertGreaterEqual(began[0] - shown, 0.19)   # QUIET_AFTER_S after the first frame

    def test_a_headless_start_rescans_at_once(self):
        self.app()
        pygame.quit()
        from cartshelf.app import App
        with mock.patch.object(App, "QUIET_AFTER_S", 60.0):      # (it would never finish in time if it waited)
            app = self.app()
            self.done(app)
        self.assertTrue(app._quiet["done"])

    def test_the_start_imports_wait_first(self):
        from cartshelf import app as app_mod
        order = []
        with mock.patch.object(app_mod.time, "sleep", side_effect=lambda s: order.append(("sleep", s))), \
                mock.patch("importlib.import_module", side_effect=lambda n: order.append(("import", n))), \
                mock.patch.object(app_mod.threading, "Thread") as thread:
            app_mod._start_imports()
            thread.call_args.kwargs["target"]()
        self.assertEqual(order[0], ("sleep", app_mod.START_IMPORTS_AFTER_S))
        self.assertEqual([n for k, n in order[1:]], [f"cartshelf.{m}" for m in app_mod.START_IMPORTS])


class IdleFrames(unittest.TestCase):
    """A still, idle shelf on SP 4 (2026-12-19): no 140-300 ms frames from CartShelf's own warm-up work."""

    def setUp(self):
        pygame.init()

    def test_ink_is_the_same_as_before(self):
        from cartshelf import console_colours as cc
        from cartshelf.battery_icon import GREEN, GREEN_ON_LIGHT

        def lum(rgb):                                   # the old luminance / contrast / ink, word for word
            v = [c / 255 / 12.92 if c / 255 <= 0.03928 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb[:3]]
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

        def con(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)

        def old_ink(layer):
            px = cc.under_text(layer)
            mean = [sum(con(t, p) for p in px) / len(px) for t in (cc.NEAR_BLACK, cc.WHITE)]
            text = cc.NEAR_BLACK if mean[0] >= mean[1] else cc.WHITE
            green = GREEN_ON_LIGHT if text is cc.NEAR_BLACK else GREEN
            return text, (text if sum(con(green, p) for p in px) / len(px) < cc.DULL else None)
        import random
        rnd = random.Random(7)
        for base in ((20, 20, 24), (230, 228, 220), (120, 130, 140), (185, 42, 48), (90, 200, 90), (128, 128, 128)):
            s = pygame.Surface((720, 58))
            s.fill(base)
            for _ in range(400):                          # grain
                d = rnd.randint(-40, 40)
                s.set_at((rnd.randrange(720), rnd.randrange(58)), tuple(max(0, min(255, c + d)) for c in base))
            with self.subTest(base=base):
                self.assertEqual(cc.ink(s), old_ink(s))
        for a, b in (((0, 0, 0), (255, 255, 255)), ((10, 200, 30), (200, 10, 30)), ((5, 5, 5), (5, 5, 5))):
            self.assertEqual(cc.contrast(a, b), con(a, b))
        self.assertEqual(cc.luminance((0.5, 128.0, 255)), lum((0.5, 128.0, 255)))   # (not whole numbers: worked out)

    def test_samba_is_looked_up_ahead_for_a_moment_only(self):
        from cartshelf import samba_switch as sw
        calls = []
        app = SimpleNamespace(device=SimpleNamespace(run=lambda *a: calls.append(a) or "123"))
        self.addCleanup(sw._AHEAD.__setitem__, slice(None), [0.0, None])
        sw.look_ahead(app)
        self.assertEqual(len(calls), 1)
        self.assertTrue(sw.running(app))
        self.assertTrue(sw.running(app))
        self.assertEqual(len(calls), 1)                  # the answer from ahead
        sw._AHEAD[0] -= sw.AHEAD_S + 0.1
        self.assertTrue(sw.running(app))
        self.assertEqual(len(calls), 2)                  # too old: asked again
        sw.look_ahead(app)
        with mock.patch.object(sw, "services", side_effect=RuntimeError("stop here")):
            with self.assertRaises(RuntimeError):
                sw.turn(app, "off")
        self.assertIsNone(sw._AHEAD[1])                   # turning it on or off never uses one from before

    def test_a_preloaded_console_picture_is_the_same_and_used_once(self):
        from cartshelf import consoles
        with tempfile.TemporaryDirectory() as tmp:
            pic = pygame.Surface((300, 200), pygame.SRCALPHA)
            pic.fill((200, 40, 40, 255))
            pygame.draw.circle(pic, (10, 200, 10, 255), (150, 100), 60)
            pygame.image.save(pic, str(Path(tmp) / "gba.png"))
            want = consoles.load_picture("gba", 120, [tmp])
            consoles.preload(["gba"], [tmp]).join(5)
            self.assertIn(str(Path(tmp) / "gba.png"), consoles._PRELOADED)
            with mock.patch.object(pygame.image, "load", side_effect=AssertionError("read on the main thread")):
                got = consoles.load_picture("gba", 120, [tmp])
            self.assertEqual(pixels(got), pixels(want))
            self.assertNotIn(str(Path(tmp) / "gba.png"), consoles._PRELOADED)     # used once
            consoles.preload(["gba"], [tmp]).join(5)
            key = str(Path(tmp) / "gba.png")
            consoles._PRELOADED[key] = (consoles._PRELOADED[key][0] - consoles.PRELOAD_KEEP_S - 1, consoles._PRELOADED[key][1])
            real, loads = pygame.image.load, []
            with mock.patch.object(pygame.image, "load", side_effect=lambda p: loads.append(p) or real(p)):
                consoles.load_picture("gba", 120, [tmp])
            self.assertEqual(len(loads), 1)                # too old: read again

    def test_desk_and_loading_pieces_make_what_warm_made(self):
        from cartshelf import desk_look, loading_look
        desk_look._cache.clear()
        desk_look.warm()
        whole = set(desk_look._cache)
        desk_look._cache.clear()
        steps = desk_look.steps()
        self.assertEqual(len(steps), len(desk_look.STICKERS) + 1)
        for step in steps:
            step()
        self.assertEqual(set(desk_look._cache), whole)
        app = SimpleNamespace(renderer=SimpleNamespace(w=720, h=480), cfg=SimpleNamespace(backdrop="walnut"))
        self.assertEqual(len(loading_look.steps(app)), 3)
        for step in loading_look.steps(app):
            step()


class MenuPieces(AppPieces):
    def test_the_start_menu_tiles_one_a_piece_built_on_the_main_thread(self):
        from cartshelf import menu_look, ui
        app = self.app(quick=False)
        later, drawn, built = [], [], []
        real_build = ui.menus_main

        def build(a):
            built.append(threading.current_thread() is threading.main_thread())
            return real_build(a)
        with mock.patch.object(ui, "menus_main", build), \
                mock.patch.object(menu_look, "draw", side_effect=lambda c, m: drawn.append(m.sel)):
            steps = app.renderer.warm_menu_steps(app, later)
            later[:] = steps
            n = 0
            while later and n < 500:                     # (as _warm_tick: one piece a still frame)
                later.pop(0)()
                n += 1
                time.sleep(0.002)
        self.assertEqual(built, [True])
        from cartshelf import menus
        self.assertEqual(drawn, list(range(len(menus.main_menu(app).items))))     # every tile, one a piece
