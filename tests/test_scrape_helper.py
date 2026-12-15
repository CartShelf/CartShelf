"""Scrape helper tests (fake network, a made-up card layout in a temp folder).
Run:  python -m unittest discover tests"""
import io
import json
import os
import time
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ["CARTSHELF_NO_ESDE"] = "1"      # the tests never read the owner's own ES-DE install
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.scraper import Accounts  # noqa: E402
from scrapehelper import cards, carts, jobs, sgdb, store  # noqa: E402


def png(w=300, h=450, colour=(200, 40, 40)):
    carts.init()
    s = pygame.Surface((w, h))
    s.fill(colour)
    buf = io.BytesIO()
    pygame.image.save(s, buf, "x.png")
    return buf.getvalue()


def make_card(root: Path, ports=("Celeste.sh", "TMNTShreddersRevenge.sh", "CartShelf.sh",
                                 "RetroShelf.sh", "Mystery Thing.sh")):  # OLD-NAME: RetroShelf.sh = a card from before the rename
    (root / "system").mkdir(parents=True)
    (root / "roms" / "ports").mkdir(parents=True)
    for name in ports:
        (root / "roms" / "ports" / name).write_text("#!/bin/bash\n")
    (root / "roms" / "gba").mkdir()
    (root / "roms" / "gba" / "Kirby (USA).gba").write_bytes(b"\0" * 64)
    return cards.Card(root)


class FakeSGDB:
    """Answers like SteamGridDB. Remembers every URL and header asked for."""

    def __init__(self, games=None, grids=None, status=200):
        self.games = games if games is not None else {
            "celeste": [{"id": 1, "name": "Celeste", "release_date": 1516000000}],
            "teenagemutantninjaturtlesshreddersrevenge":
                [{"id": 2, "name": "Teenage Mutant Ninja Turtles: Shredder's Revenge"}],
            "mysterything": [{"id": 3, "name": "Completely Different Game"}],
        }
        self.grids = grids if grids is not None else {
            1: [{"id": 776125, "mime": "image/png", "url": "https://cdn/776125.png"},
                {"id": 10, "mime": "image/png", "url": "https://cdn/10.png", "nsfw": True},
                {"id": 11, "mime": "image/png", "url": "https://cdn/11.png",
                 "author": {"name": "artist one"}}],
            2: [{"id": 20, "mime": "image/jpeg", "url": "https://cdn/20.jpg",
                 "author": {"name": "artist two"}}],
        }
        self.status = status
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        if self.status != 200:
            return self.status, b"{}"
        if url.startswith("https://cdn/"):
            return 200, png()
        path = url[len(sgdb.API):]
        if path.startswith("search/autocomplete/"):
            from urllib.parse import unquote
            q = sgdb.norm(unquote(path.split("/")[-1]))
            return 200, json.dumps({"success": True, "data": self.games.get(q, [])}).encode()
        if path.startswith("grids/game/"):
            gid = int(path.split("/")[2].split("?")[0])
            return 200, json.dumps({"success": True, "data": self.grids.get(gid, [])}).encode()
        return 404, b""


