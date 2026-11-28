"""Steam trailer clips for Ports (scrapehelper/trailers.py). A fake Steam and a fake ffmpeg: nothing is asked of the real
store, and no stream is read."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf.pc import steam_trailers as st  # noqa: E402
from cartshelf.scraper import Accounts  # noqa: E402
from scrapehelper import cards, covers, formatter, plan, trailers  # noqa: E402
from scrapehelper.clips import Clips  # noqa: E402

MASTER = "https://video.akamai.steamstatic.com/store_trailers/1/master.m3u8"
PLAYLIST = ("#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=640x360\nlow.m3u8\n"
            "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=854x480\nmid.m3u8\n").encode()


class FakeSteam:
    def __init__(self, store_names=None, movies=True, fail=None):
        self.store_names = store_names or {"Celeste": (504230, "Celeste")}
        self.movies, self.fail, self.asked = movies, fail, []

    def __call__(self, url):
        self.asked.append(url)
        if self.fail:
            raise self.fail
        if "storesearch" in url:
            term = url.split("term=")[1]
            hit = [{"id": i, "name": n} for k, (i, n) in self.store_names.items() if k.replace(" ", "%20") == term]
            return json.dumps({"total": len(hit), "items": hit}).encode()
        if "appdetails" in url:
            appid = url.split("appids=")[1].split("&")[0]
            data = {"movies": [{"name": "Trailer", "highlight": True, "hls_h264": MASTER}]} if self.movies else []
            return json.dumps({appid: {"success": True, "data": data}}).encode()
        if url == MASTER:
            return PLAYLIST
        raise AssertionError(url)


def fake_ffmpeg(cmd, timeout=0, **kw):
    """The grab: writes a piece the size of a real one."""
    Path(cmd[-1]).write_bytes(b"\0" * 30_000)
    return subprocess.CompletedProcess(cmd, 0, "", "")


def fake_trim(ffmpeg, src, dst, settings, cover=False):
    assert cover                                   # from the piece's start, silent
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 4000)
    return ""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        (self.root / "system").mkdir()
        self.card = cards.Card(self.root)
        (self.card.roms / "ports").mkdir(parents=True)
        for name in ("Celeste.sh", "Golden Warden Demo.sh", "CartShelf.sh", "RetroShelf.sh"):  # OLD-NAME: RetroShelf.sh too
            (self.card.roms / "ports" / name).write_bytes(b"x")
        self.vdir = self.card.data / "videos"
        self.clip = self.vdir / "ports" / "Celeste.mp4"
        started = []
        for p in (mock.patch.object(formatter, "_run", side_effect=fake_ffmpeg),
                  mock.patch.object(formatter, "trim", side_effect=fake_trim)):
            started.append(p.start())
            self.addCleanup(p.stop)
        self.grab = started[0]

    def run_job(self, steam=None, replace=False, queries=None):
        steam = steam or FakeSteam()
        job = trailers.TrailersJob(self.card, trailers.games_for(self.card), ffmpeg="ffmpeg", replace=replace,
                                   queries=queries, get=steam)
        job.run()
        return job, steam


class TrailerTests(Base):
    def test_a_port_gets_its_trailer_recorded_and_credited(self):
        job, steam = self.run_job()
        self.assertTrue(self.clip.is_file())
        self.assertTrue(Clips(self.vdir).is_made("ports/Celeste.mp4"))          # _helper.json: the helper's own
        credit = json.loads((self.vdir / trailers.RECORD).read_text(encoding="utf-8"))["ports/Celeste.mp4"]
        self.assertEqual(credit["steam_app"], 504230)
        self.assertEqual((job.progress.found, job.progress.missing), (1, 1))     # Golden Warden: not on the fake store
        self.assertNotIn("CartShelf", " ".join(steam.asked))                    # CartShelf.sh / RetroShelf.sh aren't games

    def test_only_the_name_and_app_id_go_to_steam(self):
        _, steam = self.run_job()
        for url in steam.asked:
            self.assertTrue(url.startswith("https://") and st.on_steam(url))
            self.assertNotRegex(url, r"key=|login|token|password|session")
        grab = self.grab.call_args_list[0].args[0]
        self.assertIn("https,tls,tcp,crypto", grab)
        self.assertIn("https://video.akamai.steamstatic.com/store_trailers/1/low.m3u8", grab)   # Small: the smallest stream with 240 lines or more
        self.assertEqual(grab[grab.index("-ss") + 1], str(trailers.START))

    def test_the_users_own_clip_is_never_replaced(self):
        self.clip.parent.mkdir(parents=True)
        self.clip.write_bytes(b"mine" * 1000)
        job, steam = self.run_job(replace=True)
        self.assertEqual(self.clip.read_bytes(), b"mine" * 1000)
        self.assertEqual(job.progress.skipped, 1)
        (self.vdir / "ports" / "Golden Warden Demo.mkv").write_bytes(b"mine")      # another format beside it
        self.run_job(FakeSteam({"Golden Warden": (1, "Golden Warden")}))
        self.assertFalse((self.vdir / "ports" / "Golden Warden Demo.mp4").exists())

    def test_the_name_map_finds_odd_names(self):
        job, _ = self.run_job(FakeSteam({"Golden Warden": (99, "Golden Warden"), "Celeste": (1, "Celeste")}))
        self.assertTrue((self.vdir / "ports" / "Golden Warden Demo.mp4").is_file())
        self.assertEqual(job.progress.found, 2)

    def test_a_helper_cover_gives_way_to_a_trailer_and_a_made_trailer_stays(self):
        self.clip.parent.mkdir(parents=True)
        self.clip.write_bytes(b"cover" * 1000)
        own = Clips(self.vdir)
        own.add("ports/Celeste.mp4")
        own.save()
        covers.save_record(self.vdir, {"ports/Celeste.mp4": {"grid": 1}})
        self.run_job()
        self.assertNotEqual(self.clip.read_bytes(), b"cover" * 1000)
        self.assertNotIn("ports/Celeste.mp4", covers.load_record(self.vdir))     # CoversJob won't take it back
        job, _ = self.run_job()
        self.assertEqual(job.progress.skipped, 1)                                 # already made: not again

    def test_offline_stops_and_changes_nothing(self):
        job, steam = self.run_job(FakeSteam(fail=urllib.error.URLError("no network")))
        self.assertIn("can't be reached", job.progress.message)
        self.assertEqual(len(steam.asked), 1)
        self.assertFalse(self.vdir.exists() and any(self.vdir.rglob("*.mp4")))
        job, _ = self.run_job(FakeSteam(fail=urllib.error.HTTPError("u", 429, "busy", {}, None)))
        self.assertIn("can't be reached", job.progress.message)

    def test_no_trailer_or_an_odd_answer_skips_that_game(self):
        job, _ = self.run_job(FakeSteam(movies=False))
        self.assertEqual((job.progress.found, job.progress.missing), (0, 2))
        odd = FakeSteam()
        real = odd.__call__
        odd_get = lambda url: b"<html>changed</html>" if "appdetails" in url else real(url)   # noqa: E731
        job = trailers.TrailersJob(self.card, trailers.games_for(self.card), ffmpeg="ffmpeg", get=odd_get)
        job.run()
        self.assertTrue(job.progress.finished)
        self.assertFalse(self.clip.exists())

    def test_only_the_same_name_counts_never_a_sequel(self):
        get = lambda items: (lambda url: json.dumps({"items": items}).encode())   # noqa: E731
        self.assertEqual(trailers.find_app("Celeste", get([{"id": 2, "name": "Celeste Classic"},
                                                           {"id": 1, "name": "CELESTE"}]))["id"], 1)
        self.assertIsNone(trailers.find_app("Celeste", get([{"id": 3, "name": "Celestial Empire Tycoon"}])))
        # the first real run's two wrong picks: a sequel / spin-off never counts, the subtitle or year does
        self.assertEqual(trailers.find_app("Risk of Rain", get([{"id": 632360, "name": "Risk of Rain 2"},
                                                                {"id": 248820, "name": "Risk of Rain (2013)"}]))["id"], 248820)
        self.assertEqual(trailers.find_app("Shovel Knight", get([{"id": 1416050, "name": "Shovel Knight Dig"},
                                                                 {"id": 250760, "name": "Shovel Knight: Treasure Trove"}]))["id"], 250760)
        self.assertIsNone(trailers.find_app("Shovel Knight", get([{"id": 1416050, "name": "Shovel Knight Dig"}])))
        with self.assertRaises(st.Bad):
            trailers.find_app("Celeste", get(None))

    def test_no_ffmpeg_says_so(self):
        job = trailers.TrailersJob(self.card, trailers.games_for(self.card), ffmpeg="", get=FakeSteam())
        job.run()
        self.assertIn("ffmpeg", job.progress.message)


class PlanTests(Base):
    def test_the_estimate_counts_trailers_for_ports(self):
        want = plan.Want(groups={"ports"})
        row = {r.sid: r for r in plan.count(self.card, want, Accounts(), has_sgdb_key=False)}["ports"]
        self.assertEqual((row.new_trailers, row.new_covers), (2, 0))
        self.assertAlmostEqual(row.mb(want), 2 * want.settings.mb, places=4)
        self.assertGreater(row.seconds(want), 0)
        off = plan.Want(groups={"ports"}, videos=False)
        self.assertEqual({r.sid: r for r in plan.count(self.card, off, Accounts(), False)}["ports"].new_trailers, 0)

    def test_the_window_runs_trailers_before_the_covers(self):
        src = (ROOT / "scrapehelper" / "ui.py").read_text(encoding="utf-8")
        src = src[src.index("    def start(self):"):]                     # the run's order, not other words on screen
        self.assertLess(src.index('"Steam trailers for Ports"'), src.index('"Animated covers"'))


if __name__ == "__main__":
    unittest.main()
