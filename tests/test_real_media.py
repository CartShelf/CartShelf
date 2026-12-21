"""Real cart / disc scans from ScreenScraper (owner 2026-12-21: "pull real cartridges, the support media for every
console"): the media order per shape, and a game with box art only asked once more when signed in."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import scraper  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.scraper import (DEFAULT_MEDIA_ORDER, MEDIA_ORDER, SS_ASKED, Accounts, ScrapeJob,  # noqa: E402
                               pick_media)
from cartshelf.systems import BY_ID  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
SS = "https://api.screenscraper.fr/"


def answer(*kinds):
    medias = ",".join('{"type":"%s","url":"https://img/%s","region":"us"}' % (k, k) for k in kinds)
    return ('{"response":{"jeu":{"medias":[%s]}}}' % medias).encode()


class Net:
    def __init__(self, ss_answer):
        self.ss_answer, self.calls = ss_answer, []

    def __call__(self, url):
        self.calls.append(url)
        if url.startswith(SS):
            return 200, self.ss_answer
        if url.startswith("https://img/"):
            return 200, PNG
        return 404, b""


def signed_in() -> Accounts:
    return Accounts(ss_user="me", ss_password="pw", ss_devid="dev", ss_devpassword="devpw")


class MediaOrderTests(unittest.TestCase):
    def test_real_media_before_box_art(self):
        for order in (DEFAULT_MEDIA_ORDER, *(MEDIA_ORDER[m] for m in ("disc", "cd", "dvd", "gcdisc", "umd"))):
            self.assertLess(order.index("support-2D"), order.index("box-2D"), order)
            self.assertLess(order.index("support-texture"), order.index("box-2D"), order)
        self.assertEqual(DEFAULT_MEDIA_ORDER[0], "support-texture")       # a cart: the flat label scan first
        self.assertEqual(MEDIA_ORDER["disc"][0], "support-2D")            # a disc: the disc scan first
        self.assertEqual(MEDIA_ORDER["port"], ("box-2D",))

    def test_cart_photo_beats_box_art(self):
        medias = [{"type": "box-2D", "url": "b"}, {"type": "support-2D", "url": "c"}]
        self.assertEqual(pick_media(medias, DEFAULT_MEDIA_ORDER)["url"], "c")


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "Banjo (USA).gba").write_bytes(b"rom")
        box = self.labels.parent / "boxart" / "gba"
        box.mkdir(parents=True)
        (box / "Banjo (USA).png").write_bytes(PNG)

    def games(self):
        return scan_system(BY_ID["gba"], self.roms, self.labels)

    def test_box_art_game_gets_its_label_scan_once_signed_in(self):
        net = Net(answer("box-2D", "support-texture"))
        job = ScrapeJob(self.games(), self.labels, signed_in(), get=net, pause=0)
        job.run()
        self.assertTrue((self.labels / "gba" / "Banjo (USA).png").is_file(), job.progress.message)
        self.assertIn(SS_ASKED + self.games()[0].key, job.asked)
        self.assertEqual(self.games()[0].label_kind, "label")

    def test_no_scan_keeps_box_art_and_never_asks_libretro(self):
        net = Net(answer("box-2D"))
        job = ScrapeJob(self.games(), self.labels, signed_in(), get=net, pause=0)
        job.run()
        self.assertFalse((self.labels / "gba").exists())
        self.assertTrue((self.labels.parent / "boxart" / "gba" / "Banjo (USA).png").is_file())
        self.assertFalse(any("libretro" in u for u in net.calls))
        self.assertEqual(job.progress.missing, 0)

    def test_asked_once_only(self):
        key = self.games()[0].key
        net = Net(answer("support-texture"))
        job = ScrapeJob(self.games(), self.labels, signed_in(), get=net, pause=0, ss_asked={SS_ASKED + key})
        job.run()
        self.assertEqual(net.calls, [])

    def test_signed_out_leaves_box_art_alone(self):
        net = Net(answer("support-texture"))
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0)
        self.assertIsNone(job.ss)
        job.run()
        self.assertFalse(any(u.startswith(SS) for u in net.calls))

    def test_disc_game_gets_the_disc_scan(self):
        (self.roms / "psx").mkdir()
        (self.roms / "psx" / "Spyro (USA).chd").write_bytes(b"disc")
        net = Net(answer("box-2D", "support-texture", "support-2D"))
        job = ScrapeJob(scan_system(BY_ID["psx"], self.roms, self.labels), self.labels, signed_in(), get=net, pause=0)
        job.run()
        self.assertTrue((self.labels.parent / "cartphotos" / "psx" / "Spyro (USA).png").is_file(), job.progress.message)
        self.assertIn("https://img/support-2D", net.calls)

    def test_second_scan_saved_too(self):
        net = Net(answer("box-2D", "support-texture", "support-2D"))
        job = ScrapeJob(self.games(), self.labels, signed_in(), get=net, pause=0)
        job.run()
        self.assertTrue((self.labels / "gba" / "Banjo (USA).png").is_file())                      # the label scan
        self.assertTrue((self.labels.parent / "cartphotos" / "gba" / "Banjo (USA).png").is_file())  # the cart photo
        game = self.games()[0]
        self.assertEqual(game.label_kind, "label")                                                 # the label still shows
        self.assertIn("cart", [k for k, _ in game.choices])                                        # the photo is a choice

    def test_a_scanned_game_gets_only_its_second_scan_later(self):
        lab = self.labels / "gba"
        lab.mkdir(parents=True)
        (lab / "Banjo (USA).png").write_bytes(PNG)
        net = Net(answer("support-texture", "support-2D"))
        job = ScrapeJob(self.games(), self.labels, signed_in(), get=net, pause=0)
        job.run()
        self.assertNotIn("https://img/support-texture", net.calls)
        self.assertIn("https://img/support-2D", net.calls)
        self.assertTrue((self.labels.parent / "cartphotos" / "gba" / "Banjo (USA).png").is_file())
        again = Net(answer("support-texture", "support-2D"))
        ScrapeJob(self.games(), self.labels, signed_in(), get=again, pause=0).run()
        self.assertEqual(again.calls, [])                                                           # both here: nothing asked

    def test_disc_label_scan_is_an_extra_picture(self):
        (self.roms / "psx").mkdir()
        (self.roms / "psx" / "Spyro (USA).chd").write_bytes(b"disc")
        net = Net(answer("support-texture", "support-2D"))
        job = ScrapeJob(scan_system(BY_ID["psx"], self.roms, self.labels), self.labels, signed_in(), get=net, pause=0)
        job.run()
        photos = self.labels.parent / "cartphotos" / "psx"
        self.assertTrue((photos / "Spyro (USA).png").is_file())
        self.assertTrue((photos / "Spyro (USA)" / "ss-label.png").is_file())
        game = scan_system(BY_ID["psx"], self.roms, self.labels)[0]
        self.assertEqual((game.label_kind, Path(game.label).name), ("cart", "Spyro (USA).png"))  # the disc scan shows


if __name__ == "__main__":
    unittest.main()