class Base(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        names = mock.patch.dict(jobs.QUERY, {"TMNTShreddersRevenge": "Teenage Mutant Ninja Turtles: Shredder's Revenge"})
        names.start()
        self.addCleanup(names.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.card = make_card(self.root / "card")
        self.cache = self.root / "cache"

    def tearDown(self):
        self.tmp.cleanup()

    def client(self, net, sleeps=None):
        clock = [0.0]

        def sleep(s):
            if sleeps is not None:
                sleeps.append(s)
            clock[0] += s
        return sgdb.Client("user-key-123", self.cache, get=net, sleep=sleep, clock=lambda: clock[0])


class PortsTests(Base):
    def run_job(self, net, **kw):
        job = jobs.PortsJob(self.card, self.client(net), **kw)
        job.run()
        return job

    def test_makes_carts_in_our_shell_and_skips_branded_and_nsfw_covers(self):
        job = self.run_job(FakeSGDB())
        out = self.card.data / "cartphotos" / "ports"
        self.assertTrue((out / "Celeste.png").is_file())
        self.assertTrue((out / "TMNTShreddersRevenge.png").is_file())
        credits = json.loads((out / "_credits.json").read_text(encoding="utf-8"))
        self.assertEqual(credits["Celeste"]["grid"], 11)
        self.assertEqual(credits["Celeste"]["author"], "artist one")
        pic = pygame.image.load(str(out / "Celeste.png"))
        self.assertEqual(pic.get_size(), (carts.W, carts.H))
        self.assertEqual(pic.get_at((300, 400))[:3], (200, 40, 40))     # cover in the window
        self.assertEqual(pic.get_at((1, 1)).a, 0)                       # see-through corner
        self.assertEqual(pic.get_at((20, 450)), carts.shell().get_at((20, 450)))   # shell body
        self.assertEqual(job.progress.found, 2)

    def test_retroshelf_launcher_is_not_a_game_and_a_poor_match_is_not_used(self):  # RENAME-STEP2
        job = self.run_job(FakeSGDB())
        stems = [r["stem"] for r in job.results]
        self.assertNotIn("CartShelf", stems)
        row = next(r for r in job.results if r["stem"] == "Mystery Thing")
        self.assertIn("no sure match", row["status"])
        self.assertFalse((self.card.data / "cartphotos" / "ports" / "Mystery Thing.png").exists())

    def test_users_search_name_is_trusted(self):
        net = FakeSGDB()
        net.games["mysterycorrect"] = [{"id": 1, "name": "Celeste"}]
        self.run_job(net, queries={"Mystery Thing": "Mystery Correct"})
        self.assertTrue((self.card.data / "cartphotos" / "ports" / "Mystery Thing.png").is_file())

    def test_existing_carts_are_kept_unless_replace(self):
        out = self.card.data / "cartphotos" / "ports"
        out.mkdir(parents=True)
        (out / "Celeste.png").write_bytes(b"owner's own")
        self.run_job(FakeSGDB())
        self.assertEqual((out / "Celeste.png").read_bytes(), b"owner's own")
        self.run_job(FakeSGDB(), replace=True)
        self.assertNotEqual((out / "Celeste.png").read_bytes(), b"owner's own")

    def test_second_run_is_served_from_the_cache(self):
        net = FakeSGDB()
        self.run_job(net, replace=True)
        first = len(net.calls)
        self.assertGreater(first, 0)
        self.run_job(net, replace=True)
        self.assertEqual(len(net.calls), first)

    def test_api_requests_are_spaced_out(self):
        sleeps = []
        job = jobs.PortsJob(self.card, self.client(FakeSGDB(), sleeps))
        job.run()
        self.assertTrue(sleeps)
        self.assertTrue(all(s <= sgdb.API_GAP + 1e-9 for s in sleeps))
        # 3 searches + 2 grid lists, one API_GAP apart: at least 4 gaps waited
        self.assertGreaterEqual(sum(sleeps), 4 * sgdb.API_GAP - 1e-6)

    def test_bad_key_stops_with_a_clear_message_and_key_never_in_urls(self):
        net = FakeSGDB(status=401)
        job = self.run_job(net)
        self.assertIn("refused the API key", job.progress.message)
        self.assertTrue(all("user-key-123" not in url for url, _ in net.calls))
        self.assertEqual(net.calls[0][1]["Authorization"], "Bearer user-key-123")


class NamesTests(unittest.TestCase):
    def test_search_names(self):
        self.assertEqual(jobs.search_name("DomeKeeper"), "Dome Keeper")
        self.assertEqual(jobs.search_name("Risk of Rain (2013)"), "Risk of Rain")
        self.assertEqual(jobs.search_name("hollow_knight"), "hollow knight")
        self.assertEqual(jobs.search_name("x", "Shovel Knight"), "Shovel Knight")
        # the owner's Switch folder (2026-11-28): a dump's version number isn't part of the name
        self.assertEqual(jobs.search_name("The Legend of Zelda Echoes of Wisdom v1.0.2"),
                         "The Legend of Zelda Echoes of Wisdom")
        self.assertEqual(jobs.search_name("Doom v2"), "Doom v2")


class CardTests(unittest.TestCase):
    def test_finds_only_folders_with_roms_and_system(self):
        with tempfile.TemporaryDirectory() as t:
            good = Path(t) / "good"
            make_card(good)
            (Path(t) / "bad" / "roms").mkdir(parents=True)
            found = cards.find_cards([good, Path(t) / "bad"])
            self.assertEqual([c.root for c in found], [good])
            self.assertEqual(found[0].data, good / "system" / "cartshelf")   # a card with neither folder: the new one


class SettingsTests(unittest.TestCase):
    def test_key_saved_on_this_pc_only(self):
        with tempfile.TemporaryDirectory() as t:
            os.environ["CARTSHELF_HELPER_HOME"] = t
            try:
                s = store.Settings()
                s["sgdb_key"] = "abc"
                s.save()
                self.assertEqual(store.Settings()["sgdb_key"], "abc")
                self.assertEqual(store.Settings().path.parent, Path(t))
            finally:
                del os.environ["CARTSHELF_HELPER_HOME"]


def ss_answer(medias):
    return 200, json.dumps({"response": {"jeu": {"medias": medias}}}).encode()


class RetroVideoTests(Base):
    def test_one_screenscraper_lookup_gives_art_and_video(self):
        calls = []
        mp4 = b"\0\0\0\x18ftypmp42" + b"\0" * 2000

        def net(url):
            calls.append(url)
            if "jeuInfos.php" in url:
                return ss_answer([
                    {"type": "box-2D", "region": "us", "url": "https://ss/box.png"},
                    {"type": "video-normalized", "region": "wor", "url": "https://ss/v.mp4"}])
            if url.endswith("box.png"):
                return 200, png(50, 50)
            if url.endswith("v.mp4"):
                return 200, mp4
            return 404, b""
        acc = Accounts(ss_devid="d", ss_devpassword="p")
        job = jobs.RetroJob(self.card, acc, videos=True, get=net, pause=0, ffmpeg="")   # no trimming
        job.run()
        self.assertEqual(sum("jeuInfos.php" in u for u in calls), 1)
        self.assertEqual((self.card.data / "videos" / "gba" / "Kirby (USA).mp4").read_bytes(), mp4)
        self.assertTrue(list((self.card.data / "boxart" / "gba").glob("Kirby (USA).*")))

    def test_no_videos_without_screenscraper(self):
        job = jobs.RetroJob(self.card, Accounts(), videos=True, get=lambda u: (404, b""), pause=0)
        self.assertFalse(job.videos)


if __name__ == "__main__":
    unittest.main()


from scrapehelper import formatter  # noqa: E402

FFMPEG = formatter.find_ffmpeg()


class FitPicturesTests(Base):
    def test_big_skraper_photo_gets_a_small_copy_and_the_original_stays(self):
        media = self.card.roms / "gba" / "media" / "cartphotos"
        media.mkdir(parents=True)
        big = media / "Kirby (USA).png"
        carts.init()
        s = pygame.Surface((1200, 800), pygame.SRCALPHA)
        s.fill((10, 200, 10, 255), (100, 100, 1000, 600))      # see-through edges: a cart photo
        pygame.image.save(s, str(big))
        before = big.read_bytes()
        job = formatter.FormatJob(self.card, videos=False)
        job.run()
        out = self.card.data / "cartphotos" / "gba" / "Kirby (USA).png"
        self.assertEqual(pygame.image.load(str(out)).get_size(), (640, 427))
        self.assertEqual(big.read_bytes(), before)
        self.assertEqual(job.stats["pictures"], 1)
        job = formatter.FormatJob(self.card, videos=False)   # second run: nothing to do
        job.run()
        self.assertEqual(job.stats["pictures"], 0)

    def test_fresh_download_is_shrunk_in_place_as_jpg_when_opaque(self):
        folder = self.card.data / "boxart" / "gba"
        folder.mkdir(parents=True)
        (folder / "Kirby (USA).png").write_bytes(png(1000, 1000))
        formatter.FormatJob(self.card, videos=False,
                            fresh=[folder / "Kirby (USA).png"]).run()
        self.assertFalse((folder / "Kirby (USA).png").exists())
        self.assertEqual(pygame.image.load(str(folder / "Kirby (USA).jpg")).get_size(), (640, 640))

    def test_owners_own_pictures_and_ports_carts_are_left_alone(self):
        folder = self.card.data / "cartphotos" / "ports"
        folder.mkdir(parents=True)
        cart = folder / "Celeste.png"
        cart.write_bytes(png(600, 900))
        self.assertEqual(formatter.fresh_files(self.card, 0), [])
        formatter.FormatJob(self.card, videos=False).run()
        self.assertEqual(pygame.image.load(str(cart)).get_size(), (600, 900))


@unittest.skipUnless(FFMPEG, "no ffmpeg on this PC")
class FitVideoTests(Base):
    def clip(self, path, size="1280x720", seconds=3, audio=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate=30:d={seconds}"]
        if audio:
            cmd += ["-f", "lavfi", "-i", f"sine=d={seconds}"]
        cmd += formatter.encoder(FFMPEG)[:2] + [str(path)]
        formatter._run(cmd, check=True)
        return path

    def test_skraper_clip_becomes_a_small_silent_clip_in_cartshelfs_folder(self):
        src = self.clip(self.card.roms / "gba" / "videos" / "Kirby (USA)-video.mp4")
        before = src.read_bytes()
        job = formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG)
        job.run()
        out = self.card.data / "videos" / "gba" / "Kirby (USA).mp4"
        info = formatter.probe(FFMPEG, out)
        self.assertEqual(info["codec"], "h264")
        self.assertLessEqual(info["w"], formatter.VIDEO_W)
        self.assertLessEqual(info["h"], formatter.VIDEO_H)
        self.assertFalse(info["audio"])
        self.assertTrue(formatter.small_enough(info), info)
        self.assertEqual(src.read_bytes(), before)

    def test_own_ports_clip_is_replaced_and_no_original_kept_by_default(self):
        # owner, 2026-11-22: originals not kept unless the user asks
        own = self.clip(self.card.data / "videos" / "ports" / "Celeste.mp4", "1920x1080", 2)
        formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG).run()
        self.assertTrue(formatter.small_enough(formatter.probe(FFMPEG, own)))
        self.assertFalse((self.card.data / "videos" / "_originals").exists())
        job = formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG)
        job.run()                                          # already fitted: left alone
        self.assertEqual(job.stats["videos"], 0)
        self.assertEqual(job.stats["kept"], 1)

    def test_keep_originals_keeps_a_copy(self):
        own = self.clip(self.card.data / "videos" / "ports" / "Celeste.mp4", "1920x1080", 2)
        size = own.stat().st_size
        keep = formatter.VideoSettings(keep_originals=True)
        formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG, settings=keep).run()
        kept = self.card.data / "videos" / "_originals" / "ports" / "Celeste.mp4"
        self.assertEqual(kept.stat().st_size, size)

    def test_long_clip_is_trimmed_to_the_loop_length_after_a_black_intro(self):
        src = self.card.roms / "gba" / "videos" / "Kirby (USA)-video.mp4"
        src.parent.mkdir(parents=True, exist_ok=True)
        # 4 s of black (a studio intro), then 40 s of picture
        formatter._run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=640x360:r=30:d=4",
                        "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:d=40", "-filter_complex",
                        "[0:v][1:v]concat=n=2:v=1[v]", "-map", "[v]",
                        *formatter.encoder(FFMPEG)[:2], str(src)], check=True)
        self.assertGreaterEqual(formatter.pick_start(FFMPEG, src, 44.0, 15), 4.0)
        settings = formatter.VideoSettings(seconds=10)
        formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG, settings=settings).run()
        out = formatter.probe(FFMPEG, self.card.data / "videos" / "gba" / "Kirby (USA).mp4")
        self.assertAlmostEqual(out["seconds"], 10, delta=0.6)
        self.assertLessEqual(max(out["w"], out["h"]), 320)
        self.assertTrue(formatter.small_enough(out, settings), out)

    def test_pc_quality_keeps_sound_when_asked(self):
        src = self.clip(self.card.roms / "gba" / "videos" / "Kirby (USA)-video.mp4", "1920x1080", 3)
        settings = formatter.VideoSettings(profile=formatter.PC, seconds=10, sound=True)
        formatter.FormatJob(self.card, pictures=False, ffmpeg=FFMPEG, settings=settings).run()
        out = formatter.probe(FFMPEG, self.card.data / "videos" / "gba" / "Kirby (USA).mp4")
        self.assertTrue(out["audio"])
        self.assertEqual((out["w"], out["h"]), (1280, 720))
        self.assertTrue(src.is_file())                     # Skraper's own clip stays

    def test_downloaded_clip_is_trimmed_and_the_download_deleted(self):
        clip = self.clip(Path(self.tmp.name) / "dl.mp4", "1280x720", 20, audio=True).read_bytes()
        os.environ["CARTSHELF_HELPER_HOME"] = str(Path(self.tmp.name) / "home")
        try:
            def net(url):
                if "jeuInfos.php" in url:
                    return ss_answer([{"type": "video", "region": "wor", "url": "https://ss/v.mp4"}])
                return (200, clip) if url.endswith("v.mp4") else (404, b"")
            acc = Accounts(ss_devid="d", ss_devpassword="p")
            job = jobs.RetroJob(self.card, acc, art=False, videos=True, get=net, pause=0, ffmpeg=FFMPEG,
                                settings=formatter.VideoSettings(seconds=10))
            job.run()
            out = formatter.probe(FFMPEG, self.card.data / "videos" / "gba" / "Kirby (USA).mp4")
            self.assertAlmostEqual(out["seconds"], 10, delta=0.6)
            self.assertFalse(out["audio"])
            self.assertEqual(list((Path(self.tmp.name) / "home" / "cache" / "trim").iterdir()), [])
        finally:
            del os.environ["CARTSHELF_HELPER_HOME"]


class TrimChoiceTests(unittest.TestCase):
    def test_start_after_an_early_black_intro(self):
        self.assertAlmostEqual(formatter.choose_start(60, 15, [2.5, 6.0]), 6.2)

    def test_late_black_is_ignored_and_long_clips_skip_a_little(self):
        self.assertEqual(formatter.choose_start(60, 15, [35.0]), formatter.SKIP_LONG)

    def test_short_clips_start_at_zero_and_never_run_past_the_end(self):
        self.assertEqual(formatter.choose_start(12, 15, [3.0]), 0.0)
        self.assertEqual(formatter.choose_start(20, 15, [18.0]), 5.0)

    def test_sizes_for_estimates(self):
        self.assertEqual(formatter.VideoSettings().seconds, 10)          # owner: 10 s by default
        self.assertEqual(store.Settings.DEFAULTS["length"], 10)
        self.assertAlmostEqual(formatter.VideoSettings().mb, 0.325, places=3)
        self.assertAlmostEqual(formatter.VideoSettings(profile=formatter.PC, sound=True).mb, 3.245, places=3)


