"""Scraper tests with a fake network. Run:  python -m unittest discover tests"""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.library import scan_system  # noqa: E402
from cartshelf.scraper import (Accounts, ScrapeJob, ScreenScraper, StopScraping,  # noqa: E402
                                pick_media, rom_info)
from cartshelf.systems import BY_ID  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
JPG = b"\xff\xd8\xff" + b"0" * 32


def ss_game(medias):
    return 200, json.dumps({"response": {"jeu": {"medias": medias}}}).encode()


class FakeNet:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        for prefix, answer in self.routes:
            if url.startswith(prefix):
                return answer(url) if callable(answer) else answer
        return 404, b""


class ScraperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "Anguna (USA).gba").write_bytes(b"rom-bytes")
        (self.roms / "psx").mkdir()
        (self.roms / "psx" / "Disc Game.chd").write_bytes(b"x" * 100)
        self.acc = Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")

    def tearDown(self):
        self.tmp.cleanup()

    def games(self, sid):
        return scan_system(BY_ID[sid], self.roms, self.labels)

    def test_prefers_label_texture_and_region(self):
        medias = [
            {"type": "box-2D", "region": "us", "url": "https://img/box"},
            {"type": "support-texture", "region": "jp", "url": "https://img/tex-jp"},
            {"type": "support-texture", "region": "us", "url": "https://img/tex-us"},
        ]
        self.assertEqual(pick_media(medias, ("support-texture", "box-2D"))["url"], "https://img/tex-us")
        self.assertEqual(pick_media(medias, ("box-2D",))["url"], "https://img/box")
        self.assertIsNone(pick_media(medias, ("wheel",)))

    def test_sends_credentials_and_checksums(self):
        net = FakeNet([("https://api.screenscraper.fr/api2/jeuInfos.php", ss_game([]))])
        game = self.games("gba")[0]
        ScreenScraper(self.acc, net).medias("gba", rom_info(game.path, "gba"))
        q = parse_qs(urlsplit(net.calls[0]).query)
        self.assertEqual(q["devid"], ["dev"])
        self.assertEqual(q["ssid"], ["me"])
        self.assertEqual(q["systemeid"], ["12"])
        self.assertEqual(q["romnom"], ["Anguna (USA).gba"])
        self.assertEqual(len(q["crc"][0]), 8)

    def test_zip_uses_inner_file_crc(self):
        z = self.roms / "gba" / "Zipped.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("Zipped Game.gba", b"abc")
        info = rom_info(z, "gba")
        self.assertEqual(info.name, "Zipped Game.gba")
        self.assertEqual(info.crc, "352441C2")

    def test_job_saves_png_label_that_library_then_uses(self):
        net = FakeNet([
            ("https://api.screenscraper.fr/api2/jeuInfos.php",
             ss_game([{"type": "support-texture", "region": "us", "url": "https://img/tex"}])),
            ("https://img/tex", (200, PNG)),
        ])
        job = ScrapeJob(self.games("gba"), self.labels, self.acc, get=net, pause=0)
        job.run()
        self.assertEqual(job.progress.found, 1, job.progress.message)
        self.assertTrue((self.labels / "gba" / "Anguna (USA).png").is_file())
        self.assertIsNotNone(self.games("gba")[0].label)
        # A second run skips games that already have art.
        job2 = ScrapeJob(self.games("gba"), self.labels, self.acc, get=net, pause=0)
        job2.run()
        self.assertEqual(job2.progress.skipped, 1)

    def test_disc_uses_box_art_and_falls_back_to_thegamesdb(self):
        acc = Accounts(ss_devid="dev", ss_devpassword="devpw", tgdb_key="key")
        tgdb_images = {"data": {"base_url": {"original": "https://cdn/original/"},
                                "images": {"77": [{"side": "back", "filename": "b.jpg"},
                                                  {"side": "front", "filename": "f.jpg"}]}}}
        net = FakeNet([
            ("https://api.screenscraper.fr/api2/jeuInfos.php",
             ss_game([{"type": "support-texture", "region": "us", "url": "https://img/disc-tex"}])),
            ("https://api.thegamesdb.net/v1/Games/ByGameName",
             (200, json.dumps({"data": {"games": [{"id": 77, "game_title": "Disc Game"}]}}).encode())),
            ("https://api.thegamesdb.net/v1/Games/Images", (200, json.dumps(tgdb_images).encode())),
            ("https://cdn/original/f.jpg", (200, JPG)),
        ])
        job = ScrapeJob(self.games("psx"), self.labels, acc, get=net, pause=0)
        job.run()
        # The PS1 case wants box art, ScreenScraper only had the disc label,
        # so TheGamesDB's front cover is used.
        self.assertEqual(job.progress.found, 1, job.progress.message)
        # box art is filed as box art, so a label or cart photo would still win over it
        self.assertTrue((self.labels.parent / "boxart" / "psx" / "Disc Game.jpg").is_file())
        self.assertFalse((self.labels / "psx" / "Disc Game.jpg").exists())
        self.assertEqual(self.games("psx")[0].label_kind, "art")

    def test_bad_login_stops_the_run(self):
        net = FakeNet([("https://api.screenscraper.fr", (403, b"Erreur de login"))])
        with self.assertRaises(StopScraping):
            ScreenScraper(self.acc, net).user_info()
        job = ScrapeJob(self.games("gba"), self.labels, self.acc, get=net, pause=0)
        job.run()
        self.assertIn("refused", job.progress.message)
        self.assertEqual(job.progress.found, 0)

    def test_no_accounts_uses_libretro_box_art(self):
        net = FakeNet([
            # the exact name is missing, the one without "(Rev 1)" exists
            ("https://thumbnails.libretro.com/Nintendo%20-%20Game%20Boy%20Advance/Named_Boxarts/"
             "Anguna%20%28USA%29.png", (200, PNG)),
        ])
        (self.roms / "gba" / "Anguna (USA).gba").rename(self.roms / "gba" / "Anguna (USA) (Rev 1).gba")
        job = ScrapeJob(self.games("gba"), self.labels, Accounts(), get=net, pause=0)
        job.run()
        self.assertEqual(job.progress.found, 1, job.progress.message)
        self.assertTrue(all(u.startswith("https://thumbnails.libretro.com/") for u in net.calls))
        self.assertTrue((self.labels.parent / "boxart" / "gba" / "Anguna (USA) (Rev 1).png").is_file())

    def test_libretro_falls_back_to_its_github_copy_and_then_skips_an_empty_server(self):
        # 2026-11-22: thumbnails.libretro.com was up but empty; the same sets are on GitHub
        from cartshelf.scraper import Libretro
        gh = ("https://raw.githubusercontent.com/libretro-thumbnails/"
              "Nintendo_-_Game_Boy_Advance/master/Named_Boxarts/")
        net = FakeNet([(gh, (200, PNG))])
        lib = Libretro(get=net)
        for n in range(Libretro.SERVER_MISSES):
            self.assertEqual(lib.boxart("gba", f"Game {n} (USA)"), PNG)
        self.assertTrue(any(u.startswith("https://thumbnails.libretro.com/") for u in net.calls))
        net.calls.clear()
        self.assertEqual(lib.boxart("gba", "Later Game (USA)"), PNG)
        self.assertTrue(all(u.startswith(gh) for u in net.calls), net.calls)   # server no longer asked

    def test_libretro_server_is_kept_while_it_answers(self):
        from cartshelf.scraper import Libretro
        net = FakeNet([("https://thumbnails.libretro.com/", (200, PNG))])
        lib = Libretro(get=net)
        for n in range(5):
            lib.boxart("gba", f"Game {n} (USA)")
        self.assertTrue(all(u.startswith("https://thumbnails.libretro.com/") for u in net.calls))

    def test_pc_emulator_systems_have_sources(self):
        from cartshelf.scraper import DISC_SYSTEMS, LIBRETRO_SYSTEMS, SS_SYSTEMS, TGDB_PLATFORMS
        from cartshelf.systems import PC_EMU_SYSTEMS
        for s in PC_EMU_SYSTEMS:
            self.assertIn(s.id, SS_SYSTEMS)
            self.assertIn(s.id, TGDB_PLATFORMS)
        self.assertNotIn("switch", LIBRETRO_SYSTEMS)      # libretro has no Switch set
        self.assertIn("ps2", DISC_SYSTEMS)

    def test_libretro_names(self):
        from cartshelf.scraper import libretro_names
        self.assertEqual(libretro_names("Mario & Luigi - Bowser's Inside Story (USA) (En,Fr,Es)"),
                         ["Mario _ Luigi - Bowser's Inside Story (USA) (En,Fr,Es)",
                          "Mario _ Luigi - Bowser's Inside Story (USA)"])
        self.assertEqual(libretro_names("Kirby - Squeak Squad (USA)"), ["Kirby - Squeak Squad (USA)"])

    def test_cart_photo_from_screenscraper_is_filed_as_cart(self):
        net = FakeNet([
            ("https://api.screenscraper.fr/api2/jeuInfos.php",
             ss_game([{"type": "support-2D", "region": "us", "url": "https://img/card"}])),
            ("https://img/card", (200, PNG)),
        ])
        job = ScrapeJob(self.games("gba"), self.labels, self.acc, get=net, pause=0)
        job.run()
        self.assertEqual(self.games("gba")[0].label_kind, "cart")

    def test_accounts_round_trip(self):
        path = Path(self.tmp.name) / "accounts.json"
        self.acc.path = path
        self.acc.save()
        loaded = Accounts.load(path)
        self.assertEqual(loaded.ss_user, "me")
        self.assertTrue(loaded.ss_ready)

    def test_saving_keeps_the_retroachievements_fields(self):
        import json
        path = Path(self.tmp.name) / "accounts.json"
        path.write_text(json.dumps({"ra_user": "someone", "ra_key": "k123", "ss_user": "old"}), encoding="utf-8")
        acc = Accounts.load(path)
        acc.ss_user = "me"
        acc.save()
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((data["ra_user"], data["ra_key"], data["ss_user"]), ("someone", "k123", "me"))
        path.write_text("{broken", encoding="utf-8")
        self.assertFalse(acc.save())                            # a damaged one stays as it is (owner, 2026-11-23) ...
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")
        self.assertTrue(acc.save(new=True))                     # ... until the person signs out
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["ss_user"], "me")


if __name__ == "__main__":
    unittest.main()
