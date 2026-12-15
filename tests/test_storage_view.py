"""System Information > Storage's breakdown (storage_view.py, storage_look.py; owner, 2026-12-04). Made-up folder trees and a
made-up disk only (made_up_disk): nothing real is walked or measured."""
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import storage_view as sv  # noqa: E402
from tests import temp_dirs  # noqa: E402


def made_up_disk(test, total=16 << 30, free=6 << 30):
    """The partition's size and free space made up, and no cluster size read: no storage test ever looks at the real disk
    (a full suite logged a count of the PC's 1739 GB, 2026-12-05). Patched on storage_view only (its `shutil` name), never
    the shutil or os every other test and thread uses."""
    usage = NS(total=total, used=total - free, free=free)
    for p in (mock.patch.object(sv, "shutil", NS(disk_usage=lambda path: usage)),
              mock.patch.object(sv, "cluster_of", lambda path: 0)):
        p.start()
        test.addCleanup(p.stop)


def put(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def plain(counts):
    return {k: v for k, v in counts.items() if v}


def fresh_pygame():
    """pygame on, without fonts or pictures kept from an earlier test that quit it."""
    import pygame
    from cartshelf import art, menu_look, storage_look
    pygame.init()
    art.reset_fonts()
    menu_look.clear()
    storage_look._kept.clear()


class Lengths(unittest.TestCase):
    """The walk counts file lengths here (size_of is checked on its own), so the numbers are exact on any filesystem."""

    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        self.p = mock.patch.object(sv, "size_of", lambda st: st.st_size)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def card(self):
        """A Knulli-like card: /userdata with roms, saves, bios, ES media and CartShelf's folder."""
        u = self.root / "userdata"
        put(u / "roms" / "gba" / "Game.gba", 1000)
        put(u / "roms" / "gba" / "images" / "Game-image.png", 100)
        put(u / "roms" / "gba" / "videos" / "Game-video.mp4", 200)
        put(u / "roms" / "gba" / "Manuals" / "Game.pdf", 5)              # (any case)
        put(u / "roms" / "psx" / "Disc" / "Game.chd", 3000)
        put(u / "roms" / "psx" / "saves" / "Game.srm", 7)
        put(u / "roms" / "ports" / "Doom" / "doom.wad", 400)
        put(u / "roms" / "ports" / "images" / "doom.png", 40)
        put(u / "saves" / "gba" / "Game.state1", 30)
        put(u / "bios" / "gba_bios.bin", 16)
        put(u / "system" / ".emulationstation" / "downloaded_media" / "gba" / "covers" / "Game.png", 60)
        put(u / "system" / "cartshelf" / "config.json", 2)
        put(u / "system" / "cartshelf" / "labels" / "gba" / "Game.png", 50)
        put(u / "system" / "cartshelf" / "cache" / "blur" / "a.raw", 70)
        put(u / "system" / "cartshelf" / "app" / "main.py", 9)
        put(u / "music" / "song.ogg", 11)                                  # not counted: Other
        return u

    def count(self, roots):
        counts = {k: 0 for k in sv.COUNTED}
        skip = {sv._norm(p) for p, _ in roots}
        seen = set()
        for path, key in roots:
            if path.is_dir():
                sv.walk(path, key, counts, skip=skip - {sv._norm(path)}, seen=seen)
        return plain(counts)

    def test_each_part_counted_once_where_it_belongs(self):
        u = self.card()
        got = self.count(sv.plan(u / "roms", u / "system" / "cartshelf", u))
        self.assertEqual(got, {"games": 4000, "art": 100 + 200 + 5 + 40 + 60 + 50, "ports": 400, "saves": 37,
                               "bios": 16, "cartshelf": 11 + 70})     # cache/ is CartShelf's own (2026-12-05)

    def test_the_pc_layout_roms_inside_the_data_folder(self):
        d = self.root / "CartShelf"
        put(d / "roms" / "snes" / "A.sfc", 500)
        put(d / "roms" / "snes" / "media" / "A.png", 20)
        put(d / "boxart" / "snes" / "A.png", 30)
        put(d / "state.json", 4)
        app = self.root / "Program" / "CartShelf.exe"
        put(app, 8)
        got = self.count(sv.plan(d / "roms", d, None, app.parent))
        self.assertEqual(got, {"games": 500, "art": 50, "cartshelf": 12})     # roms not again as CartShelf, no saves / BIOS roots

    def test_a_symlink_loop_and_a_linked_folder_are_passed_over(self):
        u = self.card()
        try:
            os.symlink(u / "roms", u / "roms" / "gba" / "loop", target_is_directory=True)
            os.symlink(u / "music", u / "roms" / "music-link", target_is_directory=True)
            os.symlink(u / "roms" / "gba" / "Game.gba", u / "roms" / "gba" / "Copy.gba")
        except (OSError, NotImplementedError):
            self.skipTest("no symlinks here")
        got = self.count(sv.plan(u / "roms", u / "system" / "cartshelf", u))
        self.assertEqual(got["games"], 4000)

    def test_links_and_junctions_from_a_made_up_listing(self):
        """(Windows can't make symlinks without rights: the same check on a listing made up here.)"""
        class Entry:
            def __init__(self, name, kind, size=0):
                self.name, self.kind, self.size = name, kind, size

            def is_symlink(self):
                return self.kind == "link"

            def is_junction(self):
                return self.kind == "junction"

            def is_dir(self, follow_symlinks=True):
                return self.kind in ("dir", "junction") or self.kind == "link" and follow_symlinks

            def is_file(self, follow_symlinks=True):
                return self.kind == "file"

            def stat(self, follow_symlinks=True):
                return NS(st_size=self.size, st_blocks=0)

        class Listing(list):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        tree = {"top": [Entry("a.gba", "file", 10), Entry("loop", "link"), Entry("jct", "junction"), Entry("sub", "dir")],
                os.path.join("top", "sub"): [Entry("b.gba", "file", 5)]}
        counts = {}
        with mock.patch.object(sv.os, "scandir", lambda p: Listing(tree.get(p, []))), \
                mock.patch.object(sv.os, "stat", lambda p, follow_symlinks=True: NS(st_dev=1, st_ino=hash(p) & 0xffff or 1)):
            sv.walk("top", "games", counts)
        self.assertEqual(counts, {"games": 15})

    def test_a_folder_seen_twice_counts_once(self):
        u = self.card()
        counts = {k: 0 for k in sv.COUNTED}
        seen = set()
        sv.walk(u / "saves", "saves", counts, seen=seen)
        self.assertEqual(counts["saves"], 30)
        sv.walk(u / "saves", "saves", counts, seen=seen)       # its gba folder again (a bind mount, a loop): not again
        self.assertEqual(counts["saves"], 30)

    def test_never_proc_sys_dev_run(self):
        for p in ("/proc", "/proc/1", "/sys/class", "/dev", "/run/x"):
            self.assertTrue(sv._never(p), p)
        for p in ("/userdata/proc", "/processes", "/devices", "/userdata/roms"):
            self.assertFalse(sv._never(p), p)

    def test_another_filesystem_is_passed_over(self):
        u = self.card()
        counts = {k: 0 for k in sv.COUNTED}
        real = os.stat

        def stat(path, *a, **k):
            st = real(path, *a, **k)
            if os.path.basename(str(path)) == "psx":
                return NS(st_dev=st.st_dev + 1, st_ino=st.st_ino, st_size=0)
            return st
        with mock.patch.object(sv.os, "stat", stat):
            sv.walk(u / "roms", "games", counts, skip={sv._norm(u / "roms" / "ports")}, dev=real(u / "roms").st_dev)
        self.assertEqual(counts["games"], 1000)                 # psx (a mount of its own here) left out

    def test_the_walk_writes_nothing(self):
        u = self.card()
        before = sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in u.rglob("*"))
        self.count(sv.plan(u / "roms", u / "system" / "cartshelf", u))
        self.assertEqual(sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in u.rglob("*")), before)