class PlaceTests(unittest.TestCase):
    def test_pc_place_reads_cartshelfs_rom_folder_and_adds_the_pc_systems(self):
        with tempfile.TemporaryDirectory() as t:
            os.environ["CARTSHELF_PC_DATA"] = t
            try:
                from unittest import mock
                with mock.patch.object(cards, "pc_default_roms", return_value=None):
                    self.assertIsNone(cards.pc_place().roms_dir)
                (Path(t) / "config.json").write_text(json.dumps({"roms_dir": "D:/Games/roms"}))
                place = cards.pc_place()
                self.assertEqual(place.roms, Path("D:/Games/roms"))
                self.assertEqual(place.data, Path(t))
                (Path(t) / "config.json").write_text(json.dumps({"roms_dir": "E:/Other"}), encoding="utf-8-sig")      # changed by hand, with a mark
                self.assertEqual(cards.pc_place().roms, Path("E:/Other"))
                (Path(t) / "config.json").write_text(json.dumps({"roms_dir": "D:/Games/roms"}))
                ids = [s.id for s in cards.systems_for(place)]
                self.assertIn("ps2", ids)
                self.assertNotIn("ports", ids)
                self.assertNotIn("steam", ids)
                self.assertIn("ports", [s.id for s in cards.systems_for(cards.Card(Path(t)))])
            finally:
                del os.environ["CARTSHELF_PC_DATA"]


class PcRomFolderTests(unittest.TestCase):
    """The helper finds the ROMs the way CartShelf PC does (pc.setup): its settings, then the PC
    profile's default folder if it exists, then the user's ES-DE / EmuDeck ROM folder."""

    def setUp(self):
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        os.environ["CARTSHELF_PC_DATA"] = str(self.data)
        self.esde_roms = self.root / "Emulation" / "roms"
        self.esde_roms.mkdir(parents=True)
        self.default = self.root / "default-roms"           # doesn't exist yet
        self.patches = [mock.patch.object(cards, "_profile_default", return_value=self.default),
                        mock.patch.object(cards, "_esde_roms", return_value=self.esde_roms)]
        for m in self.patches:
            m.start()

    def tearDown(self):
        for m in self.patches:
            m.stop()
        del os.environ["CARTSHELF_PC_DATA"]
        self.tmp.cleanup()

    def test_es_de_folder_when_cartshelf_names_none(self):
        self.assertEqual(cards.pc_place().roms, self.esde_roms)

    def test_cartshelfs_own_setting_wins(self):
        (self.data / "config.json").write_text(json.dumps({"roms_dir": "D:/Mine"}))
        self.assertEqual(cards.pc_place().roms, Path("D:/Mine"))

    def test_the_pc_default_folder_wins_over_es_de_when_it_exists(self):
        self.default.mkdir()
        self.assertEqual(cards.pc_place().roms, self.default)

    def test_no_es_de_and_no_default_means_none(self):
        from unittest import mock
        with mock.patch.object(cards, "_esde_roms", return_value=None):
            self.assertIsNone(cards.pc_place().roms_dir)


class MatchTests(unittest.TestCase):
    def test_sequel_numbers_must_match(self):
        found = [{"id": 3, "name": "Fallout 3"}, {"id": 2, "name": "Fallout 2"}]
        best, sim = sgdb.pick(found, "Fallout 2")
        self.assertEqual(best["id"], 2)
        self.assertTrue(sgdb.good_match(best, sim, "Fallout 2"))
        best, sim = sgdb.pick(found[:1], "Fallout 2")
        self.assertFalse(sgdb.good_match(best, sim, "Fallout 2"))
        self.assertEqual(sgdb.numbers("Final Fantasy VII"), {"7"})
        # the owner's Switch folder (2026-11-28): "Hades 2" is SteamGridDB's "Hades II", never "Hades"
        for name, ok in (("Hades II", True), ("Hades", False), ("Hades III", False)):
            best, sim = sgdb.pick([{"id": 1, "name": name}], "Hades 2")
            self.assertEqual(sgdb.good_match(best, sim, "Hades 2"), ok, name)

    def test_and_is_also_searched_as_an_ampersand(self):
        asked = []

        def net(url, headers):
            asked.append(url.rsplit("/", 1)[1])
            hits = {"Mario%20%26%20Luigi%20Brothership": [{"id": 7, "name": "Mario & Luigi: Brothership"}],
                    "Mario%20and%20Luigi%20Brothership": [{"id": 1, "name": "Mari and Bayu - The Road Home"}],
                    "Dungeons%20and%20Dragons": [{"id": 3, "name": "Dungeons and Dragons"}]}
            return 200, json.dumps({"success": True, "data": hits.get(url.rsplit("/", 1)[1], [])}).encode()
        with tempfile.TemporaryDirectory() as t:
            c = sgdb.Client("k", Path(t), get=net, sleep=lambda s: None)
            found = c.search("Mario and Luigi Brothership")
            best, sim = sgdb.pick(found, "Mario and Luigi Brothership")
            self.assertEqual(best["id"], 7)
            self.assertTrue(sgdb.good_match(best, sim, "Mario and Luigi Brothership"))
            asked.clear()
            self.assertEqual([g["id"] for g in c.search("Dungeons and Dragons")], [3])
            self.assertEqual(asked, ["Dungeons%20and%20Dragons"])               # a good match: asked once only

    def test_subtitle_wins_over_a_fan_remake(self):
        found = [{"id": 9, "name": "Fallout 2 Remake 3D", "release_date": 1665792000},
                 {"id": 2, "name": "Fallout 2: A Post Nuclear Role Playing Game", "release_date": 912499200}]
        self.assertEqual(sgdb.pick(found, "Fallout 2")[0]["id"], 2)


from scrapehelper import devkeys  # noqa: E402


class DevKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["CARTSHELF_HELPER_HOME"] = self.tmp.name
        sys.modules.pop("scrapehelper_dev", None)

    def tearDown(self):
        del os.environ["CARTSHELF_HELPER_HOME"]
        sys.modules.pop("scrapehelper_dev", None)
        self.tmp.cleanup()

    def test_local_file_gives_developer_access_but_is_never_saved_to_the_card(self):
        self.assertFalse(devkeys.has_developer())
        devkeys.local_file().write_text(json.dumps({"devid": "dev-x", "devpassword": "pw-123456"}))
        card = Path(self.tmp.name) / "accounts.json"
        acc = Accounts.load(card)
        acc.ss_user = "player"
        run = devkeys.for_run(acc)
        self.assertTrue(run.ss_ready)
        self.assertEqual(run.ss_user, "player")
        run.save()                                  # a copy with no path: writes nothing
        self.assertFalse(card.exists())
        self.assertEqual(acc.ss_devid, "")          # the user's own accounts untouched

    def test_built_in_module_is_scrambled_and_wins(self):
        src = devkeys.module_source("dev-built", "secret-pass-99")
        self.assertNotIn("secret-pass-99", src)
        self.assertNotIn("dev-built", src)
        mod = type(sys)("scrapehelper_dev")
        exec(src, mod.__dict__)
        sys.modules["scrapehelper_dev"] = mod
        devkeys.local_file().write_text(json.dumps({"devid": "a", "devpassword": "b"}))
        self.assertEqual(devkeys.developer(), ("dev-built", "secret-pass-99"))

    def test_users_own_dev_credentials_on_the_card_still_win(self):
        devkeys.local_file().write_text(json.dumps({"devid": "a", "devpassword": "b"}))
        acc = Accounts(ss_devid="own", ss_devpassword="own-pw")
        self.assertEqual(devkeys.for_run(acc).ss_devid, "own")


from scrapehelper import plan  # noqa: E402


class PlanTests(Base):
    def test_rows_count_new_pictures_and_videos_per_shelf_after_trimming(self):
        want = plan.Want(groups={"retro", "ports"})
        acc = Accounts(ss_devid="d", ss_devpassword="p")
        rows = {r.sid: r for r in plan.count(self.card, want, acc, has_sgdb_key=True)}
        self.assertEqual(rows["gba"].games, 1)
        self.assertEqual(rows["gba"].new_pics, 1)
        self.assertEqual(rows["gba"].new_videos, 1)
        self.assertEqual(rows["ports"].games, 3)            # CartShelf.sh / RetroShelf.sh aren't games
        self.assertEqual(rows["ports"].new_videos, 0)       # Ports: own clips only
        tot = plan.totals(rows.values(), want, free_bytes=10**9)
        # gba: a picture + a video; Ports: 3 carts + up to 3 Steam trailers (no clips yet)
        self.assertEqual((rows["ports"].new_trailers, rows["ports"].new_covers), (3, 0))   # trailers first (trailers.py)
        expect = (1 * want.settings.profile.pic_mb + 1 * want.settings.mb + 3 * want.settings.profile.pic_mb
                  + 3 * want.settings.mb + 3 * plan.PORT_COMPOSE_MB)      # ... and 3 hero + logo pairs
        self.assertAlmostEqual(tot.mb, expect, places=3)
        self.assertAlmostEqual(tot.need_mb, expect * plan.SPARE, places=3)
        self.assertTrue(tot.fits)
        self.assertFalse(plan.totals(rows.values(), want, free_bytes=1000).fits)

    def test_without_screenscraper_no_videos_are_promised(self):
        rows = plan.count(self.card, plan.Want(groups={"retro"}), Accounts(), has_sgdb_key=False)
        self.assertEqual([r.new_videos for r in rows], [0])
        self.assertIn("ScreenScraper", rows[0].note)

    def test_existing_art_and_unticked_shelves_cost_nothing(self):
        boxart = self.card.data / "boxart" / "gba"
        boxart.mkdir(parents=True)
        (boxart / "Kirby (USA).png").write_bytes(png(10, 10))
        want = plan.Want(groups={"retro"}, videos=False)
        rows = plan.count(self.card, want, Accounts(), has_sgdb_key=False)
        self.assertEqual(rows[0].new_pics, 0)
        rows[0].on = False
        self.assertEqual(plan.totals(rows, plan.Want(), 10**9).mb, 0)

    def test_longer_loops_and_pc_quality_cost_more(self):
        small = formatter.VideoSettings(seconds=10).mb
        self.assertLess(small, formatter.VideoSettings(seconds=30).mb)
        self.assertLess(formatter.VideoSettings(seconds=30).mb, formatter.VideoSettings(profile=formatter.PC).mb)

    def test_nice_numbers(self):
        self.assertEqual(plan.nice_mb(1500), "1.5 GB")
        self.assertEqual(plan.nice_mb(12.4), "12 MB")
        self.assertEqual(plan.nice_time(30), "about a minute")
        self.assertEqual(plan.nice_time(600), "about 10 minutes")


