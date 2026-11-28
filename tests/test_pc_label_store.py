"""PC: the label cache's keeper (pc/label_store.py, owner 2026-11-23). Only made-up folders; nothing else may ever be touched."""
import hashlib
import json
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

from cartshelf import art, scale  # noqa: E402
from cartshelf.pc import label_store as ls  # noqa: E402

DAY = 86400.0


def name(n) -> str:
    return hashlib.md5(str(n).encode()).hexdigest() + ".rsc"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.labels = self.root / "cache" / "labels"
        self.labels.mkdir(parents=True)
        self.now = 1_800_000_000.0
        self.used, self.space = set(), 10 ** 12

    def put(self, n, days=0.0, size=100) -> Path:
        path = self.labels / name(n)
        path.write_bytes(b"x" * size)
        self.age(path, days)
        return path

    def age(self, path, days):
        os.utime(path, (self.now - days * DAY,) * 2)

    def keeper(self, size=440):
        return ls.Keeper(self.labels, size, lambda: set(self.used) | {"none.rsc"}, clock=lambda: self.now, free=lambda p: self.space)

    def settled(self, size=440, days=100):
        """A keeper whose pictures got their size `days` ago."""
        (self.root / "cache" / ls.SIZES).write_text(json.dumps({"size": size, "since": self.now - days * DAY}), encoding="utf-8")
        return self.keeper(size)

    def tidy(self, k, times=100):
        gone = 0
        for _ in range(times):
            n = k.tidy()
            if not n:
                break
            self.assertLessEqual(n, ls.BATCH)
            gone += n
        return gone

    def left(self):
        return sorted(p.name for p in self.labels.iterdir())


class LeftOver(Base):
    def test_the_old_size_goes_at_once_what_is_used_stays(self):
        old = [self.put(f"old{i}", days=1) for i in range(12)]
        self.now += 60
        k = self.keeper()                                    # the first run at the new size
        self.now += 60
        new = [self.put(f"new{i}") for i in range(7)]
        kept = old[0]
        self.used = {p.name for p in new[:5]} | {kept.name}
        self.assertEqual(self.tidy(k), 11)
        self.assertEqual(self.left(), sorted(p.name for p in [kept, *new]))          # new ones nobody uses now: their 14 days

    def test_fourteen_days(self):
        k = self.settled()
        young, oldish, used = self.put("a", 13.9), self.put("b", 14.1), self.put("c", 60)
        self.used = {used.name}
        self.assertEqual(self.tidy(k), 1)
        self.assertEqual(self.left(), sorted([young.name, used.name]))

    def test_reading_keeps_it_and_marks_once_a_day(self):
        k = self.settled()
        path = self.put("a", 20)
        k.read(path)
        self.assertAlmostEqual(path.stat().st_mtime, self.now, delta=2)
        self.assertEqual(self.tidy(k), 0)
        fresh = self.put("b", 0.5)
        was = fresh.stat().st_mtime
        with mock.patch("os.utime") as touch:
            k.read(fresh)                                    # under a day: not written to
            k.read(path)                                     # once a run
            self.assertFalse(touch.called)
        self.assertEqual(fresh.stat().st_mtime, was)
        k.read(self.labels / name("not there"))              # gone meanwhile: nothing happens

    def test_a_run_of_weeks_marks_every_day(self):
        k = self.settled()
        path = self.put("a", 3)
        for _ in range(21):
            k.read(path)
            self.assertLess(self.now - path.stat().st_mtime, 1.1 * DAY)
            self.now += 1.01 * DAY
        with mock.patch("os.stat", wraps=os.stat) as look:
            k.read(path)
            k.read(path)
            self.assertEqual(look.call_count, 1)             # once a day, not at every picture

    def test_nothing_to_do_looks_once_an_hour(self):
        k = self.settled()
        self.used = {self.put("a", 1).name}
        with mock.patch("os.scandir", wraps=os.scandir) as scan:
            for _ in range(1800):                            # an hour of the preparation's 2 s
                self.assertEqual(k.tidy(), 0)
                self.now += 2
            self.assertEqual(scan.call_count, 1)
            self.put("b", 30)
            self.assertEqual(k.tidy(), 1)                    # the next one sees it
            self.assertGreater(scan.call_count, 1)

    def test_the_size_is_remembered(self):
        self.put("a", 1)
        self.keeper()
        since = json.loads((self.root / "cache" / ls.SIZES).read_text(encoding="utf-8"))["since"]
        self.now += 5 * DAY
        self.assertEqual(self.keeper().since, since)         # the next start
        self.assertEqual(self.keeper(632).since, self.now)   # another size (another canvas)
        (self.root / "cache" / ls.SIZES).write_text("[]", encoding="utf-8")
        self.assertEqual(self.keeper().since, self.now)

    def test_another_games_size_while_it_runs(self):
        self.used = {name("a0"), name("a1")}
        for n in ("a0", "a1"):
            self.put(n, 2)
        k = self.settled(336)
        self.assertEqual(self.tidy(k), 0)
        self.now += 60
        k.resized(388)
        self.now += 60
        self.put("b0")
        self.used = {name("b0")}
        self.assertEqual(self.tidy(k), 2)                    # at once: no hour's rest, no old list
        self.assertEqual(self.left(), [name("b0")])
        self.assertEqual(json.loads((self.root / "cache" / ls.SIZES).read_text(encoding="utf-8"))["size"], 388)
        self.assertEqual(self.keeper(388).since, k.since)

    def test_another_games_size_while_the_list_is_made(self):
        k = self.settled(336)
        self.put("b0", 5)

        def keys():
            if k.size == 336:
                k.resized(388)                               # the main thread, in the middle of it
                return {name("a0")}
            return {name("b0")}
        k.keys = keys
        self.assertEqual(k.tidy(), 0)
        self.assertIsNone(k.rest)
        self.assertEqual(self.tidy(k), 0)
        self.assertEqual(self.left(), [name("b0")])

    def test_not_remembered_means_nothing_counts_as_old(self):
        self.put("a", 1)
        with mock.patch.object(Path, "write_text", side_effect=OSError(28, "full")):
            k = self.keeper()
        self.assertEqual(self.tidy(k), 0)

    def test_an_empty_library_removes_nothing(self):
        self.put("a", 100)
        k = ls.Keeper(self.labels, 440, set, clock=lambda: self.now, free=lambda p: self.space)
        self.now += 100 * DAY
        self.assertEqual(self.tidy(k), 0)


