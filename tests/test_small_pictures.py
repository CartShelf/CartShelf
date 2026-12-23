"""small_pictures.py and the poster search's limits: large pictures are never opened, or made smaller once; it stops in time."""
import io
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import looks, scraper, sgdb_art, small_pictures as sp  # noqa: E402


def picture(w, h, ext="png", seed=1):
    import random
    rnd, s, out = random.Random(seed), pygame.Surface((w, h), 0, 24), io.BytesIO()
    for i in range(54):
        s.fill([rnd.randrange(256) for _ in range(3)], (i % 6 * w // 6, i // 6 * h // 9, w // 6 + 1, h // 9 + 1))
    pygame.image.save(s, out, "x." + ext)
    return out.getvalue()


HUGE = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 30000, 30000) + b"\x08\x06\0\0\0" + b"\0" * 40


class Tests(unittest.TestCase):
    def test_the_size_comes_from_the_first_bytes(self):
        for ext in ("png", "jpg"):
            self.assertEqual(sp.size_of(picture(61, 90, ext)), (61, 90))
        self.assertEqual(sp.size_of(HUGE), (30000, 30000))
        for bad in (b"", b"GIF89a....", b"\xff\xd8", b"\xff\xd8\xff\xe0\x00\x10", b"\x89PNG\r\n\x1a\n"):
            self.assertIsNone(sp.size_of(bad))
            self.assertEqual(sp.small(bad), b"")

    def test_fitting_ones_stay_larger_ones_are_made_smaller_huge_ones_never_opened(self):
        fine = picture(1920, 620)
        self.assertIs(sp.small(fine), fine)
        for ext in ("png", "jpg"):
            w, h = sp.size_of(sp.small(picture(2400, 1600, ext)))
            self.assertLessEqual(w * h, sp.KEEP_PIXELS)
            self.assertAlmostEqual(w / h, 1.5, 1)
        with mock.patch.object(pygame.image, "load", side_effect=AssertionError("opened")):
            self.assertEqual(sp.small(HUGE), b"")

    def test_no_more_than_the_limit_is_read(self):
        class Resp:
            def __init__(self, n):
                self.left = n

            def read(self, n=-1):
                got = self.left if n < 0 else min(n, self.left)
                self.left -= got
                return bytes(got)
        with mock.patch.object(scraper, "MAX_BYTES", 1000):
            self.assertEqual(len(scraper.read_all(Resp(1000))), 1000)
            endless = Resp(10 ** 9)
            self.assertRaises(ValueError, scraper.read_all, endless)
            self.assertGreater(endless.left, 10 ** 9 - 1100)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.asked = []

    def job(self, data):
        def get(url):
            self.asked.append(url)
            return 200, data(url)
        game = N(system=N(id="gba"), path=Path("Sky Quest (USA).gba"), title="Sky Quest", key="gba:x", label=None, choices=())
        job = scraper.ArtFetch(game, ("box-2D",), Path(self.tmp.name), scraper.Accounts(), get=get, more=True)
        job._looks = looks.Looks()
        return job

    def medias(self, n):
        return [("", [{"type": "box-2D", "region": "us", "url": f"u{i}"} for i in range(n)])]

    def test_only_small_ones_are_kept_and_huge_ones_skipped(self):
        job = self.job(lambda url: HUGE if url == "u0" else picture(2000, 3000, "jpg", 5))
        job._more_screenscraper(self.medias(2))
        (path,) = job.found.values()
        w, h = sp.size_of(path.read_bytes())
        self.assertLessEqual(w * h, sp.KEEP_PIXELS)

    def test_it_stops_when_enough_was_downloaded(self):
        with mock.patch.object(sp, "ALL_BYTES", 500):
            self.job(lambda url: b"x" * 300)._more_screenscraper(self.medias(9))
        self.assertEqual(len(self.asked), 2)

    def test_it_stops_when_memory_is_low_and_says_so(self):
        from cartshelf import game_memory
        with mock.patch.object(game_memory, "available_mb", return_value=80.0):
            job = self.job(lambda url: picture(60, 90))
            job.sgdb_key = "not-a-real-key"
            job.run()
        self.assertEqual((self.asked, job.found), ([], {}))
        self.assertEqual(job.message, "not enough free memory for more pictures")

    def test_large_backgrounds_are_asked_for_only_when_there_are_few_small_ones(self):
        for small_ones, asked in ((4, 1), (1, 2)):
            seen = []

            def get(url, headers):
                seen.append(url)
                if "search/" in url:
                    return 200, b'{"data": [{"id": 1, "name": "Sky Quest"}]}'
                n = small_ones if "1920x620" in url else 5 if "3840x1240" in url else 0
                return 200, (b'{"data": [%s]}' % b",".join(b'{"id": %d, "url": "https://cdn2.steamgriddb.com/%d.png"}' % (i, i) for i in range(n))
                             if "/api/" in url else b"")
            got = list(sgdb_art.Client("k", get=get, sleep=lambda s: None).pictures(["Sky Quest"]))
            self.assertEqual((len([u for u in seen if "/heroes/" in u]), len(got)), (asked, 4))


if __name__ == "__main__":
    unittest.main()