class GateTests(unittest.TestCase):
    def test_waits_while_cartshelf_runs_then_carries_on(self):
        answers = [True, True, False]
        waits = []
        gate = plan.Gate(on_wait=waits.append, running=lambda: answers.pop(0))
        gate.CHECK_S = 0.01
        gate()
        self.assertEqual(waits, [True, True, False])
        self.assertEqual(answers, [])

    def test_stop_while_waiting_returns(self):
        gate = plan.Gate(cancelled=lambda: True, running=lambda: True)
        gate()                                              # returns at once


try:
    import tkinter as _tk
    _tk.Tk().destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


@unittest.skipUnless(HAVE_TK, "no display for tkinter")
class GuideWindowTests(Base):
    def test_click_through_the_five_steps(self):
        import tkinter as tk
        from scrapehelper import ui
        os.environ["CARTSHELF_HELPER_HOME"] = str(self.root / "home")
        try:
            root = tk.Tk()
            root.withdraw()
            w = ui.Window(root, store.Settings())
            w.set_cards([self.card], str(self.card.root))
            self.assertEqual(str(w.next.cget("state")), "normal")
            w.forward()                                   # 2 accounts & place
            self.assertEqual(w.step, 1)
            w.forward()                                   # 3 space check: counts in the background
            for _ in range(200):
                root.update()
                w.poll()
                if not w.counting:
                    break
                time.sleep(0.02)
            self.assertTrue(w.rows)
            self.assertEqual(w.next.cget("text"), "Download")
            w.free = 1000                                 # a full card: Download is off
            w._show_space()
            self.assertEqual(str(w.next.cget("state")), "disabled")
            self.assertIn("Won't fit", w.verdict.cget("text"))
            # a greyed Next always says why (amber), and accounts never block
            w.show(1)
            self.assertEqual(str(w.next.cget("state")), "normal")          # no accounts at all
            self.assertEqual(w.foot_note.cget("text"), "")
            w.set_cards([], None)
            self.assertEqual(str(w.next.cget("state")), "disabled")
            self.assertIn("Pick where the files go", w.foot_note.cget("text"))
            from unittest import mock
            with mock.patch.object(cards, "pc_place", return_value=cards.Card(self.root, kind="pc", data_dir=self.root)):
                w.v_place.set("pc")
                w._place_changed()
                self.assertIn("Set a ROM folder", w.foot_note.cget("text"))
            w.v_place.set("card")
            w.set_cards([self.card], str(self.card.root))
            w.show(0)
            for v in w.v_groups.values():
                v.set(False)
            w._changed()
            self.assertIn("Pick at least one shelf", w.foot_note.cget("text"))
            # no developer access anywhere: ScreenScraper is greyed out, "coming soon"
            self.assertEqual(str(w.ss_entries[0].cget("state")), "disabled")
            self.assertIn("Coming soon", w.ss_info.cget("text"))
            devkeys.local_file().write_text(json.dumps({"devid": "a", "devpassword": "b"}))
            w._place_changed()
            self.assertEqual(str(w.ss_entries[0].cget("state")), "normal")
            root.destroy()
        finally:
            del os.environ["CARTSHELF_HELPER_HOME"]


class TimeoutTests(unittest.TestCase):
    def test_a_hung_ffmpeg_comes_back_as_a_failure(self):
        import subprocess
        from unittest import mock
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("ffmpeg", 1)):
            done = formatter._run(["ffmpeg", "-i", "x"], timeout=1)
        self.assertEqual(done.returncode, -1)
        self.assertIn("timed out", done.stderr)


sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


class PrivateBuildTests(unittest.TestCase):
    """Owner's rule: our ScreenScraper developer access is never shipped."""

    def test_default_build_has_no_dev_module_and_the_scan_spots_one(self):
        import make_scrape_helper as m
        old_build = m.BUILD
        self.addCleanup(setattr, m, "BUILD", old_build)
        with tempfile.TemporaryDirectory() as t:
            m.BUILD = Path(t)
            os.environ["CARTSHELF_HELPER_HOME"] = t
            try:
                (Path(t) / "gen").mkdir()
                (Path(t) / "gen" / "scrapehelper_dev.py").write_text("old")
                self.assertIsNone(m.dev_module(False))
                self.assertFalse((Path(t) / "gen").exists())          # a leftover module is removed
                with self.assertRaises(SystemExit):                    # asked for, but no local file
                    m.dev_module(True)
                devkeys.local_file().write_text(json.dumps({"devid": "id-x", "devpassword": "pw-secret-1"}))
                gen = m.dev_module(True)
                text = (gen / "scrapehelper_dev.py").read_text()
                self.assertNotIn("pw-secret-1", text)
            finally:
                del os.environ["CARTSHELF_HELPER_HOME"]
        self.assertTrue(m.dev_in_listing(" 0, 12, 34, 'scrapehelper_dev'"))
        self.assertFalse(m.dev_in_listing(" 0, 12, 34, 'scrapehelper.devkeys'"))
        out, zpath = m.outputs(True)
        self.assertIn("PRIVATE", zpath.name)
        self.assertEqual(m.outputs(False)[1].name, "ScrapeHelper.zip")


from scrapehelper import covers  # noqa: E402


class FakeAnimated(FakeSGDB):
    """SteamGridDB with animated covers: grid 50 (portrait) has a .webm preview made by ffmpeg."""

    def __init__(self, webm: bytes):
        super().__init__()
        self.webm = webm

    def __call__(self, url, headers):
        if "types=animated" in url:
            self.calls.append((url, headers))
            gid = int(url.split("/")[-1].split("?")[0])
            data = [{"id": 51, "width": 920, "height": 430, "url": "https://cdn/51.webp",
                     "thumb": "https://cdn/51.webm"},
                    {"id": 50, "width": 600, "height": 900, "url": "https://cdn/50.webp",
                     "thumb": "https://cdn/50.webm", "author": {"name": "mover"}}] if gid == 1 else []
            return 200, json.dumps({"success": True, "data": data}).encode()
        if url.endswith(".webm"):
            self.calls.append((url, headers))
            return 200, self.webm
        return super().__call__(url, headers)


@unittest.skipUnless(FFMPEG, "no ffmpeg on this PC")
class CoverTests(Base):
    def setUp(self):
        super().setUp()
        os.environ["CARTSHELF_HELPER_HOME"] = str(self.root / "home")
        src = self.root / "anim.webm"
        formatter._run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=600x900:rate=30:d=4",
                        "-c:v", "libvpx", "-b:v", "300k", str(src)], check=True)
        if not src.is_file():
            self.skipTest("this ffmpeg can't write a .webm")
        self.net = FakeAnimated(src.read_bytes())

    def tearDown(self):
        del os.environ["CARTSHELF_HELPER_HOME"]
        super().tearDown()

    def ports(self):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        return scan_system(BY_ID["ports"], self.card.roms, self.card.data / "labels")

    def test_a_port_without_a_video_gets_a_portrait_animated_cover_from_the_preview_file(self):
        job = covers.CoversJob(self.card, self.client(self.net), self.ports(), ffmpeg=FFMPEG)
        job.run()
        out = self.card.data / "videos" / "ports" / "Celeste.mp4"
        info = formatter.probe(FFMPEG, out)
        self.assertGreater(info["h"], info["w"])                 # portrait kept
        self.assertLessEqual(info["h"], 320)
        self.assertFalse(info["audio"])
        self.assertTrue(any(u.endswith("50.webm") for u, _ in self.net.calls))       # the preview, not .webp
        self.assertFalse(any(u.endswith(".webp") for u, _ in self.net.calls))
        record = covers.load_record(self.card.data / "videos")
        self.assertEqual(record["ports/Celeste.mp4"]["grid"], 50)
        self.assertEqual(job.progress.found, 1)                  # TMNT / Mystery: none on SteamGridDB

    def test_ports_never_take_a_wide_cover(self):
        net = self.net
        orig = net.__call__

        class WideOnly(FakeAnimated):
            def __call__(self, url, headers):
                if "types=animated" in url:
                    data = [{"id": 51, "width": 920, "height": 430, "url": "https://cdn/51.webp",
                             "thumb": "https://cdn/51.webm"}]
                    return 200, json.dumps({"success": True, "data": data}).encode()
                return orig(url, headers)
        job = covers.CoversJob(self.card, self.client(WideOnly(net.webm)), self.ports(), ffmpeg=FFMPEG)
        job.run()
        self.assertFalse((self.card.data / "videos" / "ports" / "Celeste.mp4").exists())
        self.assertEqual(job.progress.found, 0)

    def test_the_users_own_clip_is_never_replaced(self):
        own = self.card.data / "videos" / "ports" / "Celeste.mp4"
        own.parent.mkdir(parents=True)
        own.write_bytes(b"my own clip")
        covers.CoversJob(self.card, self.client(self.net), self.ports(), ffmpeg=FFMPEG, replace=True).run()
        self.assertEqual(own.read_bytes(), b"my own clip")

    def test_a_screenscraper_video_replaces_a_cover_the_helper_made(self):
        vdir = self.card.data / "videos"
        (vdir / "gba").mkdir(parents=True)
        (vdir / "gba" / "Kirby (USA).mp4").write_bytes(b"cover made earlier")
        covers.save_record(vdir, {"gba/Kirby (USA).mp4": {"grid": 9}})
        mp4 = b"\0\0\0\x18ftypmp42" + b"\0" * 2000

        def net(url):
            if "jeuInfos.php" in url:
                return ss_answer([{"type": "video", "region": "wor", "url": "https://ss/v.mp4"}])
            return (200, mp4) if url.endswith("v.mp4") else (404, b"")
        acc = Accounts(ss_devid="d", ss_devpassword="p")
        jobs.RetroJob(self.card, acc, art=False, videos=True, get=net, pause=0, ffmpeg="").run()
        self.assertEqual((vdir / "gba" / "Kirby (USA).mp4").read_bytes(), mp4)
        self.assertNotIn("gba/Kirby (USA).mp4", covers.load_record(vdir))


