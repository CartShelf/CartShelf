"""Made ahead, no visible change (SP bench of fc54636, 2026-11-24): the recoloured consoles kept on disk (console_store.py), the handheld's shape grid
made while its tile is chosen (studio.ready_shapes), tinted shells made on the label threads (art.ArtCache._shell_with)."""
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

import pygame

from cartshelf import art, console_colours as cc, console_store, scale, shell_finish, shells, studio
from cartshelf.app import App
from cartshelf.config import load_config


def pixels(s):
    return pygame.image.tobytes(s, "RGBA")


class Base(unittest.TestCase):
    GAMES = (("n64", "z64", "ABCD"), ("gba", "gba", "EFGH"), ("ports", "sh", "PQ"))

    def setUp(self):
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        pygame.init()
        self.addCleanup(pygame.quit)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for sid, ext, names in self.GAMES:
            (self.base / "roms" / sid).mkdir(parents=True)
            for n in names:
                (self.base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
        self.app = self.make()

    def make(self):
        app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile="rg34xx-sp"), headless=True)
        app.cfg.animations = False
        return app

    def picture(self, game, n=0, size=(300, 420)):
        path = self.base / f"{game.title}{n}.png"
        s = pygame.Surface(size)
        s.fill((40 + 30 * n, 90, 160))
        pygame.draw.circle(s, (230, 200, 60), (size[0] // 2, size[1] // 3), size[0] // 4)
        pygame.image.save(s, str(path))
        game.label_kind, game.label = "art", path
        game.__dict__["choices"] = (("art", path),)
        return path

    def games(self, sid):
        return next(s for s in self.app.shelves if s.id == sid).games


class ConsoleStoreTests(Base):
    def pick(self, sid, finish="clear"):
        cc.Setting(self.app, sid).pick(next(n for n, _, f in cc.palette(sid)[1:] if f == finish))

    def fresh(self, app=None):
        r = (app or self.app).renderer
        r.consoles = r.make_consoles()
        return {sid: pixels(r.consoles._base(sid)) for sid in ("n64", "gba")}

    @property
    def folder(self):
        return self.base / "data" / "cache" / "consoles"

    def kept(self):
        return sorted(p.name for p in self.folder.iterdir()) if self.folder.is_dir() else []

    def test_nothing_recoloured_nothing_kept(self):
        self.app.renderer.warm_up(self.app)
        self.fresh()
        self.assertFalse(self.folder.exists())

    def test_the_same_picture_without_drawing_it(self):
        self.pick("n64")
        self.pick("gba")
        want = self.fresh()
        self.assertEqual(self.kept(), [])                 # only warm_up writes
        self.app.renderer.warm_up(self.app)
        self.assertEqual(len(self.kept()), 2)
        with mock.patch.object(cc, "recolour", side_effect=AssertionError("drawn again")):
            self.assertEqual(self.fresh(), want)
            self.assertEqual(self.fresh(self.make()), want)      # the next start
            self.app.renderer.forget_screen()                    # back from a game
            self.app.renderer.warm_up(self.app)
            self.assertEqual({s: pixels(self.app.renderer.consoles._base(s)) for s in want}, want)

    def test_trying_colours_writes_nothing_and_the_old_one_goes(self):
        self.pick("n64")
        self.app.renderer.warm_up(self.app)
        first = self.kept()
        for name, _, _ in cc.palette("n64")[1:4]:
            cc.Setting(self.app, "n64").pick(name)
            self.fresh()
        self.assertEqual(self.kept(), first)
        cc.Setting(self.app, "n64").set_hsv(0, 200)
        self.app.renderer.warm_up(self.app)
        self.assertEqual(len(self.kept()), 2)
        old = self.folder / first[0]                              # not used for a month
        os.utime(old, (time.time() - 31 * 86400,) * 2)
        self.app.renderer.console_store.used.clear()
        self.fresh()
        self.app.renderer.warm_up(self.app)
        self.assertEqual(len(self.kept()), 1)
        self.assertNotEqual(self.kept(), first)

    def test_another_start_on_the_other_screen_keeps_both(self):
        pics = {size: pygame.Surface(size, pygame.SRCALPHA) for size in ((20, 20), (40, 40))}
        for size in ((20, 20), (40, 40), (20, 20)):
            st = console_store.Store(self.folder)                 # a new run, one size each
            st.get("n64", pics[size], (1, 2, 3), "clear", lambda size=size: pics[size])
            st.write({"n64"})
        self.assertEqual(len(self.kept()), 2)

    def test_two_sizes_made_before_one_write_are_both_kept(self):
        """PC's review: a console at two sizes (two screens)."""
        st = console_store.Store(self.folder)
        for size in ((90, 90), (50, 50)):
            pic = pygame.Surface(size, pygame.SRCALPHA)
            st.get("n64", pic, (1, 2, 3), "clear", lambda pic=pic: pic)
        st.write({"n64"})
        self.assertEqual(len(self.kept()), 2)

    def test_above_the_limit_it_is_steady(self):
        """PC's review: more consoles than there is room for; the new ones pushed the kept ones out, at every start."""
        pics = {f"c{i}": pygame.Surface((256, 256), pygame.SRCALPHA) for i in range(5)}          # 0.25 MB each
        made = []
        with mock.patch.object(console_store, "MB", .8):
            for run in range(4):
                st, n = console_store.Store(self.folder), []
                for sid, pic in pics.items():
                    st.get(sid, pic, (1, 2, 3), "clear", lambda pic=pic: n.append(1) or pic)
                before = self.kept()
                st.write(set(pics))
                made.append(len(n))
                if run:
                    self.assertEqual(self.kept(), before)
        self.assertEqual(made, [5, 2, 2, 2])

    def test_reading_one_keeps_it(self):
        self.pick("n64")
        self.app.renderer.warm_up(self.app)
        path = self.folder / self.kept()[0]
        os.utime(path, (time.time() - 31 * 86400,) * 2)
        self.fresh()
        self.assertGreater(path.stat().st_mtime, time.time() - 3600)
        with mock.patch("os.utime") as touch:                     # once a day
            self.fresh()
        touch.assert_not_called()

    def test_the_longest_unused_goes_when_there_are_too_many(self):
        pic = pygame.Surface((256, 256), pygame.SRCALPHA)         # 0.25 MB
        st = console_store.Store(self.folder)
        first = None
        with mock.patch.object(console_store, "MB", .8):
            for i in range(4):
                st.used.clear()
                st.get("n64", pic, (1, 2, i), "clear", lambda: pic)
                st.write({"n64"})
                for p in self.folder.iterdir():                   # an hour goes by
                    os.utime(p, (p.stat().st_mtime - 3600,) * 2)
                first = first or self.kept()[0]
        self.assertEqual(len(self.kept()), 3)
        self.assertNotIn(first, self.kept())

    def test_the_key_goes_by_the_code_itself(self):
        """Android's APK has .pyc files only, the PC's .exe none: two builds with one version number and other drawing code."""
        import py_compile
        import subprocess
        pkg = self.base / "pkg" / "cartshelf"
        pkg.mkdir(parents=True)
        src = Path(console_store.__file__).parent
        codes = []
        for extra in ("", "\n\ndef more():\n    return 5\n"):
            for p in src.glob("*.py"):
                (pkg / p.name).write_text(p.read_text(encoding="utf-8") + (extra if p.name == "console_colours.py" else ""), encoding="utf-8")
                py_compile.compile(str(pkg / p.name), cfile=str(pkg / (p.name + "c")), doraise=True)
                (pkg / p.name).unlink()
            out = subprocess.run([sys.executable, "-c", "from cartshelf import console_store as c; print(c.__file__); print(c._code())"],
                                 cwd=pkg.parent, capture_output=True, text=True, env={**os.environ, "PYGAME_HIDE_SUPPORT_PROMPT": "1"})
            name, code = out.stdout.splitlines()[-2:]
            self.assertTrue(name.endswith(".pyc"), out.stdout)
            codes.append(code)
        self.assertNotEqual(codes[0], codes[1])

    def test_the_exe_s_code_comes_out_of_its_archive(self):
        now = console_store._code()
        with mock.patch.object(Path, "read_bytes", side_effect=FileNotFoundError):
            first, again = console_store._code(), console_store._code()
            with mock.patch.object(console_store, "_add"):
                none = console_store._code()
        self.assertEqual(first, again)
        self.assertEqual(len({now, first, none}), 3)
        with mock.patch("importlib.util.find_spec", side_effect=ImportError("no")), self.assertLogs("cartshelf.console_store", "WARNING"):
            console_store._code()

    def test_another_colour_finish_drawing_or_version_is_another_picture(self):
        st = self.app.renderer.console_store
        pic = pygame.Surface((20, 20), pygame.SRCALPHA)
        made = []

        def get(sid="n64", pic=pic, rgb=(1, 2, 3), finish="clear"):
            st.get(sid, pic, rgb, finish, lambda: made.append(1) or pic)
            st.write({sid})
            return len(made)
        self.assertEqual((get(), get()), (1, 1))
        self.assertEqual(get(rgb=(1, 2, 4)), 2)
        self.assertEqual(get(finish="solid"), 3)
        other = pic.copy()
        other.set_at((3, 3), (9, 9, 9, 255))
        self.assertEqual(get(pic=other), 4)
        st.code += "x"
        self.assertEqual(get(pic=other), 5)

    def test_a_bad_file_or_folder_is_no_trouble(self):
        self.pick("n64")
        self.pick("gba")
        want = self.fresh()
        self.app.renderer.warm_up(self.app)
        for p in self.folder.iterdir():
            p.write_bytes(p.read_bytes()[:50])
        with self.assertLogs("cartshelf.console_store", "WARNING"):
            self.assertEqual(self.fresh(), want)
        self.app.renderer.warm_up(self.app)
        with mock.patch.object(cc, "recolour", side_effect=AssertionError("drawn again")):
            self.assertEqual(self.fresh(), want)                   # written anew
        for p in self.folder.iterdir():
            p.unlink()
        self.folder.rmdir()
        self.folder.write_bytes(b"a file where the folder goes")
        self.assertEqual(self.fresh(), want)
        self.app.renderer.console_store.write({"n64", "gba"})

    def test_at_most_so_much(self):
        self.pick("n64")
        self.pick("gba")
        with mock.patch("cartshelf.console_store.MB", .3):
            self.fresh()
            self.app.renderer.warm_up(self.app)
        self.assertEqual(len(self.kept()), 1)

    def test_two_sizes_are_both_kept(self):
        st = self.app.renderer.console_store
        for size in ((20, 20), (40, 40), (20, 20)):
            pic = pygame.Surface(size, pygame.SRCALPHA)
            st.get("n64", pic, (1, 2, 3), "clear", lambda pic=pic: pic)
            st.write({"n64"})
        self.assertEqual(len(self.kept()), 2)


class ShapeGridTests(Base):
    def editor(self):
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))
        self.picture(self.app.game)
        self.app.open_studio()
        st = self.app.studio
        st.sel = st.options().index("shape")
        self.app.studio_move = None
        studio.ml.clear()
        return st

    def ready(self, st):
        n = 0
        while studio.ready_shapes(self.app.renderer, st):
            n += 1
            self.assertLess(n, 40)
        return n

    def test_the_grid_s_first_look_is_ready(self):
        st = self.editor()
        self.assertTrue(st.lite)
        self.app.render()
        want_n = studio.LITE_ROWS * studio.LITE_COLS
        self.assertEqual(self.ready(st), want_n)
        st.page = "shape"
        with mock.patch.object(studio, "shape_picture", side_effect=AssertionError("made in the frame")):
            self.app.render()

    def test_the_same_screen_as_without(self):
        st = self.editor()
        st.page = "shape"
        self.app.render()
        want = pixels(self.app.canvas)
        studio.ml.clear()
        st._sources.clear()
        self.ready(st)
        self.app.render()
        self.assertEqual(pixels(self.app.canvas), want)

    def test_the_rows_beside_are_ready(self):
        st = self.editor()
        st.page = "shape"
        self.app.render()
        self.ready(st)
        for a in ("down", "up"):
            st.action(a)
            with mock.patch.object(studio, "shape_picture", side_effect=AssertionError("made in the frame")):
                self.app.render()
            self.ready(st)
        self.assertEqual(self.ready(st), 0)

    def test_only_for_its_tile_and_while_nothing_moves(self):
        st = self.editor()
        st.sel = 0
        self.assertFalse(studio.ready_shapes(self.app.renderer, st))
        st.sel = st.options().index("shape")
        with mock.patch.object(studio.Studio, "busy", True):
            self.assertFalse(studio.ready_shapes(self.app.renderer, st))
        st.paint = object()
        self.assertFalse(studio.ready_shapes(self.app.renderer, st))
        st.paint = None
        st.lite = False                           # the PC's grid: quick as it is
        self.assertFalse(studio.ready_shapes(self.app.renderer, st))

    def test_the_idle_frames_do_it_and_the_console_editor_is_left_alone(self):
        st = self.editor()
        r = self.app.renderer
        with mock.patch.object(r.art, "prefetch", return_value=True) as carts:
            for _ in range(studio.LITE_ROWS * studio.LITE_COLS):
                r.prefetch(self.app)
                carts.assert_not_called()                 # one thing a frame
            r.prefetch(self.app)
            carts.assert_called()
        self.app.close_studio()
        self.app.open_console_editor("n64")
        r.prefetch(self.app)
        self.assertIsNotNone(st)

    def test_a_picture_is_decoded_once(self):
        st = self.editor()
        path = str(st.game.label)
        with mock.patch("pygame.image.load", wraps=pygame.image.load) as load:
            self.ready(st)
            st.page = "shape"
            self.ready(st)
        self.assertEqual(sum(str(c.args[0]) == path for c in load.call_args_list), 1)
        self.picture(st.game, 2)                          # the same name's file changes: read again
        os.utime(path, (1, 1))
        with mock.patch("pygame.image.load", wraps=pygame.image.load) as load:
            st.source(path)
        load.assert_called_once()

    def test_few_pictures_are_held(self):
        st = self.editor()
        for n in range(6):
            st.source(self.picture(st.game, n))
        self.assertEqual(len(st._sources), 6)
        with mock.patch.object(studio, "SOURCE_PIXELS", 300 * 420 * 2):
            st.source(self.picture(st.game, 6))
            self.assertEqual(len(st._sources), 2)
        with mock.patch.object(studio, "SOURCE_PIXELS", 10):
            st.source(self.picture(st.game, 3))
            self.assertEqual(len(st._sources), 1)
        with self.assertRaises((OSError, pygame.error)):
            st.source(self.base / "gone.png")


