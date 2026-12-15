"""P4 (owner 2026-12-05: "unused + over 7 days unless it is used by another cart shape"): the handheld's label cache loses the fitted
labels no game uses in any shape it can take, once they are over 7 days old. A dry run first (one log line); only CartShelf's own
label folder, only label names, nothing while a game runs, at most TIDY_MAX a start, nothing when many pictures can't be read.
Made-up games and pictures only."""
import copy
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
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, scale, shapes  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

DAY = 86400


class Base(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((10, 10))
        self.addCleanup(pygame.quit)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.labels = self.root / "cache" / "labels"
        self.labels.mkdir(parents=True)
        self.c = art.ArtCache(theme=Theme(), cache_dir=self.labels)
        self.addCleanup(lambda: setattr(self.c, "paused", False))     # (shell_store.PAUSED is a module's)
        self.addCleanup(self.c.stop, 5.0)
        self.n = 0

    def picture(self, w, h):
        self.n += 1
        path = self.root / f"pic{self.n}.png"
        s = pygame.Surface((w, h))
        s.fill((self.n * 40 % 255, 90, 120))
        pygame.image.save(s, str(path))
        return path

    def game(self, sid, pictures):
        """A made-up game of `sid` with its pictures (kind, path), the first one its label."""
        self.n += 1
        return SimpleNamespace(key=f"{sid}:g{self.n}", title=f"G{self.n}", system=BY_ID[sid], choices=tuple(pictures),
                               label=pictures[0][1], label_kind=pictures[0][0], path=self.root / f"g{self.n}.rom",
                               cart_image=None, video=None)

    def file(self, name, days_old):
        path = self.labels / name
        path.write_bytes(b"x" * 1000)
        t = time.time() - days_old * DAY
        os.utime(path, (t, t))
        return path

    def key_in(self, game, media):
        """The label file `game` shows in `media`, made the way the app shapes it (shapes.apply)."""
        g = copy.copy(game)
        base = shapes.base_of(game.system)
        g.system = shapes.system_in(base, media)
        shapes._pictures_for(self.c.theme, g, media, media != base.media)
        return self.c.cache_path(*self.c._label_args(g)).name


class TodayFiles(Base):
    def test_a_flexible_game_keeps_its_label_for_every_shape(self):
        port = self.game("ports", [("box", self.picture(60, 90)), ("screenshot", self.picture(120, 60))])
        keep, pictured, unreadable = self.c._today_files([port])
        self.assertEqual((pictured, unreadable), (1, 0))
        for media in ("port", "snes", "gba", "nds", "disc"):
            self.assertIn(self.key_in(port, media), keep, media)
        self.assertGreater(len(keep), 5)
        self.assertIs(port.system, BY_ID["ports"])                      # the game itself is never changed
        self.assertNotIn("_choices0", port.__dict__)

    def test_a_consoles_own_game_has_one(self):
        gba = self.game("gba", [("label", self.picture(60, 40))])
        keep, pictured, _ = self.c._today_files([gba])
        self.assertEqual(keep, {self.key_in(gba, "gba")})
        self.assertEqual(pictured, 1)

    def test_a_shape_picked_in_the_cart_editor_counts(self):
        port = self.game("ports", [("box", self.picture(60, 90))])
        self.c.theme.cart_games = {port.key: {"shape": "pcb"}}       # (whatever shapes.choices offers, a stored one too)
        keep, _, _ = self.c._today_files([port])
        self.assertIn(self.key_in(port, "pcb"), keep)


class Tidy(Base):
    def setUp(self):
        super().setUp()
        self.gba = self.game("gba", [("label", self.picture(60, 40))])
        self.port = self.game("ports", [("box", self.picture(60, 90)), ("screenshot", self.picture(120, 60))])
        self.games = [self.gba, self.port]
        keep, _, _ = self.c._today_files(self.games)
        self.today = [self.file(name, 30) for name in sorted(keep)]                 # today's, however old
        self.other_shape = self.labels / self.key_in(self.port, "snes")
        self.assertTrue(self.other_shape.exists())                                  # (one of today's: another shape)
        self.old = self.file("a" * 32 + ".rsc", 8)                                  # unused, 8 days
        self.new = self.file("b" * 32 + ".rsc", 3)                                  # unused, 3 days
        self.others = [self.file("c" * 32 + ".png", 30), self.file("snes-SNES-" + "d" * 32 + ".rsc", 30),
                       self.file("E" * 32 + ".rsc", 30), self.file("f" * 31 + ".rsc", 30)]
        sub = self.labels / ("9" * 32 + ".rsc")
        sub.mkdir()                                                                 # a folder with a label's name
        self.others.append(sub)

    def tidy(self, mode="on"):
        with mock.patch.object(art.ArtCache, "TIDY_LABELS", mode), self.assertLogs("cartshelf.art", "INFO") as logs:
            self.c._tidy_labels(self.games)
        return [l.split(":", 2)[2] for l in logs.output]

    def left(self):
        return all(p.exists() for p in self.today + self.others + [self.new])

    def test_the_dry_run_removes_nothing_and_says_what_would_go(self):
        self.assertEqual(self.tidy("dry"), [f"label cache: 1 files (0.0 MB) would be removed; {len(self.today) + 1} kept"])
        self.assertTrue(self.old.exists())
        self.assertTrue(self.left())

    def test_the_release_removes(self):
        self.assertEqual(art.ArtCache.TIDY_LABELS, "on")                          # on: the owner saw the SP's dry line and said yes (2026-12-05)
        self.assertEqual(art.ArtCache.TIDY_DAYS, 7)

    def test_on_only_the_old_unused_label_goes(self):
        self.assertEqual(self.tidy(), [f"label cache: removed 1 files (0.0 MB); {len(self.today) + 1} kept"])
        self.assertFalse(self.old.exists())
        self.assertTrue(self.left())                                                # today's (every shape), the recent one, others

    def test_at_most_tidy_max_a_start(self):
        more = [self.file(f"{i:x}" * 32 + ".rsc", 9) for i in range(1, 5)]        # (1111..., 2222...: label names)
        with mock.patch.object(art.ArtCache, "TIDY_MAX", 2):
            lines = self.tidy()
        self.assertTrue(lines[0].endswith("; 3 left for the next start"), lines)
        self.assertEqual(sum(not p.exists() for p in more + [self.old]), 2)

    def test_unreadable_pictures_stop_it(self):
        many = [self.game("gba", [("label", self.root / f"gone{i}.png")]) for i in range(3)]   # pictures that aren't there
        self.games += many
        self.assertEqual(self.tidy(), ["label cache: not tidied (3 of 5 games' pictures unreadable)"])
        self.assertTrue(self.old.exists())

    def test_not_where_a_keeper_tidies_nor_at_another_art_size(self):
        self.c.keeper = mock.Mock()
        with mock.patch.object(art.ArtCache, "TIDY_LABELS", "on"):
            self.c._tidy_labels(self.games)
        self.c.keeper = None
        with mock.patch.object(art.ArtCache, "TIDY_LABELS", "on"), mock.patch.object(scale, "ART", scale.Art(440, 412, 160)):
            self.c._tidy_labels(self.games)
        self.assertTrue(self.old.exists())

    def test_only_its_own_folder(self):
        beside = self.root / "cache" / ("a" * 32 + ".rsc")
        beside.write_bytes(b"x")
        os.utime(beside, (time.time() - 30 * DAY,) * 2)
        self.tidy()
        self.assertTrue(beside.exists())

    def test_stopped_it_removes_nothing(self):
        self.c._stop.set()
        with mock.patch.object(art.ArtCache, "TIDY_LABELS", "on"):
            self.c._tidy_labels(self.games)
        self.assertTrue(self.old.exists())

    def test_a_game_running_holds_the_removing(self):
        self.c.paused = True
        t = threading.Thread(target=self.tidy)
        t.start()
        time.sleep(0.4)
        self.assertTrue(self.old.exists())                                          # the card is the game's
        self.c.paused = False
        t.join(5)
        self.assertFalse(self.old.exists())


class OnThePrepThread(Base):
    def test_once_a_start_after_a_full_pass(self):
        g = self.game("gba", [("label", self.picture(60, 40))])
        with mock.patch.object(art.ArtCache, "_tidy_labels") as tidy:
            self.c.start_prep([g])
            end = time.monotonic() + 10
            while not tidy.called and time.monotonic() < end:
                time.sleep(0.05)
            time.sleep(2.5)                                                         # (the thread rests 2 s a round)
            self.c.stop(5.0)
        tidy.assert_called_once()
        self.assertEqual([x.key for x in tidy.call_args.args[0]], [g.key])
        self.assertIn(g.key, self.c._prep_done)                                     # after the pass


if __name__ == "__main__":
    unittest.main()