class PreviewNameTests(unittest.TestCase):
    def test_link_games_use_their_id_rom_games_their_file_name(self):
        from cartshelf.library import Game, LinkGame
        from cartshelf.systems import BY_ID, PC_SYSTEMS
        epic = next(s for s in PC_SYSTEMS if s.id == "epic")
        g = LinkGame(epic, Path("C:/Games/Fort"), "Fortnite", None, "epic:Fortnite:Release", uri="x")
        self.assertEqual(covers.preview_rel(g), "epic/Fortnite_Release.mp4")
        rom = Game(BY_ID["gba"], Path("roms/gba/Kirby (USA).gba"), "Kirby", None, "gba:Kirby (USA).gba")
        self.assertEqual(covers.preview_rel(rom), "gba/Kirby (USA).mp4")


from scrapehelper import boxart  # noqa: E402


class BoxArtTests(Base):
    """SteamGridDB covers as box art for Switch and the GC / Wii / 3DS games libretro missed."""

    def setUp(self):
        super().setUp()
        self.place = cards.Card(self.root / "pc", kind="pc", roms_dir=self.root / "pc" / "roms",
                                data_dir=self.root / "pc" / "data")
        for sid, name in (("switch", "Celeste.nsp"), ("switch", "Mystery Thing.nsp"), ("gc", "Celeste.rvz")):
            (self.place.roms / sid).mkdir(parents=True, exist_ok=True)
            (self.place.roms / sid / name).write_bytes(b"\0" * 64)

    def games(self, sids=("switch", "gc")):
        return covers.games_for(self.place, list(sids))

    def run_job(self, **kw):
        job = boxart.BoxArtJob(self.place, self.client(FakeSGDB()), self.games(), **kw)
        job.run()
        return job

    def test_games_without_art_get_a_cover_as_box_art_and_a_poor_match_none(self):
        job = self.run_job()
        out = self.place.data / "boxart"
        self.assertTrue(list((out / "switch").glob("Celeste.*")))
        self.assertTrue(list((out / "gc").glob("Celeste.*")))
        self.assertFalse(list((out / "switch").glob("Mystery Thing.*")))     # "Completely Different Game"
        credits = json.loads((out / boxart.CREDITS).read_text(encoding="utf-8"))
        self.assertEqual(credits["switch/Celeste"]["grid"], 11)             # not the Valve-branded 776125
        self.assertEqual(job.progress.found, 2)

    def test_art_the_user_already_has_is_never_replaced(self):
        own = self.place.roms / "switch" / "media" / "covers"                  # e.g. a Skraper / own picture
        mine = self.place.data / "boxart" / "gc"
        mine.mkdir(parents=True)
        (mine / "Celeste.png").write_bytes(png(20, 20))                       # libretro's / the user's
        job = self.run_job(replace=True)
        self.assertEqual(pygame.image.load(str(mine / "Celeste.png")).get_size(), (20, 20))
        self.assertGreaterEqual(job.progress.skipped, 1)

    def test_replace_only_swaps_its_own_earlier_covers(self):
        self.run_job()
        first = next((self.place.data / "boxart" / "switch").glob("Celeste.*")).read_bytes()
        job = self.run_job(replace=True)                                     # ours: allowed to redo
        self.assertEqual(job.progress.skipped, 0)
        self.assertEqual(next((self.place.data / "boxart" / "switch").glob("Celeste.*")).read_bytes(), first)

    def test_3ds_games_get_a_cover_too(self):
        (self.place.roms / "n3ds").mkdir()
        (self.place.roms / "n3ds" / "Celeste.3ds").write_bytes(b"\0" * 64)    # a made-up name: no real 3DS game here
        job = boxart.BoxArtJob(self.place, self.client(FakeSGDB()), self.games(("n3ds",)))
        job.run()
        self.assertTrue(list((self.place.data / "boxart" / "n3ds").glob("Celeste.*")))
        from scrapehelper import plan
        self.assertEqual(plan.group_of("n3ds"), "pcemu")                       # shown with the PC consoles

    def test_other_systems_are_left_to_libretro(self):
        self.assertEqual(set(boxart.SYSTEMS), {"switch", "gc", "wii", "n3ds"})
        (self.place.roms / "ps2").mkdir()
        (self.place.roms / "ps2" / "Celeste.iso").write_bytes(b"\0")
        job = boxart.BoxArtJob(self.place, self.client(FakeSGDB()), self.games(("ps2",)))
        self.assertEqual(job.games, [])


class CommittedSourceTests(unittest.TestCase):
    def test_the_build_takes_the_committed_code_not_the_working_folder(self):
        import subprocess
        import make_scrape_helper as m
        old = m.BUILD
        self.addCleanup(setattr, m, "BUILD", old)
        with tempfile.TemporaryDirectory() as t:
            m.BUILD = Path(t)
            src = m.committed_source()
            head = subprocess.run(["git", "-C", str(m.ROOT), "show", "HEAD:scrapehelper/__init__.py"],
                                  capture_output=True, timeout=60).stdout
            self.assertEqual((src / "scrapehelper" / "__init__.py").read_bytes().replace(b"\r\n", b"\n"),
                             head.replace(b"\r\n", b"\n"))
            self.assertTrue((src / "cartshelf" / "scraper.py").is_file())
            self.assertFalse((src / "tests").exists())


class TitleBarTests(unittest.TestCase):
    def test_plan_by_windows_version_contrast_and_look(self):
        from scrapehelper import ui
        self.assertEqual(ui.title_bar_plan(22631, False, True, "#18181e"),
                         [(20, 1), (35, 0x1e1818)])                 # Windows 11: dark + caption colour
        self.assertEqual(ui.title_bar_plan(19045, False, True, "#18181e"), [(20, 1)])   # Windows 10 22H2
        self.assertEqual(ui.title_bar_plan(18362, False, True, "#18181e"), [(19, 1)])   # 1903: older number
        self.assertEqual(ui.title_bar_plan(17134, False, True, "#18181e"), [])          # too old
        self.assertEqual(ui.title_bar_plan(22631, True, True, "#18181e"), [])           # high contrast
        self.assertEqual(ui.title_bar_plan(22631, False, False, "#f3f3f5"), [])         # a light look

    def test_never_fails(self):
        from scrapehelper import ui

        class Broken:
            def build(self):
                return 22631

            def high_contrast(self):
                return False

            def hwnd(self, root):
                raise OSError("no window")

            def set(self, *a):
                raise AssertionError("not reached")

        class Root:
            def update_idletasks(self):
                pass
        self.assertEqual(ui.dark_title_bar(Root(), "#18181e", api=Broken()), [])

    def test_sets_both_attributes_on_windows_11(self):
        from scrapehelper import ui
        calls = []

        class Fake:
            def build(self):
                return 22631

            def high_contrast(self):
                return False

            def hwnd(self, root):
                return 1234

            def set(self, hwnd, attr, ref, size):
                calls.append((hwnd, attr, ref._obj.value))
                return 0

        class Root:
            def update_idletasks(self):
                pass
        self.assertEqual(ui.dark_title_bar(Root(), "#18181e", api=Fake()), [20, 35])
        self.assertEqual(calls, [(1234, 20, 1), (1234, 35, 0x1e1818)])


@unittest.skipUnless(HAVE_TK, "no display for tkinter")
class WindowIconTests(unittest.TestCase):
    def test_the_helpers_icon_replaces_tks_feather(self):
        import tkinter as tk
        from scrapehelper import ui
        root = tk.Tk()
        root.withdraw()
        try:
            self.assertTrue(ui.window_icon(root))
            sizes = [(im.width(), im.height()) for im in root._cartshelf_icons]
            self.assertEqual(sizes, [(n, n) for n in ui.ICON_SIZES])
        finally:
            root.destroy()

    def test_its_own_icon_not_cartshelfs(self):
        import pygame
        from unittest import mock
        from cartshelf import app_icon
        from scrapehelper import carts, ui
        carts.init()
        self.assertEqual(ui.ICON_SIZES, app_icon.SIZES)
        real, asked = app_icon.draw, []

        def draw(n, helper=False):
            asked.append(helper)
            return real(n, helper)
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        try:
            with mock.patch.object(app_icon, "draw", draw):
                self.assertTrue(ui.window_icon(root))
        finally:
            root.destroy()
        self.assertEqual(asked, [True] * len(ui.ICON_SIZES))
        for n in app_icon.SIZES:
            self.assertNotEqual(pygame.image.tobytes(real(n, True), "RGBA"),
                                pygame.image.tobytes(real(n), "RGBA"), n)

    def test_a_broken_drawing_keeps_tks_icon_quietly(self):
        from unittest import mock
        from cartshelf import app_icon
        from scrapehelper import ui
        shown = []

        class Root:
            def iconphoto(self, *a):
                shown.append(a)
        with mock.patch.object(app_icon, "draw", side_effect=RuntimeError("no drawing")):
            self.assertFalse(ui.window_icon(Root()))
        self.assertEqual(shown, [])

    def test_never_fails(self):
        from scrapehelper import ui

        class NoIcons:
            def iconphoto(self, *a):
                raise RuntimeError("no icons here")
        self.assertFalse(ui.window_icon(NoIcons()))
        self.assertIn(ui.app_id(), (True, False))