class Strangers(Base):
    def test_nothing_else_is_ever_touched(self):
        k = self.settled(days=1)
        hexa = "0123456789abcdef" * 2
        for rel in ("art.png", f"{hexa}.png", f"{hexa}.part", f"{hexa[:-1]}.rsc", f"{hexa}0.rsc", f"{hexa.upper()}.rsc", f"{hexa}.rsc.bak", "readme.rsc"):
            p = self.labels / rel
            p.write_bytes(b"keep")
            self.age(p, 400)
        folder = self.labels / name("folder")
        folder.mkdir()
        (folder / name("inside")).write_bytes(b"keep")
        self.age(folder / name("inside"), 400)
        sub = self.labels / "sub"
        sub.mkdir()
        (sub / name("deeper")).write_bytes(b"keep")
        for rel in ("labels", "boxart", "cartphotos", "backups", "unreadable"):
            d = self.root / rel
            d.mkdir()
            (d / name(rel)).write_bytes(b"keep")
            self.age(d / name(rel), 400)
        standin = self.root / "cache" / "standins"
        standin.mkdir()
        (standin / name("standin")).write_bytes(b"keep")
        before = {str(p): (p.read_bytes() if p.is_file() else None) for p in self.root.rglob("*")}
        mine = self.put("mine", 400)
        self.assertEqual(self.tidy(k), 1)
        self.assertFalse(mine.exists())
        self.assertEqual({str(p): (p.read_bytes() if p.is_file() else None) for p in self.root.rglob("*")}, before)

    def test_links_are_not_followed(self):
        k = self.settled(days=1)
        outside = self.root / "outside"
        outside.mkdir()
        target = outside / name("x")
        target.write_bytes(b"keep")
        try:
            os.symlink(target, self.labels / name("link"))
        except OSError:
            self.skipTest("no links here")
        self.assertEqual(self.tidy(k), 0)
        self.assertTrue(target.exists() and (self.labels / name("link")).is_symlink())

    def test_a_folder_that_is_a_link_is_left_alone(self):
        import subprocess
        real = self.root / "elsewhere"
        real.mkdir()
        (real / name("x")).write_bytes(b"keep")
        self.labels.rmdir()
        if os.name == "nt":                                  # a junction needs no rights
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.labels), str(real)], check=True, capture_output=True)
        else:
            os.symlink(real, self.labels)
        k = self.settled(days=0)
        self.now += 100 * DAY
        self.assertEqual(self.tidy(k), 0)
        self.assertTrue((real / name("x")).exists())
        if os.name == "nt":
            os.rmdir(self.labels)                            # the junction only
        else:
            os.unlink(self.labels)

    def test_a_file_held_open_and_one_used_meanwhile_stay(self):
        k = self.settled()
        held, used, gone = self.put("a", 50), self.put("b", 49), self.put("c", 48)
        real = os.unlink

        def unlink(path, *a, **kw):
            if Path(path) == held:
                raise PermissionError(13, "in use")
            real(path, *a, **kw)
        k._look()
        self.age(used, 0)                                    # read after the look
        with mock.patch("os.unlink", unlink):
            self.tidy(k)
        self.assertEqual(self.left(), sorted([held.name, used.name]))
        self.assertFalse(gone.exists())

    def test_no_folder_at_all(self):
        k = ls.Keeper(self.root / "nothing" / "labels", 440, lambda: {"x"}, clock=lambda: self.now, free=lambda p: self.space)
        self.assertEqual(k.tidy(), 0)
        self.assertTrue(k.room())


