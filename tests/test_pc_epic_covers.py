"""pc.epic_covers: Epic's own covers for the Epic shelf (PC build, 2026-11-22). Fake network only: no test
talks to Epic."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from cartshelf.library import LinkGame
from cartshelf.pc import epic, epic_covers as ec

NS, ITEM = "3ade24028e9247039924d3877af0a2ea", "6c6780f976e64abb9a9a0855469cc4da"
JPEG = b"\xff\xd8\xff\xe0" + b"x" * 100
TALL = "https://cdn1.epicgames.com/item/ns/EGS_Tall_1200x1600-abc"


def answer(images):
    return json.dumps({"data": {"Catalog": {"catalogItem": {"title": "T", "keyImages": images}}}}).encode()


def game(app="Stork", ns=NS, item=ITEM):
    return LinkGame(epic.SYSTEM, Path("C:/Games/X"), "WHAT THE GOLF?", None, f"epic:{app}", "label", (),
                    uri=epic.launch_uri(app, ns, item))


class FakeNet:
    def __init__(self, images=None, image=JPEG, fail=False):
        self.images = [{"type": "DieselGameBox", "url": "https://cdn1.epicgames.com/wide"},
                       {"type": "DieselGameBoxTall", "url": TALL}] if images is None else images
        self.image, self.fail = image, fail
        self.posts, self.gets = [], []

    def post(self, url, body, timeout):
        self.posts.append((url, json.loads(body), timeout))
        if self.fail:
            raise OSError("offline")
        return answer(self.images)

    def get(self, url, timeout):
        self.gets.append(url)
        return self.image


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        ec.ENABLED[0] = True
        ec._JOB[0] = None
        ec.poll()
        self.addCleanup(ec.ENABLED.__setitem__, 0, True)


class LookupTests(Base):
    def test_sends_only_the_two_ids(self):
        net = FakeNet()
        self.assertEqual(ec.fetch(NS, ITEM, net.post, net.get), JPEG)
        url, body, timeout = net.posts[0]
        self.assertEqual(url, "https://store.epicgames.com/graphql")
        self.assertEqual(body["variables"], {"ns": NS, "id": ITEM})
        self.assertLessEqual(timeout, 30)

    def test_portrait_cover_wins_and_is_resized(self):
        net = FakeNet()
        ec.fetch(NS, ITEM, net.post, net.get)
        self.assertEqual(net.gets, [TALL + "?" + ec.RESIZE])

    def test_fallback_kinds_in_order(self):
        net = FakeNet([{"type": "Thumbnail", "url": "https://cdn2.epicgames.com/thumb"},
                       {"type": "OfferImageTall", "url": "https://cdn1.epicgames.com/tall?x=1"}])
        ec.fetch(NS, ITEM, net.post, net.get)
        self.assertEqual(net.gets, ["https://cdn1.epicgames.com/tall?x=1&" + ec.RESIZE])

    def test_no_portrait_is_none(self):
        net = FakeNet([{"type": "DieselGameBox", "url": "https://cdn1.epicgames.com/wide"}])
        self.assertIsNone(ec.fetch(NS, ITEM, net.post, net.get))
        self.assertEqual(net.gets, [])

    def test_other_hosts_and_plain_http_refused(self):
        for url in ("https://evil.example.com/x.jpg", "http://cdn1.epicgames.com/x.jpg"):
            net = FakeNet([{"type": "DieselGameBoxTall", "url": url}])
            self.assertIsNone(ec.fetch(NS, ITEM, net.post, net.get), url)
            self.assertEqual(net.gets, [], url)

    def test_odd_answers_are_none(self):
        for raw in (b'{"data": null}', b'{"data": {"Catalog": {"catalogItem": null}}}', b"{}"):
            self.assertIsNone(ec.image_url(NS, ITEM, lambda *a, raw=raw: raw), raw)

    def test_not_a_picture_or_too_big_is_none(self):
        self.assertIsNone(ec.fetch(NS, ITEM, FakeNet(image=b"<html>").post, FakeNet(image=b"<html>").get))
        big = FakeNet(image=b"\xff\xd8\xff" + b"x" * ec.MAX_BYTES)
        self.assertIsNone(ec.fetch(NS, ITEM, big.post, big.get))

    def test_network_trouble_raises(self):
        net = FakeNet(fail=True)
        with self.assertRaises(ec.CoverError):
            ec.fetch(NS, ITEM, net.post, net.get)

    def test_ids_from_the_launch_link(self):
        self.assertEqual(ec.ids_from_uri(epic.launch_uri("Stork", NS, ITEM)), (NS, ITEM))
        self.assertIsNone(ec.ids_from_uri(epic.launch_uri("Stork")))   # old manifest without ids


class FilesTests(Base):
    def put(self, rel, data=JPEG):
        p = self.data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_paths_match_the_scrape_helper(self):
        self.assertEqual(ec.cover_path(self.data, "epic:Fortnite:Release"),
                         self.data / "cache" / "epic_covers" / "Fortnite_Release.jpg")
        from cartshelf import pc
        g = game("Fortnite:Release")
        self.assertEqual(ec.ident(g.key), pc.video_path(self.data, g).stem)

    def test_order_own_then_epic_then_sgdb(self):
        key = "epic:Stork"
        self.assertIsNone(ec.pick(self.data, key))
        sgdb = self.put("covers/epic/Stork.png")
        self.assertEqual(ec.pick(self.data, key), sgdb)
        mine = self.put("cache/epic_covers/Stork.jpg")
        self.assertEqual(ec.pick(self.data, key), mine)
        own = self.put("labels/epic/Stork.jpg")
        self.assertEqual(ec.pick(self.data, key), own)

    def test_apply_uses_steams_kind(self):
        p = self.put("cache/epic_covers/Stork.jpg")
        g = game()
        ec.apply(self.data, [g])
        self.assertEqual((g.label, g.label_kind, g.choices), (p, "art", (("art", p),)))

    def test_wanted_skips_own_and_epic_but_not_sgdb(self):
        a, b, c, d = game("A"), game("B"), game("C"), game("D", ns="", item="")
        self.put("labels/epic/A.png")
        self.put("cache/epic_covers/B.jpg")
        self.put("covers/epic/C.jpg")               # SteamGridDB only: Epic's own still wanted
        self.assertEqual(ec.wanted(self.data, [a, b, c, d]), [("epic:C", NS, ITEM)])

    def test_recent_misses_wait(self):
        ec.folder(self.data).mkdir(parents=True)
        now = time.time()
        (ec.folder(self.data) / ec.MISSING).write_text(json.dumps({"Stork": now - 86400}))
        self.assertEqual(ec.wanted(self.data, [game()], now), [])
        self.assertEqual(len(ec.wanted(self.data, [game()], now + ec.MISS_DAYS * 86400)), 1)


class JobTests(Base):
    def run_job(self, games, net):
        job = ec.Job(self.data, ec.wanted(self.data, games), net.post, net.get, gap=0, sleep=lambda s: None)
        job.run()
        return job

    def test_saves_covers_and_tells_the_app_once(self):
        job = self.run_job([game("A"), game("B")], FakeNet())
        self.assertEqual(job.saved, 2)
        self.assertEqual(ec.cover_path(self.data, "epic:A").read_bytes(), JPEG)
        self.assertTrue(ec.poll())
        self.assertFalse(ec.poll())
        self.assertEqual(list(ec.folder(self.data).glob("*.part")), [])

    def test_a_miss_is_remembered(self):
        job = self.run_job([game()], FakeNet([]))
        self.assertEqual(job.saved, 0)
        self.assertFalse(ec.poll())
        self.assertIn("Stork", json.loads((ec.folder(self.data) / ec.MISSING).read_text()))
        self.assertEqual(ec.wanted(self.data, [game()]), [])

    def test_offline_stops_and_records_nothing(self):
        net = FakeNet(fail=True)
        job = self.run_job([game("A"), game("B")], net)
        self.assertEqual((job.saved, len(net.posts)), (0, 1))
        self.assertEqual(len(ec.wanted(self.data, [game("A"), game("B")])), 2)

    def test_switched_off_fetches_nothing(self):
        ec.ENABLED[0] = False
        self.assertIsNone(ec.start(self.data, [game()]))
        ec.configure(type("C", (), {"epic_covers": True})())
        self.assertTrue(ec.ENABLED[0])
        ec.configure(type("C", (), {"epic_covers": False})())
        self.assertFalse(ec.ENABLED[0])

    def test_only_the_real_app_goes_online(self):
        from unittest import mock
        net = FakeNet()
        with mock.patch.dict(os.environ, {ec.NET_ENV: ""}):
            self.assertIsNone(ec.start(self.data, [game()], post=net.post, get=net.get, gap=0))
        with mock.patch.dict(os.environ, {ec.NET_ENV: "1"}):
            job = ec.start(self.data, [game()], post=net.post, get=net.get, gap=0)
            job.join(5)
        self.assertEqual(job.saved, 1)
        self.assertEqual(len(net.posts), 1)
        pc_main = (Path(__file__).resolve().parent.parent / "tools" / "pc_main.py").read_text(encoding="utf-8")
        self.assertIn(f'os.environ.setdefault("{ec.NET_ENV}", "1")', pc_main)

    def test_with_covers_applies_and_starts(self):
        p = self.data / "cache" / "epic_covers"
        p.mkdir(parents=True)
        (p / "A.jpg").write_bytes(JPEG)
        started = []
        orig = ec.start
        ec.start = lambda data, games, **kw: started.append([g.key for g in games])
        self.addCleanup(setattr, ec, "start", orig)
        found = ec.with_covers(lambda: {"epic": [game("A"), game("B")]}, self.data)()
        self.assertEqual(found["epic"][0].label, p / "A.jpg")
        self.assertIsNone(found["epic"][1].label)
        self.assertEqual(started, [["epic:A", "epic:B"]])
        self.assertEqual(ec.with_covers(lambda: {}, self.data)(), {})


class SettingTests(unittest.TestCase):
    def test_off_by_default_and_saved(self):
        from cartshelf.config import Config, _JSON_KEYS
        from cartshelf.record import fields
        self.assertIs({f.name: f for f in fields(Config)}["epic_covers"].default, False)
        self.assertIn("epic_covers", _JSON_KEYS)


if __name__ == "__main__":
    unittest.main()