class EpicArtTests(Base):
    """SteamGridDB covers for the Epic shelf (owner, 2026-11-22): Epic's own art and the user's own
    picture win; dry run writes nothing."""

    def setUp(self):
        super().setUp()
        from cartshelf.library import LinkGame
        from cartshelf.systems import PC_SYSTEMS
        epic = next(s for s in PC_SYSTEMS if s.id == "epic")
        self.place = cards.Card(self.root / "pc", kind="pc", data_dir=self.root / "pc" / "data")
        self.games = [LinkGame(epic, Path("C:/Games/Celeste"), "Celeste", None, "epic:Salt", uri="x"),
                      LinkGame(epic, Path("C:/Games/Mystery"), "Mystery Thing", None, "epic:Myst", uri="x")]

    def run_job(self, games=None, **kw):
        job = boxart.LinkArtJob(self.place, self.client(FakeSGDB()), games or self.games, **kw)
        job.run()
        return job

    def test_cover_saved_where_cartshelf_pc_reads_it_with_credits(self):
        job = self.run_job()
        folder = self.place.data / boxart.LINK_ART / "epic"
        self.assertTrue(list(folder.glob("Salt.*")))
        self.assertFalse(list(folder.glob("Myst.*")))                      # poor match: nothing
        credits = json.loads((folder / boxart.CREDITS).read_text(encoding="utf-8"))
        self.assertEqual(credits["Salt"]["grid"], 11)                       # never the Valve-branded one
        self.assertEqual(job.progress.found, 1)

    def test_dry_run_lists_matches_and_writes_nothing(self):
        job = self.run_job(dry_run=True)
        self.assertEqual(job.results[0]["status"], "would use this cover")
        self.assertEqual(job.results[0]["grid"], 11)
        self.assertFalse((self.place.data / boxart.LINK_ART).exists())

    def test_epics_own_art_and_the_users_picture_win(self):
        from cartshelf.library import LinkGame
        g = self.games[0]
        own_art = LinkGame(g.system, g.path, g.title, Path("x.png"), g.key, "art", (("art", Path("x.png")),), uri="x")
        job = self.run_job([own_art], replace=True)
        self.assertEqual(job.results[0]["status"], "Epic's own art")
        folder = self.place.data / boxart.LINK_ART / "epic"
        folder.mkdir(parents=True)
        (folder / "Salt.png").write_bytes(b"mine")
        job = self.run_job([g], replace=True)
        self.assertEqual((folder / "Salt.png").read_bytes(), b"mine")
        self.assertEqual(job.results[0]["status"], "your own picture")

    def test_epics_own_cached_cover_and_a_users_label_win(self):
        cache = self.place.data / "cache" / "epic_covers"
        cache.mkdir(parents=True)
        (cache / "Salt.jpg").write_bytes(b"epic's own")
        job = self.run_job([self.games[0]], replace=True)
        self.assertEqual(job.results[0]["status"], "Epic's own art")
        (cache / "Salt.jpg").unlink()
        labels = self.place.data / "labels" / "epic"
        labels.mkdir(parents=True)
        (labels / "Salt.png").write_bytes(b"mine")
        job = self.run_job([self.games[0]], replace=True)
        self.assertEqual(job.results[0]["status"], "your own picture")
        self.assertFalse((self.place.data / boxart.LINK_ART).exists())

    def test_the_file_name_matches_the_preview_rule(self):
        self.assertEqual(boxart.link_art_rel(self.games[0]), "epic/Salt")

    def test_minecraft_gets_a_cover_too(self):
        from cartshelf.library import LinkGame
        from cartshelf.systems import PC_SYSTEMS
        mc = next(s for s in PC_SYSTEMS if s.id == "minecraft")
        g = LinkGame(mc, Path("C:/Games/MC"), "Celeste", None, "minecraft:launcher", uri="x")
        self.assertIn("minecraft", boxart.LINK_SYSTEMS)
        job = self.run_job([g])
        self.assertTrue(list((self.place.data / boxart.LINK_ART / "minecraft").glob("launcher.*")))


class DefaultsTests(unittest.TestCase):
    def test_every_art_option_is_on_by_default(self):
        d = store.Settings.DEFAULTS
        for key in ("art", "videos", "covers", "tidy"):
            self.assertIs(d[key], True, key)
        self.assertEqual(set(d["groups"]), {"retro", "pcemu", "ports", "store"})
        self.assertIs(d["sound"], False)
        self.assertIs(d["keep_originals"], False)
        self.assertIs(d["replace"], False)
        self.assertEqual(d["length"], 10)
        want = plan.Want()
        self.assertTrue(want.art and want.videos and want.covers and want.tidy)

    def test_no_key_never_blocks(self):
        rows = plan.count(cards.Card(Path(tempfile.mkdtemp())), plan.Want(), Accounts(), has_sgdb_key=False)
        self.assertEqual(rows, [])                           # nothing to do is fine; nothing raised


from scrapehelper import shapeart, tidy  # noqa: E402


def png_size(w, h, colour=(30, 120, 200)):
    return png(w, h, colour)


class ShapeNeedsTests(unittest.TestCase):
    def test_tall_cover_needs_a_wide_picture_for_a_master_system_label_only(self):
        self.assertEqual(shapeart.needs(2 / 3, [], ["sms"]), {"wide"})
        self.assertEqual(shapeart.needs(2 / 3, [], ["nes"]), set())
        self.assertEqual(shapeart.needs(2 / 3, [], ["port", "nes", "sms", "snes"]), {"wide"})

    def test_wide_art_needs_a_tall_picture_for_tall_labels(self):
        self.assertEqual(shapeart.needs(2.14, [], ["nes", "port"]), {"tall"})
        self.assertEqual(shapeart.needs(2.14, [], ["snes"]), set())

    def test_a_picture_the_game_already_has_counts(self):
        self.assertEqual(shapeart.needs(2 / 3, [2.1], ["sms"]), set())   # e.g. a wide picture already there

    def test_square_labels_are_left_to_the_crop_or_todays_fit(self):
        self.assertEqual(shapeart.needs(2 / 3, [], ["disc", "hucard"]), set())

    def test_logo_boxes_only_for_noticeable_crops(self):
        self.assertTrue(shapeart.crops_hard(2 / 3, ["stream"]))       # 1.29: a crop worth guarding
        self.assertFalse(shapeart.crops_hard(2 / 3, ["n64"]))         # 1.32: over 1.3, never cropped
        self.assertTrue(shapeart.crops_hard(1.0, ["gb"]))             # 1.17: a crop worth guarding
        self.assertFalse(shapeart.crops_hard(2 / 3, ["port"]))        # 1.02: nothing to lose

    def test_label_table_matches_cartshelfs_carts(self):
        carts.init()
        from cartshelf import art
        checked = 0
        for media, aspect in shapeart.LABEL_ASPECT.items():
            if art.template(media) is None:
                continue
            w, h = art.label_size(media, 600)
            self.assertAlmostEqual(w / h, aspect, delta=0.03, msg=media)
            checked += 1
        if not checked:
            self.skipTest("no cart pictures in this checkout")


class FindLogoTests(unittest.TestCase):
    def test_finds_a_logo_where_it_was_drawn(self):
        from PIL import Image, ImageDraw
        logo = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
        dl = ImageDraw.Draw(logo)
        for i in range(6):
            dl.rectangle((10 + i * 48, 10, 40 + i * 48, 90), fill=(250, 220, 40, 255))
        cover = Image.new("RGB", (600, 900), (20, 40, 90))
        dc = ImageDraw.Draw(cover)
        for y in range(0, 900, 37):
            dc.line((0, y, 600, y + 40), fill=(40, 70, 120), width=3)
        cover.paste(logo.resize((420, 140)), (90, 680), logo.resize((420, 140)))
        box, conf = shapeart.find_logo(cover, logo)                   # the bars span y 694..806
        self.assertGreater(conf, shapeart.LOGO_SURE)
        self.assertLess(abs(box[1] - 680), 60)
        self.assertLess(abs(box[3] - 820), 60)


class WideGrids(FakeSGDB):
    def __call__(self, url, headers):
        if "dimensions=920x430" in url:
            self.calls.append((url, headers))
            data = [{"id": 70, "mime": "image/png", "url": "https://cdn/wide70.png", "width": 920, "height": 430}]
            return 200, json.dumps({"success": True, "data": data}).encode()
        if url.endswith("wide70.png"):
            self.calls.append((url, headers))
            return 200, png_size(920, 430)
        if "/logos/" in url:
            return 200, json.dumps({"success": True, "data": []}).encode()
        return super().__call__(url, headers)