class Cap(Base):
    def setUp(self):
        super().setUp()
        for what, v in (("CAP", 10_000), ("FREE", 5000)):
            p = mock.patch.object(ls, what, v)
            p.start()
            self.addCleanup(p.stop)

    def test_above_it_the_longest_unused_go_down_to_nine_tenths(self):
        k = self.settled()
        files = [self.put(i, days=1 + (20 - i) * 0.1, size=1000) for i in range(12)]
        self.used = {f.name for f in files}                  # all of the library
        gone = self.tidy(k)
        self.assertEqual(self.left(), sorted(f.name for f in files[gone:]))
        self.assertLessEqual(sum(p.stat().st_size for p in self.labels.iterdir()), 9000)
        self.assertGreaterEqual(sum(p.stat().st_size for p in self.labels.iterdir()), 9000 - ls.BATCH * 1000)
        self.assertEqual(k.tidy(), 0)                        # and no further

    def test_up_to_it_nothing_goes(self):
        k = self.settled()
        files = [self.put(i, days=1, size=1000) for i in range(10)]
        self.used = {f.name for f in files}
        self.assertEqual(self.tidy(k), 0)

    def test_the_preparation_stops_at_nine_tenths_or_a_full_disk(self):
        k = self.settled()
        self.assertTrue(k.room())
        for i in range(8):
            self.put(i, size=1000)
            k.wrote(1000)
        self.assertTrue(k.room())
        k.wrote(1000)
        self.assertFalse(k.room())
        k2 = self.settled()
        self.space = 4999
        self.assertFalse(k2.room())
        self.space = 5001
        self.assertTrue(k2.room())

    def test_it_never_makes_and_drops_the_same_ones(self):
        """Prepared up to 90 %, removed above 100 % only: at rest nothing moves."""
        k = self.settled()
        n = 0
        while k.room() and n < 50:
            self.used.add(self.put(n, size=1000).name)
            k.wrote(1000)
            n += 1
        self.now += 120
        self.assertEqual((n, self.tidy(k)), (9, 0))


