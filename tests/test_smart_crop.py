"""Smart crop for posters (owner 12-22): keep titles and logos whole, cut a console banner off completely or not at all, crop
freely where there's no text, and offer a picture for a style only when it fills the shape that way (smart_crop.py)."""
import json
import os
import sys
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pygame  # noqa: E402

from cartshelf import smart_crop, text_area  # noqa: E402


class Plan(unittest.TestCase):
    def test_the_shape_itself_is_left_whole(self):
        self.assertEqual(smart_crop.plan((600, 600), {"b": 0.12, "t": "unsure"}, 1.0), (0, 0, 600, 600))   # banner and all

    def test_no_text_crops_up_to_one_and_a_half(self):
        self.assertIsNotNone(smart_crop.plan((900, 600), {"b": 0, "t": None}, 1.0))
        self.assertIsNone(smart_crop.plan((1000, 600), {"b": 0, "t": None}, 1.0))

    def test_unsure_crops_only_a_little(self):
        self.assertIsNotNone(smart_crop.plan((640, 600), {"b": 0, "t": text_area.UNSURE}, 1.0))
        self.assertIsNone(smart_crop.plan((800, 600), {"b": 0, "t": text_area.UNSURE}, 1.0))

    def test_the_title_stays_whole(self):
        x, y, w, h = smart_crop.plan((900, 600), {"b": 0, "t": [0.6, 0.1, 0.95, 0.3]}, 1.0)   # a title on the right
        self.assertLessEqual(x, 0.6 * 900)
        self.assertGreaterEqual(x + w, 0.95 * 900)
        self.assertIsNone(smart_crop.plan((900, 600), {"b": 0, "t": [0.05, 0.1, 0.95, 0.3]}, 1.0))   # a title right across

    def test_a_banner_is_cut_off_completely_or_kept(self):
        info = {"b": 0.12, "t": None}
        x, y, w, h = smart_crop.plan((600, 600), info, 2 / 3)      # tall from a GBA box: sides cut
        self.assertGreaterEqual(x, round(600 * 0.12))               # never half a banner
        x, y, w, h = smart_crop.plan((600, 700), info, 0.9)  # narrower than the shape: top and bottom cut, banner kept
        self.assertEqual((x, w), (0, 600))

    def test_records_take_box_art_banner_off_only_with_the_whole_title_in_the_circle(self):
        box = {"b": 0.12, "t": [0.25, 0.15, 0.75, 0.35]}             # a GBA box, its title in the upper middle
        x, y, w, h = smart_crop.plan((640, 635), box, 1.0, round_=True, hole=0.18)
        self.assertGreaterEqual(x, round(640 * 0.12))               # the banner cut off
        self.assertEqual(w, h)
        wide = {"b": 0.12, "t": [0.0, 0.0, 1.0, 0.3]}                # its title right across the top: can't sit in the circle
        self.assertIsNone(smart_crop.plan((640, 635), wide, 1.0, round_=True, hole=0.18))
        self.assertIsNotNone(smart_crop.plan((640, 635), {"b": 0.12, "t": None}, 1.0, round_=True))   # no title: the middle
        unsure = {"b": 0.0, "t": text_area.UNSURE}                   # box art that can't be told: still offered (coordinator 12-22)
        self.assertIsNotNone(smart_crop.plan((600, 800), unsure, 1.0, round_=True))
        logo = {"b": 0.0, "t": [0.0, 0.2, 1.0, 0.8], "k": "wheel"}    # a logo is all title: inside the circle, or not offered
        self.assertIsNone(smart_crop.plan((800, 300), logo, 1.0, round_=True))
        self.assertIsNone(smart_crop.plan((600, 600), {"b": 0, "t": text_area.UNSURE, "k": "sstitle"}, 1.0, round_=True))

    def test_logos_and_title_screens_are_barely_cut(self):
        self.assertIsNone(smart_crop.plan((700, 600), {"b": 0, "t": None, "k": "wheel"}, 1.0))
        self.assertIsNone(smart_crop.plan((800, 600), {"b": 0, "t": [0.4, 0.4, 0.6, 0.6], "k": "sstitle"}, 1.0))
        self.assertIsNotNone(smart_crop.plan((800, 600), {"b": 0, "t": [0.4, 0.4, 0.6, 0.6]}, 1.0))

    def test_banners_only_on_gba_and_ds_boxes(self):
        pygame.init()
        box = pygame.Surface((600, 600))
        self.assertEqual(smart_crop.banner(box, "gba"), 0.12)
        self.assertEqual(smart_crop.banner(box, "snes"), 0.0)
        self.assertEqual(smart_crop.banner(pygame.Surface((900, 600)), "gba"), 0.0)   # a screenshot of a GBA game