class ShapeArtJobTests(Base):
    def setUp(self):
        super().setUp()
        os.environ["CARTSHELF_HELPER_HOME"] = str(self.root / "home")
        (self.card.roms / "gba" / "Celeste (USA).gba").write_bytes(b"\0" * 64)
        box = self.card.data / "boxart" / "gba"
        box.mkdir(parents=True)
        (box / "Celeste (USA).png").write_bytes(png_size(400, 400))    # a square box on a 1.96 GBA label

    def tearDown(self):
        del os.environ["CARTSHELF_HELPER_HOME"]
        super().tearDown()

    def games(self):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        return scan_system(BY_ID["gba"], self.card.roms, self.card.data / "labels")

    def test_a_square_box_on_a_wide_gba_label_gets_a_wide_picture(self):
        m = tidy.Manifest(self.card)
        job = shapeart.ShapeArtJob(self.card, self.client(WideGrids()), self.games(),
                                   theme=tidy.load_theme(self.card), manifest=m)
        job.run()
        out = self.card.data / "shapes" / "gba" / "Celeste (USA)" / "wide.jpg"
        self.assertEqual(Image_size(out), (640, 299) if Image_size(out)[1] == 299 else (640, 300))
        self.assertIn("shapes/gba/Celeste (USA)/wide.jpg", m.entries)
        self.assertEqual(job.progress.found, 1)
        again = shapeart.plan_game(tidy.load_theme(self.card), self.games()[0], self.card)
        self.assertIsNone(again)                                      # now nothing more to do
        game = self.games()[0]                                        # CartShelf's scan finds it (5f89672)
        self.assertIn(("shape", out), [(k, Path(v)) for k, v in game.choices])
        from cartshelf import art
        kind, path = art.label_choice(tidy.load_theme(self.card), game)
        self.assertEqual((kind, Path(path)), ("shape", out))          # and draws it on the wide GBA label

    def test_no_sure_logo_box_means_the_wide_picture_instead_of_a_crop(self):
        # a 1.6 box on a 1.96 GBA label: a 1.22x crop, fine with a logo box; SteamGridDB has no logo here,
        # and CartShelf cuts at most 1.1x without one, so the 2.14 wide picture (1.09x) is fetched
        (self.card.data / "boxart" / "gba" / "Celeste (USA).png").write_bytes(png_size(400, 250))
        self.assertEqual(shapeart.unsure_kinds(1.6, ["gba"]), {"wide"})
        self.assertEqual(shapeart.unsure_kinds(1.0, ["gb"]), set())      # nothing fits better: today's fit
        job = shapeart.ShapeArtJob(self.card, self.client(WideGrids()), self.games(), theme=tidy.load_theme(self.card))
        job.run()
        self.assertTrue((self.card.data / "shapes" / "gba" / "Celeste (USA)" / "wide.jpg").is_file())
        self.assertFalse((self.card.data / "shapes" / "gba" / "Celeste (USA)" / "logo.json").exists())

    def test_label_scans_and_cart_photos_are_left_alone(self):
        labels = self.card.data / "labels" / "gba"
        labels.mkdir(parents=True)
        (labels / "Celeste (USA).png").write_bytes(png_size(400, 210))   # a real label scan wins
        game = next(g for g in self.games() if g.title.startswith("Celeste"))
        self.assertIsNone(shapeart.plan_game(tidy.load_theme(self.card), game, self.card))


def Image_size(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def bars_logo():
    """A logo find_logo can spot (the same bars as FindLogoTests)."""
    from PIL import Image, ImageDraw
    logo = Image.new("RGBA", (300, 100), (0, 0, 0, 0))
    dl = ImageDraw.Draw(logo)
    for i in range(6):
        dl.rectangle((10 + i * 48, 10, 40 + i * 48, 90), fill=(250, 220, 40, 255))
    return logo


def pil_bytes(im, fmt="PNG"):
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


class ComposeSGDB(FakeSGDB):
    """Celeste with a logo, and a hero and / or a square grid (with or without its title in it)."""

    def __init__(self, hero=True, square=None):
        super().__init__()
        self.hero, self.square = hero, square

    def __call__(self, url, headers):
        from PIL import Image, ImageDraw
        if url.endswith("logo1.png"):
            return 200, pil_bytes(bars_logo())
        if url.endswith("hero1.jpg"):
            return 200, pil_bytes(Image.new("RGB", (1920, 620), (40, 60, 90)), "JPEG")
        if url.endswith(("square33.png", "square34.png")):
            sq = Image.new("RGB", (1024, 1024), (20, 40, 90))
            d = ImageDraw.Draw(sq)
            for y in range(0, 1024, 37):
                d.line((0, y, 1024, y + 40), fill=(40, 70, 120), width=3)
            if url.endswith("square34.png"):
                logo = bars_logo().resize((700, 233))
                sq.paste(logo, (162, 700), logo)
            return 200, pil_bytes(sq)
        path = url[len(sgdb.API):]
        if path.startswith("logos/game/1"):
            data = [{"id": 31, "mime": "image/png", "url": "https://cdn/logo1.png"}]
            return 200, json.dumps({"success": True, "data": data}).encode()
        if path.startswith("heroes/game/1"):
            data = [{"id": 32, "mime": "image/jpeg", "url": "https://cdn/hero1.jpg"}] if self.hero else []
            return 200, json.dumps({"success": True, "data": data}).encode()
        if path.startswith("grids/game/1") and "512x512" in path:
            n = 34 if self.square == "titled" else 33        # its own id: the client caches images by id
            data = [{"id": n, "mime": "image/png", "url": f"https://cdn/square{n}.png"}] if self.square else []
            return 200, json.dumps({"success": True, "data": data}).encode()
        return super().__call__(url, headers)


class ComposeTests(Base):
    """Logo over background (owner, 2026-11-22): hero + logo where no picture fits a label within 1.1x."""

    def setUp(self):
        super().setUp()
        import dataclasses
        os.environ["CARTSHELF_HELPER_HOME"] = str(self.root / "home")
        roms, data = self.card.roms, self.card.data
        (roms / "gb").mkdir()
        (roms / "gb" / "Celeste (USA).gb").write_bytes(b"\0" * 64)
        box = data / "boxart" / "gb"
        box.mkdir(parents=True)
        (box / "Celeste (USA).png").write_bytes(png_size(400, 600))    # a 2:3 cover on a 1.17 Game Boy label
        self.pc = dataclasses.replace(self.card, kind="pc", roms_dir=roms, data_dir=data)
        self.folder = data / "shapes" / "gb" / "Celeste (USA)"

    def tearDown(self):
        del os.environ["CARTSHELF_HELPER_HOME"]
        super().tearDown()

    def games(self, place):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        return [g for g in scan_system(BY_ID["gb"], place.roms, place.data / "labels") if "Celeste" in g.title]

    def run_job(self, place, net):
        m = tidy.Manifest(place)
        job = shapeart.ShapeArtJob(place, self.client(net), self.games(place), theme=tidy.load_theme(place), manifest=m)
        job.run()
        return job, m

    def test_uncovered_labels(self):
        self.assertEqual(shapeart.uncovered([2 / 3], ["gb", "nes", "port"]), ["gb"])
        self.assertEqual(shapeart.uncovered([2 / 3, 1.0], ["gb"]), ["gb"])          # 1.17x: still over 1.1
        self.assertEqual(shapeart.uncovered([1.0], ["gb"], 1.0, logo_ok=True), [])   # a sure logo crop
        self.assertEqual(shapeart.uncovered([1.0], ["nds", "disc"]), [])

    def test_hero_and_logo_on_the_pc(self):
        job, m = self.run_job(self.pc, ComposeSGDB())
        hero, logo = self.folder / "hero.jpg", self.folder / "logo.png"
        self.assertEqual(Image_size(hero)[0], shapeart.HERO_MAX)
        self.assertLessEqual(Image_size(logo)[0], shapeart.LOGO_MAX)
        self.assertFalse((self.folder / "square.jpg").exists())
        self.assertIn("shapes/gb/Celeste (USA)/hero.jpg", m.entries)
        self.assertIn("shapes/gb/Celeste (USA)/logo.png", m.entries)
        self.assertEqual(job.progress.found, 1)
        self.assertIsNone(shapeart.plan_game(tidy.load_theme(self.pc), self.games(self.pc)[0], self.pc))
        from cartshelf import art                                    # CartShelf draws them (30fc821)
        game = self.games(self.pc)[0]
        self.assertEqual(art.label_choice(tidy.load_theme(self.pc), game)[0], "compose")

    def test_never_on_an_sd_card(self):
        # the handheld has no logo-over-background look: nothing to download there
        self.assertIsNone(shapeart.plan_game(tidy.load_theme(self.card), self.games(self.card)[0], self.card))

    # -- Ports on an SD card (owner, 2026-11-23)
    def port_games(self):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        return [g for g in scan_system(BY_ID["ports"], self.card.roms, self.card.data / "labels")
                if g.path.stem == "Celeste"]

    def run_port(self, net, place=None):
        place = place or self.card
        m = tidy.Manifest(place)
        job = shapeart.ShapeArtJob(place, self.client(net), self.port_games(), theme=tidy.load_theme(place), manifest=m)
        job.run()
        return job, m

    def deck_cart(self):
        folder = self.card.data / "cartphotos" / "ports"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "Celeste.png").write_bytes(png_size(600, 900))

    def test_a_port_on_a_card_gets_hero_logo_and_its_titled_square(self):
        self.deck_cart()
        folder = self.card.data / "shapes" / "ports" / "Celeste"
        job, m = self.run_port(ComposeSGDB(square="titled"))
        self.assertEqual(sorted(f.name for f in folder.iterdir()), ["hero.jpg", "logo.png", "square.jpg"])
        self.assertLessEqual(max(Image_size(folder / "square.jpg")), shapeart.PORT_SQUARE_PX)
        self.assertEqual(Image_size(folder / "hero.jpg"), (867, 280))
        self.assertLessEqual(Image_size(folder / "logo.png")[0], 400)
        from PIL import Image
        logo = Image.open(folder / "logo.png")
        self.assertEqual((logo.mode, logo.getchannel("A").getextrema()[0]), ("RGBA", 0))
        self.assertIn("shapes/ports/Celeste/hero.jpg", m.entries)
        self.assertEqual((job.progress.found, job.progress.missing), (2, 0))
        theme = tidy.load_theme(self.card)
        self.assertIsNone(shapeart.plan_game(theme, self.port_games()[0], self.card))     # a second run: nothing
        kinds = dict(self.port_games()[0].choices)                                           # CartShelf finds both
        self.assertEqual(kinds["hero"], folder / "hero.jpg")
        self.assertEqual(kinds["logoart"], folder / "logo.png")
        self.assertEqual(kinds["square"], folder / "square.jpg")
        from cartshelf import art
        self.assertEqual(art.label_choice(theme, self.port_games()[0])[0], "cart")            # its Deck cart stays
        self.assertEqual(art.without_photo(self.port_games()[0])[0], "compose")               # square never wins over it

    def test_a_port_keeps_every_file_already_there_and_gets_only_the_missing_ones(self):
        folder = self.card.data / "shapes" / "ports" / "Celeste"
        folder.mkdir(parents=True)
        (folder / "hero.jpg").write_bytes(b"mine")
        (folder / "logo.png").write_bytes(b"mine too")
        job, _ = self.run_port(ComposeSGDB(square="titled"))
        self.assertEqual(((folder / "hero.jpg").read_bytes(), (folder / "logo.png").read_bytes()), (b"mine", b"mine too"))
        self.assertTrue((folder / "square.jpg").is_file())
        before = (folder / "square.jpg").read_bytes()
        self.run_port(ComposeSGDB(square="titled"))
        self.assertEqual((folder / "square.jpg").read_bytes(), before)

    def test_a_port_never_gets_a_square_without_its_title(self):
        folder = self.card.data / "shapes" / "ports" / "Celeste"
        self.run_port(ComposeSGDB())
        self.assertNotIn("square.jpg", [f.name for f in folder.iterdir()])

    def test_the_folder_is_the_rom_files_stem_not_the_title(self):
        game = self.port_games()[0]
        game.title = "Celeste Plus"
        self.assertEqual(shapeart.shape_dir(self.card, game).name, "Celeste")

    def test_a_port_with_no_hero_gets_its_square_and_no_see_through_logo_gets_nothing(self):
        folder = self.card.data / "shapes" / "ports" / "Celeste"
        job, _ = self.run_port(ComposeSGDB(hero=False, square="titled"))
        self.assertEqual([f.name for f in folder.iterdir()], ["square.jpg"])      # no hero: its titled square only
        self.assertEqual((job.progress.found, job.progress.missing), (1, 0))
        import shutil
        shutil.rmtree(folder)
        from unittest import mock
        self.cache = self.root / "cache3"
        with mock.patch(__name__ + ".bars_logo", lambda: __import__("PIL.Image").Image.new("RGBA", (600, 200), (9, 9, 9, 255))):
            self.run_port(ComposeSGDB())
        self.assertFalse(folder.exists())

    def test_a_port_with_the_users_own_shape_picture_is_left_alone(self):
        folder = self.card.data / "shapes" / "ports" / "Celeste"
        folder.mkdir(parents=True)
        (folder / "mine.png").write_bytes(png_size(64, 64))
        self.run_port(ComposeSGDB())
        self.assertEqual([f.name for f in folder.iterdir()], ["mine.png"])

    def test_launchers_are_not_games(self):
        game = self.port_games()[0]
        theme = tidy.load_theme(self.card)
        self.assertIsNotNone(shapeart.plan_game(theme, game, self.card))
        game.path = game.path.with_name("PortMaster.sh")
        self.assertIsNone(shapeart.plan_game(theme, game, self.card))

    def test_ports_on_a_card_are_counted_and_tidy_keeps_them(self):
        from scrapehelper import plan
        self.deck_cart()
        theme, games = tidy.load_theme(self.card), self.port_games()
        row = plan.Row("ports", "Ports", 1)
        plan._count_shapes(row, theme, games, self.card)
        self.assertEqual((row.new_compose, row.new_wide, row.new_tall), (1, 0, 0))
        self.assertAlmostEqual(row.mb(plan.Want(art=False, videos=False, covers=False, shapes=True)),
                               plan.PORT_COMPOSE_MB)
        self.run_port(ComposeSGDB(square="titled"))
        keep = tidy.in_use(self.card, theme, games)
        for name in ("hero.jpg", "logo.png", "square.jpg"):
            f = self.card.data / "shapes" / "ports" / "Celeste" / name
            self.assertIn(os.path.normcase(os.path.abspath(f)), keep)
        from unittest import mock
        with mock.patch.object(shapeart, "LOGO_FROM", 99.0):         # a shape its Deck picture fits: the square still stays
            keep = tidy.in_use(self.card, theme, games)
        f = self.card.data / "shapes" / "ports" / "Celeste" / "square.jpg"
        self.assertIn(os.path.normcase(os.path.abspath(f)), keep)

    def test_no_hero_a_square_only_with_its_title(self):
        self.run_job(self.pc, ComposeSGDB(hero=False, square="untitled"))
        self.assertFalse((self.folder / "square.jpg").exists())                  # an emblem: never
        self.cache = self.root / "cache2"                                          # SteamGridDB answers are cached
        self.run_job(self.pc, ComposeSGDB(hero=False, square="titled"))
        self.assertEqual(Image_size(self.folder / "square.jpg"), (640, 640))
        self.assertFalse((self.folder / "hero.jpg").exists())

    def test_steam_only_for_the_shape_step(self):
        from unittest import mock
        from cartshelf.library import LinkGame
        from cartshelf.systems import PC_SYSTEMS
        st = next(x for x in PC_SYSTEMS if x.id == "steam")
        g = LinkGame(st, Path("C:/Games/S"), "Celeste", None, "steam:1", uri="steam://rungameid/1")
        self.assertEqual(covers.steam_games(self.card), [])                     # never on an SD card
        with mock.patch.object(covers, "steam_games", return_value=[g]):
            self.assertEqual(covers.games_for(self.pc, ["steam"]), [])           # covers / art jobs: no Steam
            self.assertEqual(covers.games_for(self.pc, ["steam"], with_steam=True), [g])
        with mock.patch.object(shapeart, "steam_local", return_value=True):     # Steam's own hero + logo
            self.assertIsNone(shapeart.plan_game(tidy.load_theme(self.pc), g, self.pc))
        with mock.patch.object(shapeart, "steam_local", return_value=False):
            self.assertTrue(shapeart.plan_game(tidy.load_theme(self.pc), g, self.pc)[5])

    def test_plan_counts_it_and_tidy_keeps_it(self):
        from scrapehelper import plan
        theme = tidy.load_theme(self.pc)
        row = plan.Row("gb", "Game Boy", 1)
        plan._count_shapes(row, theme, self.games(self.pc), self.pc)
        self.assertEqual(row.new_compose, 1)
        self.run_job(self.pc, ComposeSGDB())
        keep = tidy.in_use(self.pc, theme, self.games(self.pc))
        self.assertIn(os.path.normcase(os.path.abspath(self.folder / "hero.jpg")), keep)
        self.assertIn(os.path.normcase(os.path.abspath(self.folder / "logo.png")), keep)