class ShellAheadTests(Base):
    def setUp(self):
        super().setUp()
        self.art = self.app.renderer.art
        for d in (shells.SHELLS.items, shell_finish._plain, shell_finish._boards):
            d.clear()
            self.addCleanup(d.clear)
        for i, g in enumerate(self.games("n64") + self.games("gba")):
            self.picture(g, i % 3)
            self.app.theme.cart_games[g.key] = {"colour": ("#c8352e", "#2f6fd8", "label")[i % 3], "finish": ("clear", "glossy", "solid", "glitter")[i % 4]}

    def wait(self, game, frames=600):
        for _ in range(frames):
            self.art.begin_frame()
            if self.art._ready(game):
                return
            time.sleep(.005)
        self.fail("its label never came")

    def test_the_frame_that_draws_the_cart_tints_nothing(self):
        for g in self.games("n64") + self.games("gba"):
            self.wait(g)
            with mock.patch.object(shells, "tint", side_effect=AssertionError("in the frame")):
                self.art._base(g)
        self.assertEqual(self.art.loader.after, {})

    def test_the_same_cart(self):
        for g in self.games("n64") + self.games("gba"):
            self.wait(g)
            got = pixels(self.art._base(g))
            self.art.clear()
            shells.SHELLS.clear()
            self.assertEqual(pixels(self.art._base(g)), got, g.title)

    def test_the_carts_made_while_idle_too(self):
        g = self.games("n64")[0]
        self.art.begin_frame()
        self.assertTrue(self.art.prefetch([g]))
        for _ in range(600):
            if not self.art.loader.pending():
                break
            time.sleep(.005)
        with mock.patch.object(shells, "tint", side_effect=AssertionError("in the frame")):
            self.art.prefetch([g])
        self.assertIn(g.key, self.art.base)

    def test_nothing_asked_when_there_is_nothing_to_tint(self):
        g = self.games("n64")[0]
        args = self.art._label_args(g)
        with mock.patch.object(self.art, "_shell", return_value=None):
            self.art._shell_with(g, args)
        self.assertEqual(self.art.loader.after, {})
        art.tinted_cart("n64", art.base_h("n64"), shells.parse_hex("#c8352e"), "clear")     # made already
        self.art._shell_with(g, args)
        self.assertEqual(self.art.loader.after, {})
        other = self.games("n64")[1]
        self.art.loader.busy.add(self.art._label_args(other))                               # being read: no second hook
        self.art._shell_with(other, self.art._label_args(other))
        self.assertEqual(self.art.loader.after, {})
        self.art.loader.busy.clear()
        self.art._shell_with(g, (*args[:4], art.PHOTO))                                     # a photo is the cart
        self.assertEqual(self.art.loader.after, {})

    def test_not_while_a_game_runs(self):
        g = self.games("n64")[0]
        self.art.paused = True
        with mock.patch.object(art, "tinted_cart", side_effect=AssertionError("tinted")):
            self.wait(g)
        self.assertEqual(len(shells.SHELLS.items), 0)
        self.art._shell_with(g, self.art._label_args(g))          # read already: no hook left behind
        self.assertEqual(self.art.loader.after, {})

    def test_a_failure_there_leaves_it_to_the_frame(self):
        g = self.games("n64")[0]
        with mock.patch.object(art, "tinted_cart", side_effect=ValueError("no")), self.assertLogs("cartshelf.art", "ERROR"):
            self.wait(g)
        self.assertGreater(self.art._base(g).get_width(), 20)

    def test_many_at_once_from_several_threads(self):
        import threading
        want = {}
        jobs = [(m, shells.parse_hex(c), f) for m in ("n64", "gba", "md", "switchcard") for c in ("#c8352e", "#2f6fd8") for f in ("solid", "clear", "glossy")]
        for m, rgb, f in jobs:
            want[(m, rgb, f)] = pixels(art.tinted_cart(m, 200, rgb, f))
        shells.SHELLS.clear()
        shell_finish._plain.clear()
        shell_finish._boards.clear()
        blanks = {m: art.blank_cart(m, 200) for m, _, _ in jobs}
        bad = []

        def work(order):
            try:
                for m, rgb, f in order:
                    if pixels(art.tinted_cart(m, 200, rgb, f, blank=blanks[m])) != want[(m, rgb, f)]:
                        bad.append((m, rgb, f))
            except Exception as exc:  # noqa: BLE001
                bad.append(exc)
        ts = [threading.Thread(target=work, args=(o,)) for o in (jobs, jobs[::-1], jobs[5:] + jobs[:5])]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(bad, [])

    def test_what_pygame_does_to_the_alpha_is_tried_by_one_thread(self):
        """Android, 2026-11-24: on the TV's pygame a second probe saw the repaired picture and said all is well, for the whole run."""
        import threading
        self.addCleanup(shells._alpha_kept.__setitem__, 0, shells._alpha_kept[0])
        grey = shells._grey
        meet = threading.Barrier(2)
        probes = []

        def spoiled(img):
            if img.get_size() == (16, 4):
                probes.append(1)
                time.sleep(.05)
            out = grey(img)
            out.fill((255, 255, 255, 0), (0, 0, 1, out.get_height()), special_flags=pygame.BLEND_RGBA_MULT)
            return out
        blank, rect = art.blank_cart("n64", 200)
        for run in range(5):
            shells._alpha_kept[0] = None
            probes.clear()
            got = []

            def work():
                meet.wait()
                got.append(pixels(shells.tint(blank.copy(), (212, 160, 23), "solid", rect, media="n64")))
            with mock.patch.object(shells, "_grey", spoiled), self.assertLogs("cartshelf.shells", "WARNING"):
                ts = [threading.Thread(target=work) for _ in range(2)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
            self.assertIs(shells._alpha_kept[0], False)
            self.assertEqual(len(probes), 1)
            self.assertEqual(len(got), 2)
            for p in got:                                          # the very first ones repaired too
                self.assertEqual(p[3::4], pixels(blank)[3::4])

    def test_it_is_tried_before_any_thread_tints(self):
        self.addCleanup(shells._alpha_kept.__setitem__, 0, shells._alpha_kept[0])
        shells._alpha_kept[0] = None
        g = self.games("n64")[0]
        self.art._shell_with(g, self.art._label_args(g))
        self.assertIsNotNone(shells._alpha_kept[0])

    def test_a_shell_is_not_made_twice_at_the_same_time(self):
        import threading
        cache, made, got = shells.ShellCache(), [], []
        go = threading.Event()

        def make():
            go.wait(5)
            made.append(1)
            return pygame.Surface((4, 4))
        ts = [threading.Thread(target=lambda: got.append(cache.get("a", make))) for _ in range(3)]
        for t in ts:
            t.start()
        time.sleep(.05)
        go.set()
        for t in ts:
            t.join(10)
        self.assertEqual(len(made), 1)
        self.assertEqual((len(got), len({id(s) for s in got})), (3, 1))
        self.assertEqual(cache.making, {})

    def test_one_that_fails_holds_nobody_up(self):
        import threading
        cache = shells.ShellCache()
        go = threading.Event()

        def fail():
            go.wait(5)
            raise ValueError("no")

        def first():
            with self.assertRaises(ValueError):
                cache.get("a", fail)
        t = threading.Thread(target=first)
        t.start()
        time.sleep(.05)
        threading.Timer(.05, go.set).start()
        t0 = time.monotonic()
        self.assertEqual(cache.get("a", lambda: pygame.Surface((4, 4))).get_size(), (4, 4))
        self.assertLess(time.monotonic() - t0, 1.5)
        t.join(10)
        self.assertEqual(cache.making, {})
        cache.get("a", lambda: pygame.Surface((4, 4)))
        self.assertIn("a", cache.items)

    def test_nothing_that_goes_wrong_leaves_it_being_made(self):
        """PC's review: a trim that raised left the key behind, and every later look at that shell waited two seconds."""
        cache = shells.ShellCache()
        for wrong in (ValueError("make"), MemoryError()):
            with mock.patch.object(scale, "ART", mock.Mock(mb=10)), mock.patch.object(scale, "trim", side_effect=wrong), self.assertRaises(type(wrong)):
                cache.get("a", lambda: pygame.Surface((4, 4)))
            self.assertEqual(cache.making, {})
            cache.clear()
            t0 = time.monotonic()
            cache.get("b", lambda: pygame.Surface((4, 4)))
            cache.get("a", lambda: pygame.Surface((4, 4)))
            self.assertLess(time.monotonic() - t0, 1)
            cache.clear()

    def test_the_kept_shells_are_limited(self):
        cache = shells.ShellCache(limit=3)
        for i in range(6):
            cache.get(i, lambda i=i: pygame.Surface((4, 4)))
        self.assertEqual(list(cache.items), [3, 4, 5])
        cache.get(3, lambda: self.fail("kept"))
        self.assertEqual(list(cache.items), [4, 5, 3])


if __name__ == "__main__":
    unittest.main()
