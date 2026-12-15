"""Free up space (owner's pick "New page + trash", 2026-12-05): A on System Information > Storage lists the biggest games from
the last count; A on one is trash_pages' Move to trash and the page comes back without it; the trash is its last row.
Also the count's parts of it: cluster rounding, cache/ + consoles/ as CartShelf, the kept game files. Temporary folders only."""
import json
import os
import sys
import contextlib
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import romdelete, storage_clean as sc, storage_view as sv, trash_pages as tp  # noqa: E402
from cartshelf.systems import SYSTEMS  # noqa: E402
from tests import temp_dirs  # noqa: E402
from tests.test_storage_view import made_up_disk  # noqa: E402
from tests.test_trash_pages import Base  # noqa: E402

BY = {s.id: s for s in SYSTEMS}


@contextlib.contextmanager
def folder(test):
    """A made-up folder of the test's own (temp_dirs.own: removed after the test, even while a writer finishes)."""
    yield str(temp_dirs.own(test))


def put(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


class Cluster(unittest.TestCase):
    """cluster_of with a made-up statvfs (storage_view's own `os` name only, never the real disk)."""

    def test_the_cluster_is_the_filesystem_s_fragment_size(self):
        with mock.patch.object(sv, "os", NS(statvfs=lambda p: NS(f_frsize=131072))):
            self.assertEqual(sv.cluster_of("/userdata"), 131072)

    def test_none_where_it_can_t_be_told(self):
        with mock.patch.object(sv, "os", NS()):                                       # (Windows: no statvfs)
            self.assertEqual(sv.cluster_of("C:/"), 0)

        def broken(p):
            raise OSError(5, "no")
        with mock.patch.object(sv, "os", NS(statvfs=broken)):
            self.assertEqual(sv.cluster_of("/gone"), 0)


class Count(unittest.TestCase):
    def setUp(self):
        made_up_disk(self)

    def test_lengths_round_up_to_the_cluster_only_without_blocks(self):
        st = NS(st_size=1000, st_blocks=0)
        self.assertEqual(sv.on_disk(st), 1000)
        self.assertEqual(sv.on_disk(st, 131072), 131072)
        self.assertEqual(sv.on_disk(NS(st_size=131073, st_blocks=0), 131072), 262144)
        self.assertEqual(sv.on_disk(NS(st_size=0, st_blocks=0), 131072), 0)          # an empty file takes no cluster
        self.assertEqual(sv.on_disk(NS(st_size=1000, st_blocks=8), 131072), 4096)     # blocks given: as they are

    def test_cache_and_consoles_are_cartshelf(self):
        self.assertNotIn("cache", sv.APP_ART)
        self.assertNotIn("consoles", sv.APP_ART)
        with folder(self) as tmp:
            d = Path(tmp)
            put(d / "data" / "cache" / "blur" / "a.raw", 70)
            put(d / "data" / "consoles" / "gba.png", 30)
            put(d / "data" / "labels" / "gba" / "a.png", 5)
            counts = {k: 0 for k in sv.COUNTED}
            roots = sv.plan(d / "roms", d / "data")
            skip = {sv._norm(p) for p, _ in roots}
            with mock.patch.object(sv, "size_of", lambda st: st.st_size):
                for p, k in roots:
                    if p.is_dir():
                        sv.walk(p, k, counts, skip=skip - {sv._norm(p)})
            self.assertEqual((counts["cartshelf"], counts["art"]), (100, 5))

    def test_the_walk_keeps_big_game_files_and_what_the_lists_name(self):
        with folder(self) as tmp:
            roms = Path(tmp) / "roms"
            put(roms / "psx" / "Echo (Track 1).bin", 3000)
            put(roms / "psx" / "Echo (Track 2).bin", 10)                   # small: not kept by name
            (roms / "psx" / "Echo.cue").write_text('FILE "Echo (Track 1).bin" BINARY\nFILE "Echo (Track 2).bin" BINARY\n')
            put(roms / "psx" / "images" / "Echo.png", 5000)                # art, never a game file
            put(roms / ".cartshelf-trash" / "x" / "files" / "0001.trashed", 9000)    # the trash: counted, not kept
            games, systems, counts = {"files": {}, "lists": {}}, {}, {}
            with mock.patch.object(sv, "BIG_FILE", 1000), mock.patch.object(sv, "size_of", lambda st: st.st_size):
                sv.walk(roms, "games", counts, systems=systems, games=games, cluster=4096)
            self.assertEqual(games["files"], {"psx/echo (track 1).bin": 4096, "psx/echo.cue": 4096})
            self.assertEqual(games["lists"], {"psx/echo.cue": ["Echo (Track 1).bin", "Echo (Track 2).bin"]})
            self.assertEqual(systems, {"psx": 3 * 4096})
            self.assertEqual(counts["games"], 3 * 4096 + 12288)            # (9000 in 4 KiB clusters)

    def test_the_scanner_keeps_them_beside_its_count_and_reads_them_once(self):
        with folder(self) as tmp:
            roms, data = Path(tmp) / "roms", Path(tmp) / "data"
            put(roms / "gba" / "Big.gba", 2 << 20)
            put(roms / "gba" / "Small.gba", 10)
            cache = data / "cache" / sv.CACHE_NAME
            s = sv.Scanner(sv.plan(roms, data), roms, cache, nap=0, clock=lambda: 1000.0)
            self.assertIsNone(s.games())                                   # no count yet
            s.start()
            s.join(10)
            got = s.games()
            self.assertEqual(set(got["files"]), {"gba/big.gba"})
            self.assertEqual((got["at"], got["root"]), (1000.0, str(roms)))
            self.assertIs(s.games(), got)                                  # read once
            again = sv.Scanner(sv.plan(roms, data), roms, cache)
            self.assertEqual(again.games()["files"], got["files"])        # from the files, nothing counted
            kept = json.loads(cache.read_text())
            kept["at"] = 5.0
            cache.write_text(json.dumps(kept))                             # a count without its game files: none
            self.assertIsNone(sv.Scanner(sv.plan(roms, data), roms, cache).games())

    def test_only_the_biggest_are_kept(self):
        with folder(self) as tmp:
            s = sv.Scanner([], tmp, Path(tmp) / "cache" / sv.CACHE_NAME)
            files = {f"gba/{i}.gba": i for i in range(1, 11)} | {"psx/a.cue": 1}
            with mock.patch.object(sv, "MOST_FILES", 3):
                s._save_games({"files": files, "lists": {"psx/a.cue": ["a.bin"]}}, 1.0, tmp)
            got = json.loads((Path(tmp) / "cache" / sv.GAMES_NAME).read_text())
            self.assertEqual(got["files"], {"gba/10.gba": 10, "gba/9.gba": 9, "gba/8.gba": 8, "psx/a.cue": 1})


class Sizes(unittest.TestCase):
    DATA = {"root": "", "at": 1.0,
            "files": {"psx/a/a (disc 1).cue": 1, "psx/a/a (disc 1).bin": 600, "psx/a/a (disc 2).bin": 500, "psx/a.m3u": 1,
                      "psx/a/a (disc 2).cue": 1, "gba/big.gba": 900, "gba/small.gba": 0, "psx/loop.m3u": 1},
            "lists": {"psx/a.m3u": ["a/A (Disc 1).cue", "a\\A (Disc 2).cue", "../../etc/passwd"],
                      "psx/a/a (disc 1).cue": ["A (Disc 1).bin"], "psx/a/a (disc 2).cue": ["A (Disc 2).bin"],
                      "psx/loop.m3u": ["loop.m3u"]}}

    def test_a_list_adds_up_what_it_names_through_lists(self):
        self.assertEqual(sc.measure("psx/a.m3u", self.DATA), (1103, 5))
        self.assertEqual(sc.measure("psx/a/a (disc 1).cue", self.DATA), (601, 2))
        self.assertEqual(sc.measure("psx/loop.m3u", self.DATA), (1, 1))                # names itself: once
        self.assertEqual(sc.measure("gba/missing.gba", self.DATA), (0, 1))

    def test_biggest_first_only_games_that_may_move(self):
        with folder(self) as tmp:
            root = Path(tmp)
            g = lambda key, rel, sid, title: NS(key=key, path=root / rel, system=BY[sid], title=title)  # noqa: E731
            games = [g("psx:a.m3u", "psx/a.m3u", "psx", "Alpha"), g("gba:big", "gba/Big.gba", "gba", "Big"),
                     g("gba:small", "gba/small.gba", "gba", "Small"),
                     g("fbneo:sf2", "fbneo/sf2.zip", "fbneo", "Arcade"),               # arcade sets: never moved
                     NS(key="steam:1", path=root / "x", system=BY["gba"], title="Store", uri="steam://1"),
                     g("psx:a.m3u", "psx/a.m3u", "psx", "Alpha")]                     # (on two shelves)
            data = dict(self.DATA, root=str(root), files=dict(self.DATA["files"], **{"fbneo/sf2.zip": 5000}))
            app = NS(all_games=lambda: games, cfg=NS(roms_dir=root))
            got = sc.biggest(app, data)
            self.assertEqual([(s, n, x.title) for s, n, x in got], [(1103, 5, "Alpha"), (900, 1, "Big")])
            self.assertEqual(len(sc.biggest(app, data, most=1)), 1)

    def test_last_played_words(self):
        now = time.mktime((2026, 12, 5, 12, 0, 0, 0, 0, -1))
        self.assertEqual(sc.ago(None, now), "never")
        self.assertEqual(sc.ago(now - 3600, now), "today")
        self.assertEqual(sc.ago(now - 86400, now), "yesterday")
        self.assertEqual(sc.ago(now - 5 * 86400, now), "30 Nov, 5 days ago")
        self.assertEqual(sc.ago(now - 113 * 86400, now), "14 Aug, 3 months ago")
        self.assertEqual(sc.ago(now - 400 * 86400, now), "31 Oct, 1 year ago")


class Page(Base):
    """The real App, ROMs folder and trash (test_trash_pages.Base: the trash on for these builds)."""

    def setUp(self):
        super().setUp()
        made_up_disk(self)
        self.big = mock.patch.object(sv, "BIG_FILE", 1)            # (the test games are a few KB)
        self.big.start()
        self.addCleanup(self.big.stop)
        self.scan = sv.Scanner(sv.plan(self.roms, self.tmp / "data"), self.roms,
                               self.tmp / "data" / "cache" / sv.CACHE_NAME, nap=0)
        self.addCleanup(lambda: (self.scan.stop(), self.scan.join(5)))

    def counted(self):
        self.scan.start(force=True)
        self.scan.join(10)
        self.assertIsNotNone(self.scan.games())

    def test_before_a_count_it_says_so_and_still_has_the_trash(self):
        page = sc.page(self.app, self.scan)
        self.assertEqual(page.title, "Free up space")
        self.assertEqual(page.items, [])
        self.assertIn("Not counted yet", page.paragraph[0])

    def test_the_biggest_with_size_and_last_played_and_a_on_one_moves_it(self):
        self.counted()
        echo = next(g for g in self.app.all_games() if g.title == "Echo")
        self.app.state.plays[echo.key] = {"n": 1, "last": time.time() - 3 * 86400}
        from cartshelf.menus import Menu
        parent = Menu("System Information", [])
        page = sc.page(self.app, self.scan)
        page.parent = parent
        labels = [i.label for i in page.items]
        self.assertEqual(labels[0], "Echo · PS1")                         # its three tracks and the cue: the biggest
        self.assertEqual(sorted(labels[1:]), ["Alpha · NES", "Bravo · NES"])
        self.assertNotIn("Port", " ".join(labels))                        # ports are never listed
        row = page.items[0]
        self.assertEqual(row.right, sv.size_words(6000 + len((self.roms / "psx" / "Echo.cue").read_bytes())))
        self.assertIn("· 4 files · last played ", row.help)
        self.assertIn("days ago. Its saves, states and art stay.", row.help)
        self.assertIn("A on one: Move to trash, asks first.", page.paragraph[0])
        self.app.mode, self.app.menu = "home", page.load()
        self.app.on_action("a")                                            # the confirm page, Cancel chosen
        self.assertIsNotNone(self.app.page)
        self.app.on_action("right")
        self.hold(1.7)
        self.assertIsNone(self.app.page)
        self.assertEqual(self.app.toast[0], "Echo: in the trash")
        back = self.app.menu                                               # the page again, without it
        self.assertEqual(back.title, "Free up space")
        self.assertIs(back.parent, parent)
        labels = [i.label for i in back.items]
        self.assertNotIn("Echo · PS1", labels)
        self.assertTrue(labels[-1].startswith("Trash: 1 game, "), labels)
        self.assertIn("until you empty the trash: emptying it frees the", back.items[-1].help)
        self.assertEqual(back.items[-1].action().title, "Trash")

    def test_cancel_comes_back_to_the_list_and_moves_nothing(self):
        self.counted()
        before = self.files()
        page = sc.page(self.app, self.scan)
        self.app.mode, self.app.menu = "home", page.load()
        self.app.on_action("a")
        self.app.on_action("b")
        self.assertIsNone(self.app.page)
        self.assertIs(self.app.menu, page)
        self.assertEqual(self.files(), before)

    def test_the_pc_says_recycle_bin_and_has_no_trash_row(self):
        self.counted()
        with mock.patch.object(tp, "_build", return_value="pc"):
            page = sc.page(self.app, self.scan)
        self.assertIn("A on one: Move to Recycle Bin, asks first.", page.paragraph[0])
        self.assertFalse(any(i.label.startswith("Trash") for i in page.items))

    def test_offered_only_where_the_trash_is_on(self):
        self.assertTrue(sc.offered(self.app, self.scan))
        self.assertFalse(sc.offered(self.app, None))
        with mock.patch.object(tp, "ON", ("pc",)):                         # a build where it is off
            self.assertFalse(sc.offered(self.app, self.scan))
        with mock.patch.object(self.app.kiosk, "allows", return_value=False):
            self.assertFalse(sc.offered(self.app, self.scan))


class StorageRow(unittest.TestCase):
    """System Information > Storage: A opens Free up space where the trash is on; elsewhere the row is as it was."""

    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        put(self.root / "roms" / "gba" / "a.gba", 10)

    def tearDown(self):
        scan = getattr(getattr(self, "_app", None), "_storage", None)
        if scan is not None:
            scan.stop()
            scan.join(5)

    def row(self, profile):
        from cartshelf import menus
        put(self.root / "app" / "main.py", 3)
        self._app = app = NS(cfg=NS(profile=profile, data_dir=self.root / "data", roms_dir=self.root / "roms"),
                             device=NS(os_version=lambda: "k", free_space=lambda p: "1.0 GB free of 2 GB",
                                       ip_address=lambda: "1.2.3.4"),
                             renderer=NS(battery=lambda: 80), library={}, all_games=lambda: [])
        with mock.patch.object(menus, "on_device", return_value=False), \
                mock.patch("cartshelf.config.PROJECT_ROOT", self.root / "app"):
            page = menus.system_info(app).load()
        return app, page, next(i for i in page.items if i.label == "Storage")

    def test_the_pc_opens_free_up_space_and_keeps_its_value(self):
        app, page, row = self.row("pc")
        self.assertEqual(row.kind, "submenu")
        self.assertEqual(row.right, "1.0 GB free of 2 GB")
        self.assertTrue(row.help.endswith(" A: your biggest games, to free up space."), row.help)
        sub = row.action()
        self.assertEqual(sub.title, "Free up space")

    def test_the_sp_opens_free_up_space_now_its_trash_is_on(self):
        app, page, row = self.row("rg34xx-sp")                             # (on since sp_trash_check.py passed, 2026-12-05)
        self.assertEqual(row.kind, "submenu")
        self.assertEqual(row.right, "1.0 GB free of 2 GB")
        self.assertEqual(row.help, "What's on the card. A: your biggest games, to free up space.")
        self.assertEqual(row.action().title, "Free up space")

    def test_where_the_trash_is_off_the_row_is_as_before(self):
        with mock.patch.object(tp, "ON", ("pc",)):
            app, page, row = self.row("rg34xx-sp")
        self.assertEqual(row.kind, "info")
        self.assertEqual(row.right, "")
        self.assertEqual(row.shown(), "1.0 GB free of 2 GB")
        self.assertNotIn("free up space", row.help)


if __name__ == "__main__":
    unittest.main()