class TidyTests(Base):
    def setUp(self):
        super().setUp()
        (self.card.roms / "gba" / "Celeste (USA).gba").write_bytes(b"\0" * 64)
        self.box = self.card.data / "boxart" / "gba"
        self.box.mkdir(parents=True)
        (self.box / "Kirby (USA).png").write_bytes(png_size(300, 300))
        (self.box / "Celeste (USA).png").write_bytes(png_size(300, 300))
        self.extra = self.card.data / "boxart" / "gba" / "Old Game.png"     # no ROM any more
        self.extra.write_bytes(png_size(300, 300))
        skraper = self.card.roms / "gba" / "media" / "labels"
        skraper.mkdir(parents=True)
        (skraper / "Kirby (USA).png").write_bytes(png_size(300, 200))       # Skraper's: never listed
        self.assertEqual(tidy.record_fresh(self.card, 0), 3)

    def games(self):
        from cartshelf.library import scan_system
        from cartshelf.systems import BY_ID
        return scan_system(BY_ID["gba"], self.card.roms, self.card.data / "labels")

    def test_only_the_helpers_unused_pictures_are_offered(self):
        theme = tidy.load_theme(self.card)
        names = {p.name for p, _ in tidy.unused(self.card, theme, self.games())}
        # Kirby draws Skraper's label scan: the helper's Kirby box art isn't used; Celeste's is
        self.assertEqual(names, {"Kirby (USA).png", "Old Game.png"})
        self.assertNotIn("Celeste (USA).png", names)

    def test_a_cart_editor_choice_is_never_deleted(self):
        theme = tidy.load_theme(self.card)
        theme.cart_games = {"gba:Kirby (USA).gba": {"label": str(self.box / "Kirby (USA).png")}}
        names = {p.name for p, _ in tidy.unused(self.card, theme, self.games())}
        self.assertNotIn("Kirby (USA).png", names)

    def test_delete_removes_them_and_forgets_them(self):
        from unittest import mock
        theme = tidy.load_theme(self.card)
        files = tidy.unused(self.card, theme, self.games())
        with mock.patch.object(tidy, "recycle_bin_here", return_value=False),                 mock.patch.object(tidy, "to_recycle_bin", return_value=False):   # never the real Recycle Bin
            self.assertEqual(tidy.delete(self.card, files), (0, 0, "ask"))      # no Recycle Bin: only with a yes
            n, b, where = tidy.delete(self.card, files, for_good=True)
        self.assertEqual((n, where), (2, "deleted"))
        self.assertFalse(self.extra.exists())
        self.assertTrue((self.box / "Celeste (USA).png").exists())
        self.assertTrue((self.card.roms / "gba" / "media" / "labels" / "Kirby (USA).png").exists())
        self.assertNotIn("boxart/gba/Old Game.png", tidy.Manifest(self.card).entries)