class InTheArt(Base):
    """art.ArtCache tells it; without one (handheld, Android) nothing changes."""

    def setUp(self):
        super().setUp()
        pygame.init()
        pygame.display.set_mode((10, 10))
        art.reset_fonts()
        self.addCleanup(pygame.quit)

    def game(self, n):
        from types import SimpleNamespace
        from cartshelf.systems import BY_ID
        pic = self.root / f"{n}.png"
        s = pygame.Surface((60, 40))
        s.fill((n * 40 % 255, 90, 120))
        pygame.image.save(s, str(pic))
        return SimpleNamespace(key=f"gba:{n}", title=f"G{n}", system=BY_ID["gba"], choices=(("label", pic),), label=pic, path=self.root / "x.gba",
                               cart_image=None, video=None)

    def test_read_and_wrote_are_told(self):
        c = art.ArtCache(cache_dir=self.labels)
        c.keeper = mock.Mock()
        pic = self.game(1).label
        first = c._label(pic, 50, 30, "gba", None)
        c.keeper.wrote.assert_called_once_with(8 + 50 * 30 * 4)
        self.assertFalse(c.keeper.read.called)
        c._label(pic, 50, 30, "gba", None)
        c.keeper.read.assert_called_once()
        self.assertEqual(c.keeper.read.call_args.args[0].name, self.left()[0])
        self.assertEqual(first.get_size(), (50, 30))
        c.keeper = None
        c._label(pic, 50, 30, "gba", None)

    def test_used_files_are_the_kept_ones(self):
        c = art.ArtCache(cache_dir=self.labels)
        games = [self.game(n) for n in range(3)]
        with mock.patch.object(c, "_label_args", lambda g: (g.label, 50, 30, "gba", None)):
            c._prep_games = games
            for g in games:
                c._label(*c._label_args(g))
            self.assertEqual(c.used_files(), set(self.left()))

    def prep(self, keeper, games, seconds=3.0):
        """The preparation thread's loop, until it has nothing left twice."""
        c = art.ArtCache(cache_dir=self.labels)
        c.keeper = keeper
        c._prep_games = games
        rests, me, real = [], threading.current_thread(), time.sleep

        class Done(Exception):
            pass

        def sleep(s):
            if threading.current_thread() is not me:             # another test's thread (time.sleep is everybody's): as ever
                real(s)
            elif s >= 2.0:
                rests.append(s)
                if len(rests) > 2:
                    raise Done
        with mock.patch.object(c, "_label_args", lambda g: (g.label, 50, 30, "gba", None)), mock.patch.object(time, "sleep", sleep):
            with self.assertRaises(Done):
                c._prep_run()
        return c

    def test_it_tidies_only_when_everything_is_made(self):
        games = [self.game(n) for n in range(4)]
        seen = []
        keeper = mock.Mock(room=lambda: True)
        keeper.tidy.side_effect = lambda: seen.append(len(self.left())) or 0
        self.prep(keeper, games)
        self.assertEqual(seen, [4, 4, 4])

    def test_no_room_makes_none_ahead(self):
        keeper = mock.Mock(room=lambda: False)
        self.prep(keeper, [self.game(n) for n in range(4)])
        self.assertEqual(self.left(), [])

    def test_what_had_no_room_is_made_once_there_is(self):
        room = [False]
        keeper = mock.Mock(room=lambda: room[0])
        gone = iter((5, 0))

        def tidy():
            n = next(gone, 0)
            room[0] = n == 0
            return n
        keeper.tidy.side_effect = tidy
        self.prep(keeper, [self.game(n) for n in range(4)])
        self.assertEqual(len(self.left()), 4)

    def test_no_room_at_all_goes_over_them_once(self):
        keeper = mock.Mock(room=mock.Mock(return_value=False))
        keeper.tidy.return_value = 0
        self.prep(keeper, [self.game(n) for n in range(4)])
        self.assertEqual(keeper.room.call_count, 4 + 3)      # each game once, each rest once

    def test_another_games_size_prepares_and_tells(self):
        c = art.ArtCache(cache_dir=self.labels)
        c.keeper, c._prep_done = mock.Mock(), {"gba:1"}
        other = c.tall + 8                                   # (an App of another test may have left its size)
        c.begin_frame()
        self.assertEqual(c._prep_done, {"gba:1"})
        self.assertFalse(c.keeper.resized.called)
        with mock.patch.object(art, "base_h", lambda media="port": other):
            c.begin_frame()
            c.begin_frame()
        c.keeper.resized.assert_called_once_with(other)
        self.assertEqual(c._prep_done, set())

    def test_a_fault_in_it_ends_only_the_tidying(self):
        keeper = mock.Mock(room=lambda: True)
        keeper.tidy.side_effect = ZeroDivisionError
        c = self.prep(keeper, [self.game(1)])
        self.assertIsNone(c.keeper)
        self.assertEqual(len(self.left()), 1)

    def test_not_while_a_game_runs(self):
        c = art.ArtCache(cache_dir=self.labels)
        c.keeper, c.paused, c._prep_games = mock.Mock(), True, []

        class Done(Exception):
            pass
        naps, me, real = iter((None, Done)), threading.current_thread(), time.sleep

        def sleep(s):
            if threading.current_thread() is not me:
                real(s)
            elif next(naps) is Done:
                raise Done
        with mock.patch.object(time, "sleep", sleep):
            with self.assertRaises(Done):
                c._prep_run()
        self.assertFalse(c.keeper.tidy.called)

    def test_another_threads_sleep_counts_for_nothing_here(self):
        """(The suite on 0.9.0: a preparation left over from another test got this one's Done.)"""
        naps, stop = [], threading.Event()

        def other():
            while not stop.is_set():
                time.sleep(2.0 if len(naps) < 3 else 0.01)
                naps.append(1)
        t = threading.Thread(target=other, daemon=True)
        slow = time.sleep
        with mock.patch.object(time, "sleep", lambda s: slow(min(s, 0.01))):            # (its two seconds are short ones)
            t.start()
            self.test_it_tidies_only_when_everything_is_made()
            stop.set()
            t.join(2)
        self.assertFalse(t.is_alive())

    def test_only_the_pc_with_taller_pictures_has_one(self):
        src = (Path(art.__file__).parent / "app.py").read_text(encoding="utf-8")
        self.assertIn('if build == "pc" and scale.ART != scale.OLD and', src)
        self.assertIsNone(art.ArtCache().keeper)


if __name__ == "__main__":
    unittest.main()
