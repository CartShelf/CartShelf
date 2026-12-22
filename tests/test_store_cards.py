"""Store / download cards never become a game's cart (owner 2026-12-22, SP 5: a port drawn as a white download card with a
hanging hole). Made-up pictures and names only."""
import io
import json
import unittest.mock
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk, scraper, store_cards  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.scraper import Accounts, ScrapeJob  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402
from tests.test_scraper import FakeNet  # noqa: E402
from tests.test_scrape_one import SS, ss_search  # noqa: E402

pygame.init()


def png(surf) -> bytes:
    out = io.BytesIO()
    pygame.image.save(surf, out, "png")
    return out.getvalue()


def card(w=680, h=980, frame=(247, 247, 247)):
    """A download card: a light frame, a hanging hole at the top, a shop line, the game's square art, see-through corners."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    pygame.draw.rect(s, frame, s.get_rect(), border_radius=30)
    pygame.draw.rect(s, (225, 235, 245), (w * 0.35, h * 0.04, w * 0.3, h * 0.05), border_radius=20)    # the hole
    pygame.draw.rect(s, (230, 40, 40), (w * 0.25, h * 0.18, w * 0.5, h * 0.06))                       # a logo line
    pygame.draw.rect(s, (120, 30, 20), (w * 0.12, h * 0.4, w * 0.76, h * 0.5), border_radius=20)       # the game's art
    return s


def game_card(w=210, h=310):
    """A real tall game card: dark plastic, its label on it."""
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    pygame.draw.rect(s, (35, 35, 38), s.get_rect(), border_radius=12)
    pygame.draw.rect(s, (200, 60, 40), (w * 0.1, h * 0.2, w * 0.8, h * 0.7))
    return s


def flat(size, colour):
    s = pygame.Surface(size)
    s.fill(colour)
    return s


def disc(size=512, label=(250, 250, 250)):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    pygame.draw.circle(s, label, (size // 2, size // 2), size // 2)
    return s


class Picture(unittest.TestCase):
    def test_a_download_card_is_one(self):
        self.assertTrue(store_cards.is_store_card(png(card())))
        self.assertTrue(store_cards.is_store_card(png(card(frame=(255, 255, 255)))))

    def test_real_carts_discs_and_art_are_not(self):
        for picture in (game_card(), disc(), disc(label=(30, 30, 30)), flat((680, 980), (40, 40, 60)),
                        flat((640, 480), (255, 255, 255)), card(980, 680), card(frame=(40, 40, 40))):
            self.assertFalse(store_cards.is_store_card(png(picture)))

    def test_not_a_picture_is_not_one(self):
        self.assertFalse(store_cards.is_store_card(b"not a picture"))
        self.assertFalse(store_cards.is_store_card(b"\x89PNG\r\n\x1a\n" + b"0" * 40))

    def test_header_sizes(self):
        self.assertEqual(store_cards.header_size(png(card(300, 500))), (300, 500))
        out = io.BytesIO()
        pygame.image.save(card(300, 500), out, "jpg")
        self.assertEqual(store_cards.header_size(out.getvalue()), (300, 500))
        self.assertTrue(store_cards.is_store_card(out.getvalue()))


def medias(*items):
    return [{"type": t, "region": r, "url": f"https://img/{n}"} for n, (t, r) in enumerate(items)]


class Scraping(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        (self.roms / "ports").mkdir(parents=True)
        (self.roms / "ports" / "Moon Racer.sh").write_text("#!/bin/sh\n")
        self.acc = Accounts(ss_devid="dev", ss_devpassword="devpw", ss_user="me", ss_password="pw")
        self.game = next(g for g in scan_system(BY_ID["ports"], self.roms, self.labels))
        self.shape = self.labels.parent / "cartphotos" / "ports" / "Moon Racer" / "shape-switchcard.png"
        self.box = self.labels.parent / "boxart" / "ports" / "Moon Racer.png"

    def tearDown(self):
        self.tmp.cleanup()

    def run_port(self, found, pictures):
        answer = ss_search((225, "Moon Racer", found))
        net = FakeNet([(SS + "jeuRecherche.php", answer)] + [(f"https://img/{n}", (200, p)) for n, p in pictures.items()])
        job = ScrapeJob([self.game], self.labels, self.acc, get=net, pause=0, force=True)
        job.run()
        return job

    def test_a_port_takes_the_real_card_over_the_download_card(self):
        found = medias(("support-2D", "us"), ("support-2D", "eu"), ("box-2D", "us"))
        real = png(game_card())
        self.run_port(found, {0: png(card()), 1: real, 2: png(flat((400, 640), (90, 20, 20)))})
        self.assertEqual(self.shape.read_bytes(), real)

    def test_a_port_with_only_a_download_card_gets_its_box_art(self):
        found = medias(("support-2D", "us"), ("box-2D", "us"))
        box = png(flat((400, 640), (90, 20, 20)))
        with self.assertLogs("cartshelf.scraper", "INFO") as logs:
            job = self.run_port(found, {0: png(card()), 1: box})
        self.assertFalse(self.shape.parent.exists() and any(self.shape.parent.iterdir()))
        self.assertEqual(self.box.read_bytes(), box)
        self.assertEqual(job.progress.found, 1)
        self.assertIn("store card skipped", " ".join(logs.output))
        self.assertNotIn("pw", " ".join(logs.output))

    def test_a_picture_the_site_does_not_give_is_asked_for_once(self):
        asked = []

        def get(url, *a, **k):
            asked.append(url)
            return 430, b""
        self.assertEqual(scraper.fetch_media(get, medias(("support-2D", "us"), ("support-2D", "eu"), ("box-2D", "us")),
                                             ("support-2D", "box-2D")), (None, None))
        self.assertEqual(len(asked), 1)

    def test_a_console_game_falls_to_its_box_art(self):
        (self.roms / "gba").mkdir()
        (self.roms / "gba" / "Moon Racer (USA).gba").write_bytes(b"x" * 64)
        game = next(g for g in scan_system(BY_ID["gba"], self.roms, self.labels))
        box = png(flat((400, 640), (90, 20, 20)))
        info = {"header": {}, "response": {"jeu": {"medias": medias(("support-2D", "us"), ("box-2D", "us"))}}}
        net = FakeNet([(SS + "jeuInfos.php", (200, json.dumps(info).encode())),
                       ("https://img/0", (200, png(card()))), ("https://img/1", (200, box))])
        ScrapeJob([game], self.labels, self.acc, get=net, pause=0, force=True).run()
        self.assertFalse((self.labels.parent / "cartphotos" / "gba").exists())
        self.assertEqual((self.labels.parent / "boxart" / "gba" / "Moon Racer (USA).png").read_bytes(), box)


class Sweep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.carts = self.data / "cartphotos"

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, surf):
        p = self.carts / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(png(surf))
        return p

    def test_saved_cards_are_moved_aside_once_and_the_users_pick_stays(self):
        port = self.put("ports/Moon Racer/shape-switchcard.png", card())
        console = self.put("switch/Sky Quest (USA).png", card())
        picked = self.put("switch/Star Hop (USA).png", card())
        real = self.put("switch/Deep Blue (USA).png", game_card())
        games = [("ports/Moon Racer.sh", "ports", "Moon Racer"), ("switch/Sky Quest (USA).nsp", "switch", "Sky Quest (USA)"),
                 ("switch/Star Hop (USA).nsp", "switch", "Star Hop (USA)"), ("switch/Deep Blue (USA).nsp", "switch", "Deep Blue (USA)")]
        moved = store_cards.sweep(self.data, games, picked=[str(picked)])
        self.assertEqual(moved, ["ports/Moon Racer.sh", "switch/Sky Quest (USA).nsp"])
        self.assertFalse(port.exists() or console.exists())
        self.assertTrue((self.data / "cache" / "store-cards" / "ports" / "Moon Racer" / "shape-switchcard.png").is_file())
        self.assertTrue(picked.exists() and real.exists())
        self.put("switch/Sky Quest (USA).png", card())
        self.assertEqual(store_cards.sweep(self.data, games), [])          # once: new downloads are checked as they come


class AppSweep(unittest.TestCase):
    """The app moves saved cards aside before its first art run, asks those games again and rescans."""

    def test_first_art_run_waits_for_it_then_asks_again(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        from cartshelf.scraper import PORT_ASKED, SS_ASKED
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms, data = Path(tmp.name) / "roms", Path(tmp.name) / "data"
        (roms / "ports").mkdir(parents=True)
        (roms / "ports" / "Moon Racer.sh").write_text("#!/bin/sh\n")
        shape = data / "cartphotos" / "ports" / "Moon Racer" / "shape-switchcard.png"
        shape.parent.mkdir(parents=True)
        shape.write_bytes(png(card()))
        app = App(load_config(str(roms), str(data), dry_run=True, windowed=True), headless=True)
        key = next(g.key for g in app.all_games())
        (data / "cache").mkdir(parents=True, exist_ok=True)
        (data / "cache" / "art_asked.json").write_text(json.dumps([key, PORT_ASKED + key, SS_ASKED + key, "other"]))
        app._art_asked_keys = None
        with unittest.mock.patch.object(app, "_start_quiet_scan") as quiet:
            self.assertFalse(app._store_cards_checked())
            for _ in range(500):
                if isinstance(app._store_sweep, list):
                    break
                time.sleep(0.01)
            self.assertFalse(app._store_cards_checked())          # cards were moved: the rescan first
            quiet.assert_called_once()
        self.assertTrue(app._store_cards_checked())
        self.assertFalse(shape.exists())
        self.assertEqual(json.loads((data / "cache" / "art_asked.json").read_text()), ["other"])

    def test_a_picture_that_hangs_as_a_poster_stays(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms, data = Path(tmp.name) / "roms", Path(tmp.name) / "data"
        (roms / "ports").mkdir(parents=True)
        for name in ("Moon Racer", "Sky Quest"):
            (roms / "ports" / f"{name}.sh").write_text("#!/bin/sh\n")
            folder = data / "cartphotos" / "ports" / name
            folder.mkdir(parents=True)
            (folder / "shape-switchcard.png").write_bytes(png(card()))
        app = App(load_config(str(roms), str(data), dry_run=True, windowed=True), headless=True)
        app.desk = [desk.Placement("cat", 100, 100, art="cartphotos/ports/Moon Racer/shape-switchcard.png")]
        self.assertFalse(app._store_cards_checked())
        for _ in range(500):
            if isinstance(app._store_sweep, list):
                break
            time.sleep(0.01)
        self.assertTrue((data / "cartphotos/ports/Moon Racer/shape-switchcard.png").is_file())
        self.assertFalse((data / "cartphotos/ports/Sky Quest/shape-switchcard.png").exists())


if __name__ == "__main__":
    unittest.main()
