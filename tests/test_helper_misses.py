"""Scrape Helper: misses remembered, and TheGamesDB never gives another game's cover (fake sources only)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import scraper
from scrapehelper import jobs, misses
from scrapehelper.cards import Card

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        for d in ("card/system", "card/roms/gba"):
            (self.root / d).mkdir(parents=True)
        self.rom = self.root / "card/roms/gba/Moss Keeper.gba"
        self.rom.write_bytes(b"rom")


class MissTests(Base):
    def run_job(self, answer=(404, b""), accounts=None, **kw):
        asked = []

        def get(url):
            asked.append(url)
            return answer(url) if callable(answer) else answer
        job = jobs.RetroJob(Card(self.root / "card"), accounts or scraper.Accounts(), systems=["gba"], pause=0,
                            get=get, ffmpeg="", **kw)
        job.run()
        return job.progress, asked

    def test_a_miss_is_not_asked_again(self):
        p, asked = self.run_job()
        self.assertTrue(asked)
        self.assertEqual(p.missing, 1)
        p, asked = self.run_job()
        self.assertEqual((p.missing, asked), (1, []))      # still counted as not found

    def test_a_changed_file_replace_or_a_new_source_asks_again(self):
        self.run_job()
        self.assertTrue(self.run_job(replace=True)[1])
        self.assertTrue(self.run_job(accounts=scraper.Accounts(tgdb_key="k"), answer=(200, b"{}"))[1])
        self.rom.write_bytes(b"another rom")
        self.assertTrue(self.run_job()[1])

    def test_only_plain_answers_make_a_miss(self):
        for status in (400, 403, 429, 500, 503):
            self.run_job(answer=(status, b""))
            self.assertTrue(self.run_job(answer=(status, b""))[1], status)
        self.run_job(answer=(200, b"<html>come back later"))          # an error page where a picture should be
        self.assertTrue(self.run_job()[1])                            # (404 this time: now it is one)
        self.assertEqual(self.run_job()[1], [])

    def test_one_source_down_is_not_a_miss(self):
        def half(url):
            return (500 if "libretro.com" in url else 404), b""
        self.run_job(answer=half)
        self.assertTrue(self.run_job(answer=half)[1])

    def named(self, picture):
        """ScreenScraper and TheGamesDB name a picture; `picture` is what its own address answers; libretro: 404."""
        games = {"data": {"games": [{"id": 1, "game_title": "Moss Keeper"}]}}
        images = {"data": {"base_url": {"original": "https://cdn/"}, "images": {"1": [{"side": "front", "filename": "f.jpg"}]}}}
        medias = {"response": {"jeu": {"medias": [{"type": "box-2D", "region": "us", "url": "https://img/box"}]}}}

        def answer(url):
            if "jeuInfos" in url:
                return 200, json.dumps(medias).encode()
            if "api.thegamesdb" in url:
                return 200, json.dumps(games if "ByGameName" in url else images).encode()
            return picture if url.startswith(("https://cdn/", "https://img/")) else (404, b"")
        return answer

    def test_a_named_picture_that_fails_is_asked_for_again(self):
        for acc in (scraper.Accounts(tgdb_key="k"), scraper.Accounts(ss_devid="d", ss_devpassword="p")):
            for picture in ((503, b""), (403, b""), (429, b""), (200, b"<html>")):
                self.assertEqual(self.run_job(self.named(picture), acc)[0].found, 0)
                self.assertTrue(self.run_job(self.named(picture), acc)[1], picture)
            self.run_job(self.named((404, b"")), acc)                 # the picture is gone: a plain answer
            self.assertEqual(self.run_job(self.named((404, b"")), acc)[1], [])
            self.assertEqual(self.run_job(self.named((200, PNG)), acc, replace=True)[0].found, 1)
            for f in (self.root / "card").rglob("Moss Keeper.png"):
                f.unlink()

    def test_a_picture_on_the_api_s_own_host_is_still_a_picture(self):
        asked = misses.Asked(lambda url: (200, b"no such media"))
        asked(scraper.SS_API + "mediaJeu.php?media=box-2D")
        self.assertFalse(asked.sure)
        asked.start()
        asked(scraper.SS_API + "jeuInfos.php?crc=1")
        self.assertTrue(asked.sure)

    def test_no_request_is_no_miss(self):
        asked = misses.Asked(lambda url: (404, b""))
        self.assertFalse(asked.sure)

    def test_an_error_is_not_a_miss(self):
        def broken(game):
            raise scraper.ScrapeError("down")
        job = jobs.RetroJob(Card(self.root / "card"), scraper.Accounts(), systems=["gba"], pause=0, ffmpeg="")
        known = misses.Misses("x")
        game = job.games()[0]
        with self.assertRaises(scraper.ScrapeError):
            job._asked(broken, known, misses.Asked(lambda url: (404, b"")))(game)
        self.assertFalse(known.has(game))

    def test_it_is_asked_again_after_a_while_and_holds_no_names(self):
        self.run_job()
        text = misses.Misses("x").file.read_text(encoding="utf-8")
        self.assertNotIn("Moss", text)
        with mock.patch.object(misses, "DAYS", 0):
            self.assertEqual(misses.Misses("x").seen, {})

    def test_a_damaged_list_is_just_empty(self):
        f = misses.Misses("x").file
        f.parent.mkdir(parents=True, exist_ok=True)
        for bad in (b"{", b"[1]", b"\xff", b'{"a": "b", "c": -5}'):
            f.write_bytes(bad)
            self.assertEqual(misses.Misses("x").seen, {})


class TitleTests(unittest.TestCase):
    def url(self, title, *hits):
        games = [{"id": i + 1, "game_title": h} for i, h in enumerate(hits)]
        images = {"data": {"base_url": {"original": "https://cdn/"},
                           "images": {str(i + 1): [{"side": "front", "filename": f"{i + 1}.jpg"}] for i in range(len(hits))}}}

        def get(url):
            return 200, json.dumps({"data": {"games": games}} if "ByGameName" in url else images).encode()
        return scraper.TheGamesDB(scraper.Accounts(tgdb_key="k"), get).boxart_url("gba", title)

    def test_another_game_is_never_taken(self):
        for title, hit in (("Moss Keeper", "Moss Keeper 2"), ("Moss Keeper", "Moss Keepers"), ("Tin Parade 2", "Tin Parade"),
                           ("Moss Keeper II", "Moss Keeper"), ("", "Moss Keeper"), ("???", "!!!"),
                           ("\u304b", "\u304c"),                                  # ka, ga
                           ("\u043c\u043e\u0439", "\u043c\u043e\u0438")):       # Cyrillic short i, i
            self.assertIsNone(self.url(title, hit), (title, hit))

    def test_the_same_title_however_it_is_written(self):
        for title, hit in (("Moss Keeper", "MOSS KEEPER"), ("Moss Keeper, The", "The Moss Keeper"),
                           ("Moss Keeper, The - Dawn", "The Moss Keeper: Dawn"), ("Moss & Tin", "Moss and Tin"),
                           ("Poke Parade", "Pok\u00e9 Parade"), ("Keeper's Row", "Keepers Row"),
                           ("\u30e2\u30b9 \u30ac\u30fc\u30c7\u30f3", "\u30e2\u30b9\u3000\u30ac\u30fc\u30c7\u30f3"),
                           ("\u041c\u043e\u0445 2", "\u043c\u043e\u0445 2")):
            self.assertEqual(self.url(title, "Other Game", hit), "https://cdn/2.jpg", (title, hit))


if __name__ == "__main__":
    unittest.main()