class Pieces(unittest.TestCase):
    def test_size_of_uses_blocks_when_there_are_any(self):
        self.assertEqual(sv.size_of(NS(st_size=10, st_blocks=256)), 131072)     # a 128 KiB exFAT cluster
        self.assertEqual(sv.size_of(NS(st_size=10, st_blocks=0)), 10)           # (a FUSE without blocks)
        self.assertEqual(sv.size_of(NS(st_size=10)), 10)                        # Windows

    def test_child_key(self):
        self.assertEqual(sv.child_key("games", "Images"), "art")
        self.assertEqual(sv.child_key("games", "states"), "saves")
        self.assertEqual(sv.child_key("games", "bios"), "bios")
        self.assertEqual(sv.child_key("games", "Disc 1"), "games")
        self.assertEqual(sv.child_key("ports", "videos"), "art")
        self.assertEqual(sv.child_key("ports", "saves"), "ports")              # a port's own saves stay its game data
        self.assertEqual(sv.child_key("cartshelf", "images"), "cartshelf")

    MOUNTS = ("/dev/mmcblk0p1 /boot vfat rw 0 0\n"
              "/dev/loop0 / squashfs ro 0 0\n"
              "overlay /overlay overlay rw 0 0\n"
              "/dev/mmcblk0p4 /userdata exfat rw 0 0\n"
              "/dev/mmcblk1p1 /media/SHARE\\040CARD exfat rw 0 0\n")
    PARTITIONS = ("major minor  #blocks  name\n\n"
                  " 179        0  124835840 mmcblk0\n"
                  " 179        1    2097152 mmcblk0p1\n"
                  " 179        2     262144 mmcblk0p2\n"
                  " 179        3      32768 mmcblk0p3\n"
                  " 179        4  122400000 mmcblk0p4\n"
                  " 179       32   62333952 mmcblk1\n"
                  " 179       33   62332928 mmcblk1p1\n"
                  "   7        0     700000 loop0\n")

    def test_mount_of(self):
        self.assertEqual(sv.mount_of("/userdata/roms", self.MOUNTS), ("/userdata", "/dev/mmcblk0p4", "exfat"))
        self.assertEqual(sv.mount_of("/userdata", self.MOUNTS)[0], "/userdata")
        self.assertEqual(sv.mount_of("/userdatax/roms", self.MOUNTS)[0], "/")
        self.assertEqual(sv.mount_of("/media/SHARE CARD/roms", self.MOUNTS)[1], "/dev/mmcblk1p1")

    def test_os_is_the_card_s_other_partitions(self):
        self.assertEqual(sv.os_bytes("/dev/mmcblk0p4", self.PARTITIONS), (2097152 + 262144 + 32768) * 1024)
        self.assertEqual(sv.os_bytes("/dev/mmcblk1p1", self.PARTITIONS), 0)       # a second card: no OS on it
        self.assertEqual(sv.os_bytes("overlay", self.PARTITIONS), 0)
        self.assertEqual(sv.os_bytes("/dev/mmcblk0", self.PARTITIONS), 0)         # a whole disk: unsure, nothing

    def test_disk_of(self):
        for part, disk in (("mmcblk0p4", "mmcblk0"), ("nvme0n1p2", "nvme0n1"), ("sda1", "sda"), ("sda", "sda"),
                           ("mmcblk0", "mmcblk0"), ("loop0", "loop0")):
            self.assertEqual(sv.disk_of(part), disk)

    # the owner's SP (CLAUDE.md): card 1 = KNULLI (boot, squashfs) + an unused SHARE; /userdata = card 2 (ANYEXTERNAL)
    TWO_MOUNTS = ("/dev/mmcblk0p1 /boot vfat ro 0 0\n"
                  "/dev/loop0 / squashfs ro 0 0\n"
                  "overlay /overlay overlay rw 0 0\n"
                  "tmpfs /tmp tmpfs rw 0 0\n"
                  "/dev/mmcblk1p1 /userdata exfat rw 0 0\n")
    TWO_PARTITIONS = (" 179        0   15558144 mmcblk0\n"
                      " 179        1    5242880 mmcblk0p1\n"
                      " 179        2    9961472 mmcblk0p2\n"
                      " 179       32  124835840 mmcblk1\n"
                      " 179       33  124833792 mmcblk1p1\n"
                      "   7        0    2400000 loop0\n")
    G = 2 ** 30

    def vfs(self, used_by_point):
        def statvfs(point):
            if point not in used_by_point:
                raise OSError("not mounted here")
            return NS(f_blocks=used_by_point[point] // 4096 + 100, f_bfree=100, f_frsize=4096)
        return statvfs

    def test_the_system_card_on_a_two_card_handheld(self):
        asked = []
        vfs = self.vfs({"/boot": int(2.3 * self.G)})
        card = sv.system_card("/dev/mmcblk1p1", self.TWO_MOUNTS, self.TWO_PARTITIONS,
                              statvfs=lambda p: (asked.append(p), vfs(p))[1])
        self.assertEqual(card, {"used": int(2.3 * self.G) // 4096 * 4096, "size": 15558144 * 1024})
        self.assertEqual(asked, ["/boot"])                     # only the card's mounted partitions; never /, /overlay, /tmp
        self.assertEqual(sv.card_words(sv.result({}, 100, 50, 0, 1.0, True, card)),
                         "System card: Knulli 2.3 GB of 14.8 GB.")

    def test_the_system_card_s_user_partition_is_not_knulli(self):
        mounts = self.TWO_MOUNTS + "/dev/mmcblk0p2 /media/SHARE exfat rw 0 0\n/dev/mmcblk0p1 /boot2 vfat ro 0 0\n"
        vfs = self.vfs({"/boot": self.G, "/media/SHARE": 5 * self.G, "/boot2": self.G})
        card = sv.system_card("/dev/mmcblk1p1", mounts, self.TWO_PARTITIONS, statvfs=vfs)
        self.assertEqual(card["used"], self.G // 4096 * 4096)  # SHARE left out; the boot partition counted once

    def test_one_card_or_unsure_is_no_system_card(self):
        one = "/dev/mmcblk0p1 /boot vfat ro 0 0\n/dev/mmcblk0p4 /userdata exfat rw 0 0\n"
        self.assertIsNone(sv.system_card("/dev/mmcblk0p4", one, self.PARTITIONS, statvfs=self.vfs({"/boot": 1})))
        no_boot = "/dev/mmcblk1p1 /userdata exfat rw 0 0\n"
        self.assertIsNone(sv.system_card("/dev/mmcblk1p1", no_boot, self.TWO_PARTITIONS, statvfs=self.vfs({})))
        self.assertIsNone(sv.system_card("fuse-thing", self.TWO_MOUNTS, self.TWO_PARTITIONS, statvfs=self.vfs({})))
        self.assertIsNone(sv.system_card("/dev/mmcblk1p1", self.TWO_MOUNTS, "", statvfs=self.vfs({})))    # no size
        card = sv.system_card("/dev/mmcblk1p1", self.TWO_MOUNTS, self.TWO_PARTITIONS, statvfs=self.vfs({}))
        self.assertEqual(card, {"used": 0, "size": 15558144 * 1024})        # /boot unreadable: the size still

    def test_no_card_words_with_one_card(self):
        self.assertEqual(sv.card_words(sv.result({}, 100, 50, 0, 1.0, True)), "")
        self.assertEqual(sv.card_words(None), "")
        self.assertNotIn("card", sv.result({}, 100, 50, 0, 1.0, True))

    def test_result_other_is_used_minus_counted(self):
        res = sv.result({"games": 60, "art": 10}, total=100, free=20, os_size=5, at=1.0, done=True)
        self.assertEqual(res["parts"], {"games": 60, "ports": 0, "art": 10, "saves": 0, "bios": 0, "cartshelf": 0,
                                        "os": 5, "other": 10, "free": 20})
        self.assertEqual(res["total"], 105)
        self.assertEqual(sum(res["parts"].values()), 105)
        rows = sv.breakdown(res)
        self.assertEqual([r[0] for r in rows], ["games", "art", "os", "other", "free"])     # empty parts left out
        self.assertAlmostEqual(sum(r[4] for r in rows), 1.0)

    def test_counted_past_used_never_makes_other_negative(self):
        res = sv.result({"games": 90}, total=100, free=20, os_size=0, at=1.0, done=True)
        self.assertEqual(res["parts"]["other"], 0)

    def test_while_counting_the_rest_is_not_called_other(self):
        res = sv.result({"games": 10}, total=100, free=20, os_size=0, at=1.0, done=False)
        self.assertNotIn("other", res["parts"])
        self.assertEqual(res["parts"]["counting"], 70)
        self.assertEqual(dict((k, n) for k, n, *_ in sv.breakdown(res))["counting"], "Not counted yet")

    def test_words(self):
        self.assertEqual(sv.size_words(47 * 2 ** 30 + 2 ** 29), "47.5 GB")
        self.assertEqual(sv.size_words(119 * 2 ** 30), "119 GB")
        self.assertEqual(sv.size_words(300 * 2 ** 20), "300 MB")
        self.assertEqual(sv.size_words(10), "<1 MB")
        self.assertEqual((sv.share_words(0.62), sv.share_words(0.001), sv.share_words(0)), ("62%", "<1%", "0%"))
        now = time.mktime((2026, 12, 4, 15, 0, 0, 0, 0, -1))
        self.assertEqual(sv.when_words(now - 3600, now), "14:00")
        self.assertEqual(sv.when_words(now - 86400, now), "3 Dec, 15:00")

    def test_every_part_has_a_colour_of_its_own(self):
        cols = [c for _, _, c in sv.PARTS]
        self.assertEqual(len(set(cols)), len(cols))
        self.assertEqual([k for k, *_ in sv.PARTS][-1], "free")


class ScannerTests(unittest.TestCase):
    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        self.roms = self.root / "roms"
        for i in range(300):
            put(self.roms / "gba" / f"g{i}.gba", 10)
        put(self.roms / "gba" / "images" / "a.png", 5)
        self.data = self.root / "data"
        put(self.data / "config.json", 1)
        self.cache = self.data / "cache" / sv.CACHE_NAME

    def scanner(self, **kw):
        kw.setdefault("nap", 0)
        return sv.Scanner(sv.plan(self.roms, self.data), self.roms, self.cache, **kw)

    def test_the_system_card_line_follows_the_words_and_is_kept(self):
        card = {"used": 3 * 2 ** 30, "size": 15 * 2 ** 30}
        s = self.scanner(card=lambda: card, clock=lambda: 1000.0)
        s.start()
        s.join(10)
        self.assertTrue(s.words().endswith(" System card: Knulli 3.0 GB of 15.0 GB."), s.words())
        self.assertNotIn("card", s.shown()["parts"])                       # not a part of the bar
        again = self.scanner(clock=lambda: 1060.0)                         # from the kept file
        self.assertEqual(again.shown()["card"], card)
        self.assertTrue(again.words().startswith("As of "))
        self.assertIn("System card", again.words())
        self.cache.unlink()                                                # one card: words as before
        plain = self.scanner(clock=lambda: 1000.0)
        plain.start()
        plain.join(10)
        self.assertNotIn("System card", plain.words())

    def test_counts_on_a_named_thread_and_keeps_the_result(self):
        s = self.scanner(os_size=lambda: 123, clock=lambda: 1000.0)
        self.assertIsNone(s.shown())
        self.assertEqual(s.words(), "What's on the card.")
        self.assertTrue(s.start())
        self.assertEqual(s._thread.name, sv.THREAD)
        s.join(10)
        res = s.shown()
        self.assertTrue(res["done"])
        self.assertGreaterEqual(res["parts"]["games"], 3000)
        self.assertGreater(res["parts"]["art"], 0)
        self.assertEqual(res["parts"]["os"], 123)
        self.assertEqual(json.loads(self.cache.read_text())["parts"], res["parts"])
        self.assertFalse(self.cache.with_name(sv.CACHE_NAME + ".tmp").exists())
        self.assertTrue(s.words().startswith("As of "))

    def test_the_kept_result_shows_at_once_and_counts_again_only_when_old(self):
        s = self.scanner(clock=lambda: 1000.0)
        s.start()
        s.join(10)
        t = [1000.0 + 60]
        again = self.scanner(clock=lambda: t[0])
        self.assertTrue(again.shown()["done"])                 # from the file, before any count
        self.assertFalse(again.start())                        # a minute old: not again
        t[0] = 1000.0 + sv.STALE + 1
        self.assertTrue(again.start())
        self.assertIn("Counting again", again.words())
        again.join(10)

    def test_a_damaged_kept_file_is_no_result(self):
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.write_text("{not json")
        self.assertIsNone(self.scanner().kept)
        self.cache.write_text(json.dumps({"v": 1, "done": False, "parts": {}}))
        self.assertIsNone(self.scanner().kept)

    def test_it_waits_while_a_game_runs_and_goes_on_after(self):
        game = threading.Event()
        game.set()
        s = self.scanner(paused=game.is_set)
        with mock.patch.object(sv, "WAIT", 0.02), mock.patch.object(sv, "EVERY", 8):
            s.start()
            time.sleep(0.3)
            self.assertTrue(s.running)                         # waiting: nothing done while the game runs
            live = s.shown()
            self.assertFalse(live["done"])
            self.assertLess(live["parts"]["games"], 3000)
            self.assertIn("counting", live["parts"])
            self.assertEqual(s.words(), "Counting what's on the card ...")
            game.clear()                                       # the game ended
            s.join(10)
        self.assertFalse(s.running)
        self.assertTrue(s.shown()["done"])
        self.assertGreaterEqual(s.shown()["parts"]["games"], 3000)

    def test_stop_ends_it_and_keeps_nothing_half_done(self):
        s = self.scanner(paused=lambda: True)
        with mock.patch.object(sv, "WAIT", 0.02), mock.patch.object(sv, "EVERY", 8):
            s.start()
            time.sleep(0.1)
            s.stop()
            s.join(5)
        self.assertFalse(s.running)
        self.assertIsNone(s.shown())
        self.assertFalse(self.cache.exists())

    def test_a_failure_is_said_and_never_raised(self):
        s = sv.Scanner([], self.root / "gone", self.cache, nap=0)
        with self.assertLogs("cartshelf.storage_view", "ERROR"):
            s.start()
            s.join(5)
        self.assertTrue(s.failed)
        self.assertEqual(s.words("drive"), "Couldn't count the drive.")

    def test_a_root_on_another_filesystem_is_left_out(self):
        s = self.scanner()
        with mock.patch.object(sv, "_on", lambda p, dev: Path(p) != self.data):
            s.start()
            s.join(10)
        self.assertEqual(s.shown()["parts"]["cartshelf"], 0)

    def test_progress_grows_as_a_plain_number(self):
        seen = []
        s = self.scanner()
        real = s._pace
        s._pace = lambda: (real(), seen.append(s.progress))
        with mock.patch.object(sv, "STEP_BITS", 0), mock.patch.object(sv, "EVERY", 16):
            s.start()
            s.join(10)
        self.assertTrue(all(isinstance(p, int) for p in seen))
        self.assertGreater(seen[-1], seen[0])
        self.assertEqual(seen, sorted(seen))

    def test_redraw_sees_the_count_move_and_end(self):
        """redraw.py (a8972e5) draws a still screen only when the App's objects' plain values change: the bar must say so."""
        import pygame
        from cartshelf import redraw
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(self.roms), str(self.root / "appdata"), dry_run=True, windowed=True), headless=True)
        try:
            app._storage = s = self.scanner()
            names, before = redraw.snapshot(app)
            self.assertIn("app._storage.progress", names)
            s.progress += 1
            self.assertNotEqual(redraw.snapshot(app)[1], before)
            _, before = redraw.snapshot(app)
            s.kept = {"v": 1, "done": True, "at": 1.0}
            self.assertNotEqual(redraw.snapshot(app)[1], before)
        finally:
            pygame.quit()

    def test_the_walk_rests_between_handfuls(self):
        naps = []
        s = self.scanner(nap=0.001)
        # storage_view's own `time` name only: patching time.sleep itself gave every other test's threads these naps
        # (in-game session's full suite at 54956f9, 2026-12-05)
        own = NS(sleep=naps.append, monotonic=time.monotonic, time=time.time, localtime=time.localtime, strftime=time.strftime)
        with mock.patch.object(sv, "time", own), mock.patch.object(sv, "EVERY", 16):
            s.start()
            s.join(10)
        self.assertGreaterEqual(len(naps), 300 // 16)
        self.assertEqual(set(naps), {0.001})


class ForApp(unittest.TestCase):
    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        put(self.root / "roms" / "gba" / "a.gba", 10)

    def app(self, profile="rg34xx-sp", **kw):
        return NS(cfg=NS(profile=profile, roms_dir=self.root / "roms", data_dir=self.root / "data"), **kw)

    def test_made_once_and_nothing_counted_until_start(self):
        app = self.app()
        s = sv.for_app(app)
        self.assertIs(sv.for_app(app), s)
        self.assertFalse(s.running)
        self.assertIsNone(sv.for_app(NS(cfg=NS(profile="android", roms_dir="."))))     # (no folders: none)
        self.assertIsNone(sv.for_app(self.app(_headless=True)))                        # previews / the guard: the plain row

    def test_the_handheld_plan_has_knulli_s_folders_and_its_os(self):
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch.object(sv, "knulli_os", return_value=77) as os_:
            s = sv.for_app(self.app())
            keys = {(str(p).replace("\\", "/"), k) for p, k in s.roots}
            self.assertIn(("/userdata/saves", "saves"), keys)
            self.assertIn(("/userdata/bios", "bios"), keys)
            self.assertEqual(s.os_size(), 77)
            os_.assert_called_once()
        card = {"used": 5, "size": 9}
        with mock.patch.object(sv, "knulli_disks", return_value=(0, card)):
            self.assertEqual(s.card(), card)

    def test_the_pc_has_no_system_card(self):
        with mock.patch.object(sv, "knulli_disks") as disks:
            self.assertIsNone(sv.for_app(self.app("pc")).card())
        disks.assert_not_called()

    def test_the_pc_plan_has_no_os_and_no_userdata(self):
        s = sv.for_app(self.app("pc"))
        self.assertFalse([p for p, _ in s.roots if "userdata" in str(p)])
        self.assertEqual(s.os_size(), 0)

    def test_paused_while_a_game_runs_or_the_window_is_hidden(self):
        app = self.app(game_running=False, playing_now=lambda: False, nap=None)
        s = sv.for_app(app)
        self.assertFalse(s.paused())
        app.game_running = True
        self.assertTrue(s.paused())
        app.game_running, app.playing_now = False, lambda: True
        self.assertTrue(s.paused())
        app.playing_now, app.nap = (lambda: False), NS(state=True)
        self.assertTrue(s.paused())


class Page(unittest.TestCase):
    """The System Information page: the same rows, Storage now chosen, the bar only while it is."""

    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        put(self.root / "roms" / "gba" / "a.gba", 10)

    def tearDown(self):
        app = getattr(self, "_app", None)
        if app is not None and getattr(app, "_storage", None) is not None:
            app._storage.stop()
            app._storage.join(5)

    def page(self, profile="rg34xx-sp"):
        from cartshelf import menus
        self._app = app = NS(cfg=NS(profile=profile, data_dir=self.root / "data", roms_dir=self.root / "roms"),
                             device=NS(os_version=lambda: "k", free_space=lambda p: "1.0 GB free of 2 GB",
                                       ip_address=lambda: "1.2.3.4"),
                             renderer=NS(battery=lambda: 80), library={})
        # the app folder counted as CartShelf is this made-up one, never the real checkout (manager, 2026-12-05: in the
        # shared checkout, dev_data's GBs made the count outlast join(10))
        put(self.root / "app" / "main.py", 3)
        with mock.patch.object(menus, "on_device", return_value=False), \
                mock.patch("cartshelf.config.PROJECT_ROOT", self.root / "app"):
            page = menus.system_info(app).load()
        roots = [p for p, _ in app._storage.roots]
        self.assertTrue(all(Path(p).is_relative_to(self.root) for p in roots), roots)     # nothing of the real PC
        return app, page

    def test_rows_unchanged_and_storage_can_be_chosen(self):
        from cartshelf import menus
        app, page = self.page()
        labels = [i.label for i in page.items]
        self.assertEqual(labels, ["Knulli", "CartShelf", "Games", "Battery", "Storage", "IP address"])
        row = page.items[4]
        self.assertEqual(row.right, "1.0 GB free of 2 GB")            # (the SP's trash is on: A opens Free up space, the value at the right)
        self.assertTrue(menus.choosable(row))
        self.assertEqual(row.help, "What's on the card. A: your biggest games, to free up space.")
        self.assertFalse(app._storage.running)                 # building the page counts nothing
        self.assertTrue(callable(page.extra))

    def test_pc_says_drive(self):
        app, page = self.page("pc")
        self.assertEqual(page.items[4].help, "What's on the drive. A: your biggest games, to free up space.")   # (its trash is on)

    @unittest.skip("needs the Android files, not in this repository")
    def test_android_is_as_before(self):
        from cartshelf import menus
        app = NS(cfg=NS(profile="android", data_dir=self.root / "data", roms_dir=self.root / "roms"),
                 device=NS(os_version=str, free_space=lambda p: "x"), renderer=NS(battery=lambda: None), library={})
        page = menus.system_info(app)
        row = [i for i in page.items if i.label == "Storage"][0]
        self.assertEqual(row.help, "")
        self.assertFalse(hasattr(app, "_storage"))
        self.assertIsNone(getattr(page, "extra", None))

    def test_drawn_the_page_starts_one_count_and_the_bar_shows_only_on_storage(self):
        import pygame
        from cartshelf import menu_look
        fresh_pygame()
        app, page = self.page()
        c = pygame.Surface((640, 480))
        page.sel = 0
        menu_look.draw(c, page)
        app._storage.join(10)
        self.assertTrue(app._storage.shown()["done"])
        self.assertFalse(app._storage.start())                  # (fresh now)
        with mock.patch.object(app._storage, "start") as again:
            menu_look.draw(c, page)
        again.assert_not_called()                                # once per opening of the page
        y = 96 + 5 * 38 + 19 + 10 + 7                            # the bar's middle (handheld units = pixels here)
        self.assertEqual(c.get_at((70, y))[:3], c.get_at((600, 20))[:3])     # Knulli chosen: no bar
        page.sel = 4
        c.fill((0, 0, 0))
        menu_look.draw(c, page)
        self.assertNotEqual(c.get_at((70, y))[:3], (0, 0, 0))     # the bar's left end
        self.assertNotEqual(c.get_at((320, y))[:3], (0, 0, 0))
        page.sel = 5
        c.fill((0, 0, 0))
        menu_look.draw(c, page)
        self.assertEqual(c.get_at((70, y))[:3], (0, 0, 0))        # IP address chosen: no bar

    def test_the_legend_fits_above_the_help_line(self):
        import pygame
        from cartshelf import storage_look
        fresh_pygame()
        parts = sv.breakdown(sv.result({k: 2 ** 30 for k in sv.COUNTED}, total=100 * 2 ** 30, free=10 * 2 ** 30,
                                       os_size=2 ** 31, at=1.0, done=True))
        self.assertEqual(len(parts), 9)
        s = storage_look.legend(parts, 520, 3)
        self.assertLessEqual(s.get_height(), 3 * storage_look.LINE_PITCH)
        tight = storage_look.legend(parts, 520, 2)                # little room: the sizes go, the shares stay
        self.assertLessEqual(tight.get_height(), 3 * storage_look.LINE_PITCH)


class SystemSizes(unittest.TestCase):
    """Manager, 2026-12-05 (pick A): a console's hold sheet says "312 games · 4.1 GB", from Storage's last finished count."""

    def setUp(self):
        self.root = temp_dirs.own(self)
        made_up_disk(self)
        self.p = mock.patch.object(sv, "size_of", lambda st: st.st_size)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_the_walk_adds_up_games_per_top_folder_only(self):
        roms = self.root / "roms"
        put(roms / "GBA" / "Game.gba", 1000)
        put(roms / "GBA" / "images" / "Game.png", 100)                    # art, not the system's games
        put(roms / "psx" / "Disc" / "Game.chd", 3000)                     # deeper folders count for their system
        put(roms / "psx" / "saves" / "Game.srm", 7)                       # saves, not games
        put(roms / "fba" / "sf2.zip", 40)
        put(roms / "ports" / "Doom" / "doom.wad", 400)                    # ports: its own root
        put(roms / "loose.zip", 5)                                        # in no system's folder
        roots = sv.plan(roms, self.root / "data")
        counts, systems = {k: 0 for k in sv.COUNTED}, {}
        skip = {sv._norm(p) for p, _ in roots}
        sv.walk(roms, "games", counts, skip=skip - {sv._norm(roms)}, systems=systems)
        self.assertEqual(systems, {"gba": 1000, "psx": 3000, "fba": 40})
        self.assertEqual(counts["games"], 1000 + 3000 + 40 + 5)          # the parts are as before
        bare = {k: 0 for k in sv.COUNTED}
        sv.walk(roms, "games", bare, skip=skip - {sv._norm(roms)})       # without `systems`: nothing per system
        self.assertEqual(bare, counts)

    def test_a_system_adds_up_the_other_names_of_its_folder(self):
        from cartshelf.systems import SYSTEMS
        by = {s.id: s for s in SYSTEMS}
        res = sv.result({}, 100, 50, 0, 1.0, True, systems={"fbneo": 10, "fba": 30, "cps2": 2, "gba": 7, "snes": 0})
        self.assertEqual(res["systems"], {"fbneo": 10, "fba": 30, "cps2": 2, "gba": 7})     # nothing kept for empty ones
        self.assertEqual(sv.system_bytes(res, by["fbneo"]), 42)
        self.assertEqual(sv.system_bytes(res, by["gba"]), 7)
        self.assertIsNone(sv.system_bytes(res, by["snes"]))
        self.assertIsNone(sv.system_bytes(sv.result({}, 100, 50, 0, 1.0, True), by["gba"]))    # a count kept before
        self.assertIsNone(sv.system_bytes(None, by["gba"]))

    def test_the_scanner_keeps_them_and_says_them_after_a_finished_count_only(self):
        from cartshelf.systems import SYSTEMS
        gba = next(s for s in SYSTEMS if s.id == "gba")
        roms, data = self.root / "roms", self.root / "data"
        put(roms / "gba" / "a.gba", 3 * 2 ** 20)
        cache = data / "cache" / sv.CACHE_NAME
        s = sv.Scanner(sv.plan(roms, data), roms, cache, nap=0, clock=lambda: 1000.0)
        self.assertEqual(s.system_words(gba), "")                         # no count yet: "312 games" alone
        s.start()
        s.join(10)
        self.assertEqual(s.system_words(gba), " · 3 MB")
        self.assertEqual(s.system_words(None), "")
        again = sv.Scanner(sv.plan(roms, data), roms, cache, nap=0, clock=lambda: 1060.0)
        self.assertEqual(again.system_words(gba), " · 3 MB")                # from the kept file, nothing counted
        self.assertFalse(again.running)
        old = json.loads(cache.read_text())
        del old["systems"]
        cache.write_text(json.dumps(old))                                 # kept by the build before this one
        self.assertEqual(sv.Scanner(sv.plan(roms, data), roms, cache).system_words(gba), "")

    def test_the_console_hold_sheet_line(self):
        from cartshelf import hold_menu
        from cartshelf.systems import SYSTEMS
        gba = next(s for s in SYSTEMS if s.id == "gba")
        said = []
        app = NS(_storage=NS(system_words=lambda s: said.append(s) or " · 4.1 GB"))
        shelf = NS(id="gba", system=gba)
        self.assertEqual(hold_menu._size(app, shelf), " · 4.1 GB")
        self.assertEqual(said, [gba])
        for other in (NS(id="all", system=None), NS(id="folder-x", system=gba), NS(id="recents")):
            self.assertEqual(hold_menu._size(app, other), "", other)
        headless = NS(_storage=None, _headless=True)                      # no scanner: the count alone
        self.assertEqual(hold_menu._size(headless, shelf), "")


if __name__ == "__main__":
    unittest.main()
