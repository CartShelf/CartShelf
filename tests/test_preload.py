"""Everything loaded behind the loading screen, at power-on and after a game (owner 2026-12-22; cartshelf/preload.py), and the finished carts it
reads (cartshelf/cart_store.py)."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, cart_store, handoff, launcher, preload, rom_setup, room, systems, tilt3d  # noqa: E402

GAMES = {"gba": 24, "snes": 5, "psx": 4, "ports": 3}


def pixels(surf):
    return surf.get_size(), pygame.image.tobytes(surf, "RGBA")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)      # (a cache file still being written)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        pygame.init()
        for sid, n in GAMES.items():
            d = self.base / "roms" / sid
            (d / "images").mkdir(parents=True)
            rows = []
            for i in range(n):
                name = f"{sid} game {i:02}"
                (d / (name + systems.BY_ID[sid].extensions[0])).write_bytes(b"x")
                if i % 3:                                        # (every third one: no picture)
                    pic = pygame.Surface((120, 90))
                    pic.fill((i * 9 % 256, 80, 150))
                    pygame.draw.circle(pic, (250, 210, 40), (60, 45), 20 + i % 9)
                    pygame.image.save(pic, str(d / "images" / f"{name}.png"))
                    rows.append(f"<game><path>./{name}{systems.BY_ID[sid].extensions[0]}</path><name>{name}</name><image>./images/{name}.png</image></game>")
            (d / "gamelist.xml").write_text("<gameList>" + "".join(rows) + "</gameList>", encoding="utf-8")
        for p in (mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(preload, "MOST_S", 60.0)):
            p.start()
            self.addCleanup(p.stop)

    def make(self, env=None, **kw):
        from cartshelf.app import App
        from cartshelf.config import load_config
        with mock.patch.dict(os.environ, env or {}):
            app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=False, windowed=True, scale=1,
                                  profile=kw.get("profile", "rg34xx-sp")), headless=False)
        app.menu = None
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        return app

    def written(self, app):
        """Frames until every cart is on the card."""
        end = time.monotonic() + 30
        while time.monotonic() < end and (app.preload.left or app.preload.store._waiting):
            self.frame(app)
            time.sleep(0.01)
        self.assertFalse(app.preload.left or app.preload.store._waiting)

    def frame(self, app):
        app.renderer.art.begin_frame()
        app.update(1 / 60, time.monotonic())
        app.render()
        return app.renderer.art.built_last

    def files(self):
        return sorted((self.base / "data" / "cache" / "carts").glob("*.cart"))


class Loading(Base):
    def test_everything_is_in_memory_before_the_shelf_shows_and_scrolling_draws_no_cart(self):
        app = self.make()
        p = app.preload
        self.assertFalse(app._warm_later)                                      # the warm-up's pieces too
        self.assertRegex(app.preload.report, r"; [a-z' ]+ \d+, .* ms; ")       # ... and what each kind took
        for shelf in app.shelves:
            for g in shelf.games:
                self.assertTrue(p.has(g, shelf.real), g.key)
        blank, work = app.renderer.art.standins, 0
        with mock.patch.object(art, "render_media", side_effect=AssertionError("a cart drawn")):
            for i, shelf in enumerate(app.shelves):
                if not shelf.games:
                    continue
                app.mode = "home"
                app.enter_shelf(i)
                for n in range(len(shelf.games)):
                    app.set_index(n)
                    for _ in range(3):
                        work += self.frame(app)
        self.assertEqual((app.renderer.art.standins - blank, work), (0, 0))

    def test_the_3d_rooms_shadows_are_made_there_too(self):
        app = self.make()
        app.theme.scene, app.theme.wall_shelf = "wall", "room"
        self.assertTrue(app.theme.room())
        room.forget()
        preload.loading_screen(app)
        made = len(room._shadows)
        self.assertGreater(made, 0)
        with mock.patch.object(room, "blur", side_effect=AssertionError("a shadow made while the shelf shows")):
            for i, shelf in enumerate(app.shelves):
                app.mode = "home"
                app.enter_shelf(i)
                for n in range(len(shelf.games)):
                    app.set_index(n)
                    app.cam = float(n)
                    for _ in range(3):
                        self.frame(app)
        self.assertEqual(len(room._shadows), made)

    def test_the_second_start_reads_finished_carts_and_they_are_the_same(self):
        first = self.make()
        self.written(first)
        want = {k: pixels(s) for k, s in first.renderer.art.scaled.items()}
        n = sum(GAMES.values())
        self.assertEqual(len(self.files()), n)
        first.renderer.art.stop(10.0)
        stamps = [(f.name, f.stat().st_mtime_ns) for f in self.files()]
        with mock.patch.object(art, "render_media", side_effect=AssertionError("a cart drawn")):
            second = self.make()
        self.assertIn(" 0 drawn for the first time", second.preload.report)
        got = {k: pixels(s) for k, s in second.renderer.art.scaled.items()}
        self.assertEqual(set(got), set(want))
        self.assertEqual([k for k in want if got[k] != want[k]], [])
        surf = next(iter(second.renderer.art.scaled.values()))
        plain = surf.copy()                                                    # laid on a picture: as an ordinary one
        for c in (a := pygame.Surface((300, 300))), (b := pygame.Surface((300, 300))):
            c.fill((90, 140, 30))
        a.blit(surf, (5, 5))
        b.blit(plain, (5, 5))
        self.assertEqual(pixels(a), pixels(b))
        self.written(second)
        self.assertEqual([(f.name, f.stat().st_mtime_ns) for f in self.files()], stamps)      # nothing written again

    def test_a_new_picture_colour_or_name_is_never_the_old_cart(self):
        app = self.make()
        s, g = app.preload.store, next(g for shelf in app.shelves for g in shelf.games if g.label)
        was = s.name(g, False)
        self.assertEqual(s.name(g, False), was)
        app.theme.cart_games[g.key] = {"colour": "#aa3311", "finish": "solid"}
        coloured = s.name(g, False)
        g.title += "!"
        titled = s.name(g, False)
        os.utime(g.label, (1, 1))
        self.assertEqual(len({was, coloured, titled, s.name(g, False)}), 4)

    def test_the_first_start_ever_does_not_wait_for_the_card(self):
        slow = cart_store.Store._write
        with mock.patch.object(cart_store.Store, "_write", lambda *a: (time.sleep(0.5), slow(*a))[1]):      # a very slow card
            app = self.make()
            self.assertIn("all loaded", app.preload.report)
            self.assertTrue(all(app.preload.has(g, s.real) for s in app.shelves for g in s.games))
            self.assertLess(app.preload.store.written, sum(GAMES.values()))
        self.assertEqual(app.renderer.art.loader.most, 2)                       # the third label thread is for the loading screen only
        end = time.monotonic() + 5
        while time.monotonic() < end and any(t.name == "labels-2" and t.is_alive() for t in threading.enumerate()):
            time.sleep(0.01)
        self.assertFalse([t for t in threading.enumerate() if t.name == "labels-2"])

    def test_a_damaged_file_goes_and_the_cart_is_drawn(self):
        first = self.make()
        self.written(first)
        first.renderer.art.stop(10.0)
        files = self.files()
        files[0].write_bytes(files[0].read_bytes()[:-20])
        files[1].write_bytes(b"")
        data = bytearray(files[2].read_bytes())
        data[-30] ^= 255
        files[2].write_bytes(bytes(data))
        app = self.make()
        self.assertTrue(all(app.preload.has(g, s.real) for s in app.shelves for g in s.games))
        self.written(app)
        self.assertEqual(self.files(), files)

    def test_a_press_goes_in_at_once_and_the_rest_loads_behind(self):
        real, posted = preload._pressed, []

        def pressed():
            if not posted:
                posted.append(1)
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x, unicode="x", mod=0, scancode=0))
            return real()
        slow = cart_store.Store.name
        with mock.patch.object(preload, "PRESS_AFTER_S", 0.0), mock.patch.object(preload, "_pressed", pressed), \
                mock.patch.object(cart_store.Store, "name", lambda *a: (time.sleep(0.05), slow(*a))[1]):
            app = self.make()
        self.assertIn("a press", app.preload.report)
        self.assertTrue(app.preload.left)
        self.written(app)
        self.assertTrue(all(app.preload.has(g, s.real) for s in app.shelves for g in s.games))

    def test_a_changed_colour_is_loaded_again_and_the_old_files_do_not_come_back(self):
        app = self.make()
        self.written(app)
        g = app.shelves[0].games[0]
        app.theme.cart_games[g.key] = {"colour": "#aa3311", "finish": "solid"}
        app.renderer.art.clear()
        with mock.patch.object(preload, "AGAIN_S", 0.0):
            self.frame(app)
            self.written(app)
        self.assertTrue(all(app.preload.has(x, s.real) for s in app.shelves for x in s.games))


class Memory(Base):
    def test_it_stops_at_the_floor_and_the_rest_comes_as_the_shelf_nears_it(self):
        first = self.make()
        self.written(first)
        first.renderer.art.stop(10.0)
        with mock.patch.object(preload, "room", lambda *a: False):
            app = self.make()
        self.assertTrue(app.preload.full)
        with app.preload.lock:                                                # (a small test library is in before the first look)
            for k in list(app.renderer.art.scaled)[8:]:
                del app.renderer.art.scaled[k]
        app.renderer.art.scaled_limit = 30
        gba = next(i for i, s in enumerate(app.shelves) if s.id == "gba")
        app.mode = "home"
        app.enter_shelf(gba)
        draw = art.render_media

        def printed_only(media, label, title, *a, **k):                       # (at rest a cart without a picture is drawn in its frame, as ever)
            self.assertIsNone(label, title)
            return draw(media, label, title, *a, **k)
        with mock.patch.object(art, "render_media", printed_only), \
                mock.patch.object(app.renderer.art.loader, "request", side_effect=AssertionError("a label asked for")):
            for n in range(len(app.shelf.games)):
                app.set_index(n)
                for _ in range(200):                                          # (read on a thread: a few frames)
                    self.frame(app)
                    time.sleep(0.004)
                    if app.preload.has(app.game, app.shelf.real):
                        break
                self.assertTrue(app.preload.has(app.game, app.shelf.real))
        self.assertLessEqual(len(app.renderer.art.scaled), 30)

    def test_little_memory_left_halves_it(self):
        app = self.make()
        n = len(app.renderer.art.scaled)
        app.renderer.art.set_lean(True)
        app.preload.looked = 0.0
        with mock.patch.object(app.preload, "limit", 0):
            app.preload.tick(time.monotonic(), True)
        self.assertLessEqual(len(app.renderer.art.scaled), n // 2)

    def test_room(self):
        self.assertTrue(preload.room(10, available=lambda: preload.FLOOR_MB + 10))
        self.assertFalse(preload.room(11, available=lambda: preload.FLOOR_MB + 10))
        self.assertTrue(preload.room(available=lambda: None))

    def test_tidy_removes_only_old_files_of_other_carts(self):
        app = self.make()
        self.written(app)
        files = self.files()
        old, new = files[0].with_name("a" * 32 + ".cart"), files[0].with_name("b" * 32 + ".cart")
        for f in (old, new):
            f.write_bytes(b"x")
        for f in (old, files[0]):
            os.utime(f, (1, 1))
        self.assertEqual(app.preload.store.tidy(set(app.preload.names)), 1)
        self.assertEqual(self.files(), sorted(files + [new]))

    def test_the_next_start_gets_the_list_of_what_this_one_read(self):
        app = self.make()
        self.written(app)
        cache = self.base / "data" / "cache"
        end = time.monotonic() + 10
        while not (cache / "last_start.txt").exists() and time.monotonic() < end:
            self.frame(app)
            time.sleep(0.01)
        names = (cache / "last_start.txt").read_text().splitlines()
        carts = [n for n in names if n.startswith("carts/")]
        self.assertEqual(sorted(cache / n for n in carts), self.files())
        self.assertEqual(names[0], "library.json")
        order = [app.preload.store.name(g, real) for g, real in preload.plan(app)]
        self.assertEqual(set(carts), {f"carts/{n}" for n in order})

    def test_on_a_nearly_full_card_carts_of_no_use_go_at_once_the_librarys_own_stay(self):
        from cartshelf import cart_store
        app = self.make()
        self.written(app)
        files = self.files()
        others = [files[0].with_name(c * 32 + ".cart") for c in "abc"]
        for n, f in enumerate(others):
            f.write_bytes(b"x" * 2**20)
            os.utime(f, (time.time() - 100 + n,) * 2)
        with mock.patch.object(cart_store, "free_mb", lambda folder: cart_store.ROOM_MB - 1.5):
            self.assertEqual(app.preload.store.tidy(set(app.preload.names)), 2)       # the oldest, as many as it takes
        self.assertEqual(self.files(), sorted(files + others[2:]))
        with mock.patch.object(cart_store, "free_mb", lambda folder: 1.0):
            app.preload.store.tidy(set(app.preload.names))
        self.assertEqual(self.files(), files)

    def test_none_is_written_on_the_cards_last_room(self):
        from cartshelf import cart_store
        with mock.patch.object(cart_store, "free_mb", lambda folder: cart_store.STOP_MB - 1.0):
            app = self.make()
            store = app.preload.store
            end = time.monotonic() + 10
            while not store.closed and time.monotonic() < end:
                self.frame(app)
                time.sleep(0.01)
        self.assertTrue(store.closed)
        self.assertEqual(self.files(), [])


class Order(Base):
    def test_this_shelf_then_every_shelfs_first_view_then_the_rest(self):
        app = self.make()
        ids = [s.id for s in app.shelves]
        i = ids.index("snes")
        app.mode, app.home_i = "home", i
        order = preload.shelf_order(app)
        n = len(ids)
        self.assertEqual(order[:3], [i, (i + 1) % n, (i - 1) % n])
        self.assertEqual(sorted(order), list(range(n)))
        app.state.positions["snes"] = 3
        got = [g.key for g, _ in preload.plan(app)]
        self.assertEqual(got[0], app.shelves[i].games[3].key)
        self.assertEqual(set(got[:5]), {g.key for g in app.shelves[i].games})
        self.assertEqual(len(got), sum(GAMES.values()))


class AfterAGame(Base):
    def launch(self, app):
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.set_index(3)
        app.cam = 3.0
        self.frame(app)
        with mock.patch.dict(os.environ, {"CARTSHELF_HANDOFF": "1"}), mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                mock.patch.object(launcher, "run", lambda c: (self.ran.append(list(app.preload.threads)), (True, ""))[1]):
            app.launch(app.game)

    def test_closed_the_same_loading_screen_then_the_eject(self):
        self.ran = []
        app = self.make()
        self.written(app)
        self.launch(app)
        self.assertEqual((app.exit_code, self.ran), (handoff.EXIT, []))
        app.renderer.art.stop(10.0)
        h = self.base / "data" / "handoff"
        (h / "result").write_text("code=0 start=100 end=200\n")
        with mock.patch.object(preload, "loading_screen", side_effect=preload.loading_screen) as screen:
            back = self.make({"CARTSHELF_HANDOFF": "1", "CARTSHELF_AFTER_GAME": "1"})
        screen.assert_called_once()
        self.assertEqual((back.mode, back.shelf.id, back.index), ("shelf", "gba", 3))
        self.assertIsNotNone(back._held.eject)
        self.assertTrue(all(back.preload.has(g, s.real) for s in back.shelves for g in s.games))
        loading = back._held.pic.copy()
        self.frame(back)
        self.assertEqual(pixels(back.canvas), pixels(loading))                  # it stays until the shelf is drawn
        for _ in range(10):
            self.frame(back)
        self.assertTrue(back.fx.active(back.t))                                 # the eject

    def test_stay_open_gives_everything_back_and_loads_it_again(self):
        self.ran = []
        app = self.make()
        self.written(app)
        app.cfg.game_memory = "stay"
        with mock.patch.object(preload, "loading_screen", side_effect=preload.loading_screen) as screen:
            self.launch(app)
        self.assertEqual(self.ran, [[]])                                        # no thread of it while the game runs
        screen.assert_called_once()
        self.assertTrue(all(app.preload.has(g, s.real) for s in app.shelves for g in s.games))
        self.assertIsNotNone(app._held.eject)

    def test_nothing_of_it_on_a_pc_or_when_switched_off(self):
        self.assertIsNone(self.make(profile="desktop-dev").preload)
        self.assertIsNone(self.make({"CARTSHELF_PRELOAD": "0"}).preload)


class Code(Base):
    def test_the_frame_recorder_does_not_make_other_names(self):
        """SP 6, 2026-12-22: started with the recorder on (after a game), every cart was drawn again."""
        from cartshelf import frame_times
        cart_store._code[0] = None
        want = cart_store.code_sig()
        for deep in (False, True):
            frame_times.start(str(self.base / "f.csv"), deep=deep)
            try:
                self.assertTrue(hasattr(art.render_media, "__wrapped__"))
                cart_store._code[0] = None
                self.assertEqual(cart_store.code_sig(), want)
            finally:
                frame_times.stop(write=False)
                cart_store._code[0] = None

    def test_every_function_that_draws_a_cart_is_in_the_files_name(self):
        """Another drawing with the same file name would show the old cart: a new helper must be added to cart_store.CODE."""
        pygame.display.set_mode((64, 64))
        seen = set()

        def watch(frame, event, arg):
            if event == "call" and frame.f_code.co_filename == art.__file__:
                seen.add(frame.f_code.co_name)
        art._fonts.clear()
        art._texts.clear()
        sys.setprofile(watch)
        try:
            for media in art.MEDIA:
                for label in (None, pygame.Surface((90, 60))):
                    surf = art.render_media(media, label, "A longer title: here", "XX", shell=((90, 20, 20), "solid"))
                    art._at_rest(surf, 100, True)
        finally:
            sys.setprofile(None)
        plain = {"template", "_candidates", "_in_folder", "_stat", "_specs", "_read_specs", "cart_spec", "base_h", "font", "text", "default_font", "_font_path",
                 "fast", "png_size", "picture_size", "media_aspect", "own_shapes", "reset_fonts", "present", "__init__", "size", "get_linesize",
                 "make", "<lambda>", "<genexpr>", "<listcomp>", "<dictcomp>"}      # (they find files and fonts, or keep what others drew)
        self.assertEqual(seen - plain - set(cart_store.CODE), set())
        self.assertEqual([n for n in cart_store.CODE if not hasattr(art, n)], [])
        self.assertEqual([n for n in cart_store.OUTLINE if not hasattr(tilt3d, n)], [])

    def test_every_number_they_draw_with_too(self):
        def names(code):
            yield from code.co_names
            for k in code.co_consts:
                if hasattr(k, "co_names"):
                    yield from names(k)
        used = {n for f in cart_store.CODE for n in names(getattr(art, f).__code__)}
        data = {n for n in used if n.isupper() and not callable(getattr(art, n, None)) and hasattr(art, n)}
        self.assertEqual(data - set(cart_store.VALUES) - {"WHITE", "CLEAR", "BASE_H"}, set())     # (BASE_H: the height is in the name)


class EarlyStart(unittest.TestCase):
    """main.py, started while the start loop still cleans up behind a game: nothing but imports until the loop says go."""

    def run_main(self, go, data):
        import subprocess
        root = Path(__file__).resolve().parent.parent
        return subprocess.Popen([sys.executable, str(root / "main.py"), "--selftest", "--data", str(data), "--roms", str(data / "none")],
                                env={**os.environ, "CARTSHELF_GO": str(go)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_it_touches_nothing_before_the_word_and_ends_without_its_parent(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            data, go = Path(tmp) / "data", Path(tmp) / "go"
            p = self.run_main(go, data)
            try:
                time.sleep(2.0)
                self.assertIsNone(p.poll())
                self.assertFalse(data.exists())
            finally:
                p.kill()
                p.wait()
            root = Path(__file__).resolve().parent.parent
            out = subprocess.run(["bash", "-c", f'CARTSHELF_GO="{go}" "{sys.executable}" "{root}/main.py" >/dev/null 2>&1 & echo $!; sleep 1'],
                                 capture_output=True, text=True).stdout
            end = time.monotonic() + 15
            while time.monotonic() < end and Path(f"/proc/{out.strip()}").exists():
                time.sleep(0.1)
            self.assertFalse(Path(f"/proc/{out.strip()}").exists())
            self.assertFalse(data.exists())

    def test_the_big_reads_begin_after_the_program(self):
        """SP 4 2026-12-24: begun first, they held up everything else that asks the card."""
        import main
        from cartshelf import read_ahead
        seen = []

        class Finder:
            def find_spec(self, name, path=None, target=None):
                if name.startswith("cartshelf."):
                    seen.append(name)

        finder, app = Finder(), sys.modules.pop("cartshelf.app", None)
        sys.meta_path.insert(0, finder)
        try:
            with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CARTSHELF_READ": tmp}), \
                    mock.patch.object(read_ahead, "start", side_effect=lambda f: seen.append("read")):
                go = Path(tmp) / "go"
                go.touch()
                main.wait_for_go(str(go))
        finally:
            sys.meta_path.remove(finder)
            if app is not None:
                sys.modules["cartshelf.app"] = app
                sys.modules["cartshelf"].app = app
        self.assertEqual(seen[0], "cartshelf.app")
        self.assertEqual(seen[-1], "read")


if __name__ == "__main__":
    unittest.main()