class Text(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def test_plain_art_has_none(self):
        s = pygame.Surface((300, 200))
        s.fill((40, 120, 200))
        self.assertIsNone(text_area.find(s))

    def test_a_title_band_is_found(self):
        s = pygame.Surface((320, 240))
        s.fill((30, 40, 90))
        for i in range(14):                                         # a row of thick letters near the top
            pygame.draw.rect(s, (250, 230, 60), (40 + i * 17, 30, 8, 40))
            pygame.draw.rect(s, (250, 230, 60), (40 + i * 17, 30, 14, 7))
        got = text_area.find(s)
        self.assertIsInstance(got, tuple)
        x0, y0, x1, y1 = got
        self.assertLess(y0, 30 / 240)
        self.assertGreater(y1, 70 / 240)
        self.assertLess(y1, 0.6)

    def _logo(self, flourish=(250, 250, 250)):
        s = pygame.Surface((300, 450))
        s.fill((30, 40, 80))
        for i in range(12):                                         # lettering across the middle
            pygame.draw.rect(s, (250, 250, 250), (30 + i * 20, 200, 9, 44))
            pygame.draw.rect(s, (250, 250, 250), (30 + i * 20, 200, 16, 8))
        pygame.draw.line(s, flourish, (60, 250), (240, 250), 3)     # a thin swirl just under it...
        pygame.draw.line(s, flourish, (150, 250), (150, 266), 3)    # ...hanging down to a pendant
        return s

    def test_a_logos_flourish_in_its_colour_is_part_of_it(self):
        x0, y0, x1, y1 = text_area.find(self._logo())
        self.assertGreater(y1, 268 / 450)                            # the pendant's tip is inside
        self.assertLess(y1, 0.8)                                     # with only a small margin
        x0, y0, x1, y1 = text_area.find(self._logo(flourish=(200, 60, 40)))
        self.assertLess(y1, 266 / 450)                               # another colour: art, not the logo

    def test_a_shape_in_the_logos_colour_apart_from_it_is_not(self):
        s = self._logo(flourish=(30, 40, 80))
        pygame.draw.circle(s, (250, 250, 250), (150, 330), 40)      # a white moon a little under the title
        x0, y0, x1, y1 = text_area.find(s)
        self.assertLess(y1, 262 / 450)

    def test_kept_once(self):
        s = pygame.Surface((200, 200))
        calls = []
        real = text_area.find
        text_area.find = lambda img: calls.append(1) or None
        try:
            smart_crop.learn("/nowhere/a.png", s)
            smart_crop.learn("/nowhere/a.png", s)
        finally:
            text_area.find = real
        self.assertEqual(len(calls), 1)



class Kept(unittest.TestCase):
    def setUp(self):
        import tempfile
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.pic = os.path.join(self.tmp.name, "a.png")
        s = pygame.Surface((300, 200))
        s.fill((90, 120, 160))
        pygame.image.save(s, self.pic)
        smart_crop._known.clear()
        smart_crop.set_data(self.data)

    def tearDown(self):
        smart_crop._known.clear()
        smart_crop.set_data(None)
        self.tmp.cleanup()

    def test_saved_once_and_used_next_time(self):
        smart_crop.learn(self.pic, pygame.image.load(self.pic))
        fetched = os.path.join(self.data, "posters", "fetched", "abc", "ss.png")
        os.makedirs(os.path.dirname(fetched))
        pygame.image.save(pygame.Surface((20, 20)), fetched)
        smart_crop.learn(fetched, pygame.image.load(fetched))
        smart_crop.save()
        smart_crop._known.clear()
        smart_crop.set_data(self.data)                                # the next start
        self.assertIsNotNone(smart_crop.known(self.pic))              # used again: not looked at again
        self.assertIsNone(smart_crop.known(fetched))                  # a picture fetched and not kept: not written down
        os.remove(self.pic)
        smart_crop._known.clear()
        smart_crop.set_data(self.data)
        self.assertEqual(smart_crop._known, {})                       # a picture gone: dropped

    def test_found_by_an_older_finder_is_looked_at_again(self):
        smart_crop.learn(self.pic, pygame.image.load(self.pic))
        smart_crop.save()
        path = os.path.join(self.data, "posters", "fit.json")
        with open(path, encoding="utf-8") as f:
            kept = json.load(f)
        for v in kept.values():
            v.pop("v")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(kept, f)
        smart_crop._known.clear()
        smart_crop.set_data(self.data)
        self.assertIsNone(smart_crop.known(self.pic))

    def test_two_threads_saving_at_once_both_succeed(self):
        import threading
        smart_crop.learn(self.pic, pygame.image.load(self.pic))
        with self.assertNoLogs("cartshelf.smart_crop", level="WARNING"):
            for _ in range(20):
                smart_crop._dirty[0] = True
                ts = [threading.Thread(target=smart_crop.save) for _ in range(4)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
        self.assertTrue(os.path.isfile(os.path.join(self.data, "posters", "fit.json")))


if __name__ == "__main__":
    unittest.main()
