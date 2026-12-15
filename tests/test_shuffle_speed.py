"""Shuffle on the handheld (owner's picks C + B + A, 2026-12-02; SP smoke run: a 5.2 s frame after a shape Shuffle).
C: on a mixed shelf one heavy cart job a frame, a plain outline meanwhile (the selected cart never waits); one-shape shelves as before.
B: tinted shells kept on disk (shell_store): the same pixels back, keyed by shape / colour / finish / picture / code, bounded, not
   written while a game runs, written off the main thread (shell-writer). A: the dealt shells made at the deal behind
   "Shuffling..." (shuffle_prep)."""
import os
import shutil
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

import pygame  # noqa: E402

from cartshelf import art, shell_store, shells, shuffle_prep  # noqa: E402


class Tmp(unittest.TestCase):
    def setUp(self):
        pygame.init()
        art._fonts.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(shell_store._clear_for_tests)
        self.addCleanup(shells.SHELLS.clear)
        shells.SHELLS.clear()
        art._standins.clear()
        self.addCleanup(art._standins.clear)


def game(key, media="gba", short="GBA"):
    return SimpleNamespace(key=key, title=key, system=SimpleNamespace(media=media, short=short, id="ports"))


class Outlines(Tmp):
    def cache(self):
        c = art.ArtCache(cache_dir=self.tmp / "cache" / "labels")
        self.addCleanup(lambda: c.stop(5))
        c._ready = lambda g: False             # (not built yet: _placeholder decides)
        return c

    def test_a_mixed_shelf_makes_one_stand_in_a_frame(self):
        c = self.cache()
        art.standin("port", "PORT", cache_dir=c._standin_dir())             # the shelf's default cart: made already
        c.begin_frame()
        c.mixed = True
        c.built_last = 1                       # a cart was built this frame already
        g = game("a", "nes", "NES")
        g.system._base = SimpleNamespace(media="port", short="PORT")
        with mock.patch.object(art, "standin", wraps=art.standin) as made, \
                mock.patch.object(art, "render_media", side_effect=AssertionError("drawn")):
            out = c._placeholder(g, 60, False)
        self.assertTrue(all(call.args[0] == "port" for call in made.call_args_list))   # only the Deck (read), never the nes one
        self.assertEqual(out.get_size(), (round(60 * art.media_aspect("nes")), 60))   # the slot's size: nothing jumps
        self.assertGreater(out.get_at((out.get_width() // 2, 58)).a, 0)             # the Deck, standing on the slot's bottom

    def test_past_the_fits_or_without_the_deck_an_empty_slot(self):
        c = self.cache()
        c.begin_frame()
        c.mixed, c.built_last = True, 1
        g = game("a", "nes", "NES")
        g.system._base = SimpleNamespace(media="umd", short="PSP")                  # its stand-in isn't made: no default at hand
        out = c._placeholder(g, 60, False)
        self.assertEqual(out.get_size(), (round(60 * art.media_aspect("nes")), 60))
        self.assertEqual(out.get_bounding_rect().size, (0, 0))                     # empty: the spacing only
        art.standin("port", "PORT", cache_dir=c._standin_dir())
        c.fits_last = art.SLOT_FITS
        g2 = game("b", "snes", "SNES")
        g2.system._base = SimpleNamespace(media="port", short="PORT")
        self.assertEqual(c._placeholder(g2, 60, False).get_bounding_rect().size, (0, 0))

    def test_the_selected_never_gets_an_outline(self):
        c = self.cache()
        c.begin_frame()
        c.mixed, c.built_last, c.focus = True, 1, "sel"
        with mock.patch.object(art, "standin", wraps=art.standin) as made:
            c._placeholder(game("sel", "nes", "NES"), 60, False)
        made.assert_called_once()

    def test_a_ready_stand_in_is_used_and_one_shelves_are_as_before(self):
        c = self.cache()
        c.begin_frame()
        c.mixed, c.built_last = True, 1
        art.standin("snes", "SNES", cache_dir=c._standin_dir())               # made before: on disk / in memory
        out = c._placeholder(game("b", "snes", "SNES"), 60, False)
        self.assertGreater(out.get_bounding_rect().w, 0)
        c.begin_frame()                                                       # one shape: mixed is off again
        self.assertFalse(c.mixed)
        c.built_last = 1
        with mock.patch.object(art, "standin", wraps=art.standin) as made:
            c._placeholder(game("c", "n64", "N64"), 60, False)
        made.assert_called_once()                                             # as before: the stand-in, whatever else ran

    def test_the_shelf_marks_itself_mixed(self):
        src = (Path(__file__).resolve().parent.parent / "cartshelf" / "shelf_fx.py").read_text(encoding="utf-8")
        self.assertIn('if real or getattr(shelf, "shaped", False):\n        app.renderer.art.mixed = True', src)


class Kept(Tmp):
    def setUp(self):
        super().setUp()
        shell_store.use(self.tmp / "shells")

    def test_the_same_pixels_come_back(self):
        made = art.tinted_cart("gba", 120, (200, 40, 40), "solid")
        shell_store.flush(5)                                          # (the shell-writer's card write)
        self.assertEqual(len(list((self.tmp / "shells").glob("*.rsc"))), 1)
        shells.SHELLS.clear()
        with mock.patch.object(shells, "tint", side_effect=AssertionError("tinted again")):
            back = art.tinted_cart("gba", 120, (200, 40, 40), "solid")
        self.assertEqual(pygame.image.tobytes(back, "RGBA"), pygame.image.tobytes(made, "RGBA"))

    def test_the_key_changes_with_shape_colour_finish_and_picture(self):
        k = ("gba", 120, "#c82828", "solid")
        names = {shell_store.name_for(k), shell_store.name_for(("gbc", 120, "#c82828", "solid")),
                 shell_store.name_for(("gba", 120, "#c82829", "solid")), shell_store.name_for(("gba", 120, "#c82828", "glossy")),
                 shell_store.name_for(("gba", 121, "#c82828", "solid"))}
        self.assertEqual(len(names), 5)
        own = self.tmp / "own"
        own.mkdir()
        pygame.image.save(pygame.Surface((90, 60)), str(own / "gba.png"))
        dirs = list(art._cart_dirs)
        self.addCleanup(art.set_cart_dirs, dirs)
        art.set_cart_dirs([own] + dirs)
        art.set_cart_dirs(dirs)
        shell_store._sigs.clear()
        before = shell_store.name_for(k)
        art.set_cart_dirs([own] + dirs)
        shell_store._sigs.clear()
        self.assertNotEqual(shell_store.name_for(k), before)          # another picture for the shape: other shells

    def test_bounded_least_recently_used_go(self):
        with mock.patch.object(shell_store, "MB", 1):
            for i in range(6):
                surf = pygame.Surface((200, 200), pygame.SRCALPHA)    # 160 KB each
                shell_store.save(("gba", 200 + i, f"#0000{i:02x}", "solid"), surf)
            shell_store.flush(5)
            self.assertLessEqual(shell_store.kept_mb(), 1.0)
            self.assertLessEqual(sum(p.stat().st_size for p in (self.tmp / "shells").glob("*.rsc")), 2**20)

    def test_stale_ones_are_removed(self):
        surf = pygame.Surface((10, 10), pygame.SRCALPHA)
        shell_store.save(("gba", 10, "#000000", "solid"), surf)
        shell_store.flush(5)
        name = shell_store.name_for(("gba", 10, "#000000", "solid"))
        shell_store._index[name][1] -= shell_store.STALE_DAYS + 1
        shell_store._dirty[0] = True
        shell_store._write_index(self.tmp / "shells")
        shell_store.use(self.tmp / "shells")                          # the next start
        self.assertIsNone(shell_store.load(("gba", 10, "#ffffff", "solid")))   # (any load reads the index)
        self.assertFalse((self.tmp / "shells" / name).exists())

    def test_never_written_while_a_game_runs(self):
        c = art.ArtCache(cache_dir=self.tmp / "cache" / "labels")
        self.addCleanup(lambda: c.stop(5))
        c.paused = True
        self.assertTrue(shell_store.PAUSED[0])
        art.tinted_cart("gba", 120, (1, 2, 3), "solid")
        self.assertEqual(list((self.tmp / "cache" / "shells").glob("*.rsc")), [])
        c.paused = False
        self.assertFalse(shell_store.PAUSED[0])

    def test_a_damaged_file_is_made_again(self):
        key = ("gba", 120, "#102030", "solid")
        (self.tmp / "shells").mkdir(parents=True, exist_ok=True)
        (self.tmp / "shells" / shell_store.name_for(key)).write_bytes(b"short")
        self.assertIsNone(shell_store.load(key))
        art.tinted_cart("gba", 120, (16, 32, 48), "solid")            # made (and kept) as if nothing was there

    def damaged(self, change):
        """A kept shell, then its file changed by `change(bytes) -> bytes`: made again (tinted once more), never drawn from it."""
        made = art.tinted_cart("gba", 120, (60, 90, 120), "solid")
        shell_store.flush(5)
        path = next((self.tmp / "shells").glob("*.rsc"))
        path.write_bytes(change(path.read_bytes()))
        shells.SHELLS.clear()
        real, calls = shells.tint, []
        with mock.patch.object(shells, "tint", side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)):
            back = art.tinted_cart("gba", 120, (60, 90, 120), "solid")
        self.assertEqual(len(calls), 1)                                # made again
        self.assertEqual(pygame.image.tobytes(back, "RGBA"), pygame.image.tobytes(made, "RGBA"))
        shell_store.flush(5)
        shells.SHELLS.clear()
        with mock.patch.object(shells, "tint", side_effect=AssertionError("tinted again")):
            art.tinted_cart("gba", 120, (60, 90, 120), "solid")      # and the file written over: whole again

    def test_a_cut_file_is_made_again(self):
        self.damaged(lambda b: b[: len(b) // 2])

    def test_a_file_with_wrong_bytes_is_made_again(self):
        """The right length, other bytes (a bad card): the CRC says so."""
        self.damaged(lambda b: b[:100] + bytes(100) + b[200:])

    def test_zeros_after_a_power_cut_are_made_again(self):
        """The length written, the bytes never: zeros (a card's power cut without the fsync)."""
        self.damaged(lambda b: bytes(len(b)))

    def test_an_old_v1_file_is_never_read(self):
        """05a0d8d's files (no CRC) have other names: a v2 start never reads them, it makes its own."""
        key = ("gba", 120, "#3c5a78", "solid")
        with mock.patch.object(shell_store, "VERSION", 1):
            shell_store._sigs.clear()
            old = shell_store.name_for(key)
        shell_store._sigs.clear()
        self.assertNotEqual(shell_store.name_for(key), old)

    def test_the_bytes_reach_the_card_before_the_name(self):
        from cartshelf import safe_fs
        order = []
        real_fsync, real_replace = os.fsync, safe_fs.replace
        with mock.patch.object(os, "fsync", side_effect=lambda fd: order.append("fsync") or real_fsync(fd)), \
                mock.patch.object(safe_fs, "replace", side_effect=lambda a, b, *r, **k: order.append("rename") or real_replace(a, b)):
            shell_store.save(("gba", 30, "#000009", "solid"), pygame.Surface((20, 20), pygame.SRCALPHA))
        self.assertEqual(order[:2], ["fsync", "rename"])
        self.assertEqual(list((self.tmp / "shells").glob("*.part")), [])

    def test_no_folder_no_files(self):
        shell_store.use(None)
        art.tinted_cart("gba", 120, (9, 9, 9), "solid")
        self.assertFalse((self.tmp / "shells").exists())


class KeptOffTheMainThread(Tmp):
    """SP v5 bench, 2026-12-03: shell_store.save took 164 ms of a 182 ms ports frame on the main thread. Now the pixels are
    copied there and the shell-writer thread writes them to the card."""

    def setUp(self):
        super().setUp()
        shell_store.use(self.tmp / "shells")
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)
        self.addCleanup(lambda: shell_store.PAUSED.__setitem__(0, False))
        self.wrote_on = []
        real = shell_store._write_bytes

        def slow_card(data, path):
            self.wrote_on.append(threading.current_thread().name)
            self.gate.wait(10)
            real(data, path)
        for patcher in (mock.patch.object(shell_store, "_write_bytes", slow_card), mock.patch.object(shell_store, "BACKGROUND", [True])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def kept(self):
        return sorted(p.name for p in (self.tmp / "shells").glob("*.rsc")) if (self.tmp / "shells").exists() else []

    @staticmethod
    def shell(rgb):
        surf = pygame.Surface((50, 40), pygame.SRCALPHA)
        surf.fill((*rgb, 255))
        return surf

    def until(self, check, seconds=5.0):
        end = time.monotonic() + seconds
        while not check() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(check())

    def test_save_returns_before_the_card_write(self):
        key = ("gba", 40, "#010203", "solid")
        surf = self.shell((1, 2, 3))
        t = time.perf_counter()
        self.assertTrue(shell_store.save(key, surf))
        self.assertLess(time.perf_counter() - t, 0.1)                 # the card write (held at the gate) is not waited for
        surf.fill((9, 9, 9, 255))                                     # drawn on afterwards: what is kept is as it was saved
        self.assertEqual(self.kept(), [])
        self.assertEqual(tuple(shell_store.load(key).get_at((0, 0)))[:3], (1, 2, 3))   # meanwhile: from memory
        self.gate.set()
        shell_store.flush(5)
        self.assertEqual(self.kept(), [shell_store.name_for(key)])
        self.assertEqual(self.wrote_on, ["shell-writer"])
        self.assertTrue((self.tmp / "shells" / shell_store.INDEX).is_file())
        self.assertEqual(shell_store._pending, {})
        self.assertEqual(tuple(shell_store.load(key).get_at((0, 0)))[:3], (1, 2, 3))   # and from the card

    def test_a_game_holds_the_writes_until_it_ends(self):
        k1, k2 = ("gba", 40, "#000001", "solid"), ("gba", 40, "#000002", "solid")
        shell_store.save(k1, self.shell((0, 0, 1)))
        shell_store.save(k2, self.shell((0, 0, 2)))
        self.until(lambda: shell_store._writing[0] is not None)      # the first one under way
        shell_store.PAUSED[0] = True                                  # a game starts
        self.gate.set()
        self.until(lambda: shell_store._writing[0] is None)
        time.sleep(0.2)
        self.assertEqual(self.kept(), [shell_store.name_for(k1)])     # the one under way ends; the next waits
        shell_store.flush(5)                                          # (stopping during a game: nothing written, no wait)
        self.assertEqual(len(self.kept()), 1)
        shell_store.PAUSED[0] = False                                 # the game ends
        shell_store.flush(5)
        self.assertEqual(self.kept(), sorted([shell_store.name_for(k1), shell_store.name_for(k2)]))

    def test_waiting_shells_are_bounded(self):
        with mock.patch.object(shell_store, "PENDING_MB", 10000 / 2**20):   # (8008 bytes a shell: one fits)
            self.assertTrue(shell_store.save(("gba", 40, "#000003", "solid"), self.shell((0, 0, 3))))
            self.assertFalse(shell_store.save(("gba", 40, "#000004", "solid"), self.shell((0, 0, 4))))
        self.gate.set()
        shell_store.flush(5)
        self.assertEqual(len(self.kept()), 1)

    def test_stopping_waits_at_most_flush_s(self):
        shell_store.save(("gba", 40, "#000005", "solid"), self.shell((0, 0, 5)))
        t = time.monotonic()
        shell_store.flush(0.2)                                        # the write is held at the gate
        self.assertLess(time.monotonic() - t, 1.0)
        self.assertEqual(self.kept(), [])

    def test_without_background_written_at_once(self):
        self.gate.set()
        with mock.patch.object(shell_store, "BACKGROUND", [False]):
            self.assertTrue(shell_store.save(("gba", 40, "#000006", "solid"), self.shell((0, 0, 6))))
        self.assertEqual(len(self.kept()), 1)
        self.assertEqual(self.wrote_on, [threading.current_thread().name])

    def test_only_the_running_app_writes_on_the_thread(self):
        """Tests and tools build Apps and remove their folders: there save() writes at once. App.run (the device, the PC) and the
        SP bench (as the device) turn the writer on."""
        root = Path(__file__).resolve().parent.parent
        src = (root / "cartshelf" / "shell_store.py").read_text(encoding="utf-8")
        self.assertIn("BACKGROUND = [False]", src)
        app_src = (root / "cartshelf" / "app.py").read_text(encoding="utf-8")
        run = app_src[app_src.index("    def run(self):"):]
        self.assertIn("shell_store.BACKGROUND[0] = True", run[:run.index("while self.running")])
        end = run[run.index("self.renderer.art.stop("):run.index("return self.exit_code")]
        self.assertIn("shell_store.BACKGROUND[0] = False", end)         # and off when it ends: a test running it leaves it off
        bench = root / "tools" / "dev" / "sp_shuffle_bench.py"
        if not bench.is_file():
            return                                    # a private tool, not in this repository
        bench_src = bench.read_text(encoding="utf-8")
        self.assertIn("shell_store.BACKGROUND[0] = True", bench_src[bench_src.index("def make_app"):bench_src.index("PARTS = ")])

    def test_a_new_folder_drops_the_old_ones_waiting(self):
        shell_store.save(("gba", 40, "#000007", "solid"), self.shell((0, 0, 7)))
        shell_store.save(("gba", 40, "#000008", "solid"), self.shell((0, 0, 8)))
        self.until(lambda: shell_store._writing[0] is not None)
        shell_store.use(self.tmp / "other")
        self.gate.set()
        self.until(lambda: shell_store._writing[0] is None)
        shell_store.flush(5)
        self.assertLessEqual(len(self.kept()), 1)                     # at most the one under way; the other never
        self.assertFalse((self.tmp / "other").exists())

class AtTheDeal(Tmp):
    def app(self, paused=False, bg=None):
        theme = SimpleNamespace(cart_games={}, cart_systems={})
        cache = SimpleNamespace(theme=theme, paused=paused, _shell=lambda g, label: ((200, 30, 30), "solid") if g.key != "own" else None)
        notes = []
        a = SimpleNamespace(renderer=SimpleNamespace(art=cache), notify=lambda text, s=0, whole=False: notes.append(text), _headless=False, _bg=bg,
                            notes=notes, render=lambda: None, present=lambda: None)

        def background(label, work, done):
            notes.append(label)
            done(work())
            return True
        a.background = background
        return a

    def test_the_distinct_shells_are_made_behind_the_note(self):
        a = self.app()
        games = [game("x1", "gba"), game("x2", "gba"), game("x3", "nes"), game("own", "n64")]
        with mock.patch.object(shells, "resolve", return_value=("#c81e1e", "solid")):
            want = shuffle_prep.wanted(a, games)
            self.assertEqual(sorted(k[0] for k in want), ["gba", "nes"])      # one per shape + colour; none without a colour
            n = shuffle_prep.prepare(a, games, "4 Ports games shuffled")
        self.assertEqual(n, 2)
        self.assertEqual(a.notes, [shuffle_prep.NOTE, shuffle_prep.NOTE, "4 Ports games shuffled"])
        self.assertTrue(all(k in shells.SHELLS.items for k in want))

    def test_headless_makes_them_inline(self):
        a = self.app()
        a._headless = True
        a.background = mock.Mock(side_effect=AssertionError("no thread in a headless run"))
        with mock.patch.object(shells, "resolve", return_value=("#c81e1e", "solid")):
            self.assertEqual(shuffle_prep.prepare(a, [game("x1", "gba")], "done"), 1)
        self.assertEqual(a.notes, [shuffle_prep.NOTE, "done"])

    def test_nothing_to_make_just_the_note(self):
        a = self.app()
        with mock.patch.object(shells, "resolve", return_value=("original", "solid")):
            self.assertEqual(shuffle_prep.prepare(a, [game("x1")], "1 Ports game shuffled"), 0)
        self.assertEqual(a.notes, ["1 Ports game shuffled"])

    def test_not_while_a_game_runs_or_a_job_is_busy(self):
        for a in (self.app(paused=True), self.app(bg={"label": "Connecting"})):
            with mock.patch.object(shells, "resolve", return_value=("#c81e1e", "solid")):
                self.assertEqual(shuffle_prep.prepare(a, [game("x1")], "done"), 0)
            self.assertEqual(a.notes, ["done"])


if __name__ == "__main__":
    unittest.main()
