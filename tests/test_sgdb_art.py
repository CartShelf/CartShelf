"""SteamGridDB for the poster picker (2026-12-22): own key only, one game, a few pictures. A fake network; made-up names."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art_kinds, poster_pick, sgdb_art  # noqa: E402
from cartshelf.scraper import Accounts, ArtFetch  # noqa: E402

KEY = "not-a-real-key"


def png(n):
    import io
    import random
    rnd, s, out = random.Random(n), pygame.Surface((96, 144)), io.BytesIO()
    for i in range(144):                 # (12 x 12 patches: enough that no two of these look alike to looks.py)
        s.fill([rnd.choice((0, 255))] * 3, (i % 12 * 8, i // 12 * 12, 8, 12))
    pygame.image.save(s, out, "x.png")
    return out.getvalue()


def item(n, **more):
    return {"id": n, "score": n, "mime": "image/png", "url": f"https://cdn2.steamgriddb.com/{n}.png", **more}


class Net:
    def __init__(self, games=(), grids=(), heroes=(), status=200):
        self.answers = {"search/": list(games), "grids/": list(grids), "heroes/": list(heroes)}
        self.status, self.calls = status, []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        if not url.startswith(sgdb_art.API):
            return 200, png(int(url.rsplit("/", 1)[1].split(".")[0]))
        path = url[len(sgdb_art.API):]
        data = next(v for k, v in self.answers.items() if path.startswith(k))
        if "search/" not in path:
            want = re.search("dimensions=([^&]*)", path)[1].split(",")
            data = [p for p in data if p.get("dim", "600x900" if "grids/" in path else "1920x620") in want]
            page = int(re.search("&page=(\\d+)", path)[1])
            total, data = len(data), data[page * 50:page * 50 + 50]
            return self.status, json.dumps({"success": True, "page": page, "limit": 50, "total": total, "data": data}).encode()
        return self.status, json.dumps({"success": True, "data": data}).encode()


class Tests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name) / "fetched"
        self.was = sgdb_art.http_get, sgdb_art.time.sleep, sgdb_art.API_GAP, sgdb_art.IMAGE_GAP
        sgdb_art.API_GAP = sgdb_art.IMAGE_GAP = 0

    def tearDown(self):
        sgdb_art.http_get, _, sgdb_art.API_GAP, sgdb_art.IMAGE_GAP = self.was
        self.tmp.cleanup()

    def fetch(self, net, key=KEY):
        sgdb_art.http_get = net
        game = N(system=N(id="gba"), path=Path(self.tmp.name) / "Sky Quest (USA).gba", title="Sky Quest", key="gba:Sky Quest (USA).gba",
                 label=None, choices=())
        job = ArtFetch(game, art_kinds.FETCHED, self.dest, Accounts(sgdb_key=key), get=lambda url: (404, b""), more=True)
        job.run()
        return job

    def test_without_a_key_nothing_is_asked(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(5)])
        job = self.fetch(net, "")
        self.assertEqual((net.calls, job.found), ([], {}))
        self.assertIn("No pictures", job.message)

    def test_the_best_rated_few_of_exactly_that_game_labelled_fan_made(self):
        net = Net(games=[{"id": 7, "name": "Sky Quest 2"}, {"id": 1, "name": "SKY QUEST"}], grids=[item(n) for n in range(1, 30)],
                  heroes=[item(n) for n in range(40, 60)])
        found = self.fetch(net).found
        labels = [art_kinds.label(k) for k in sorted(found, key=art_kinds.order)]
        posters, backgrounds = (sgdb_art.KINDS[k][3] for k in ("sgdb-grid", "sgdb-hero"))
        self.assertEqual((labels[0], len(labels)), ("Fan-made poster", posters + backgrounds))
        self.assertEqual(labels[-1], f"Fan-made background {backgrounds}")
        pictures = [int(u.rsplit("/", 1)[1].split(".")[0]) for u, _ in net.calls if "cdn2" in u]
        self.assertEqual(pictures[:3], [29, 28, 27])
        self.assertFalse([u for u, _ in net.calls if "/game/7" in u])
        self.assertTrue(all(poster_pick.allowed(k) for k in found))

    def search(self, net, names=("Sky Quest",)):
        return sgdb_art.Search(sgdb_art.Client(KEY, get=net, sleep=lambda s: None), list(names))

    def test_every_picture_can_be_reached_once_best_first(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(n) for n in range(212, 0, -1)] + [item(n, dim="512x512") for n in range(300, 310)])
        search = self.search(net)
        first = list(search.batch())
        self.assertEqual([k for k, _d, _u in first].count("sgdb-square"), 8)
        self.assertEqual(search.count(("sgdb-grid",)), (12, 212))
        self.assertLess(len([u for u, _ in net.calls if "/api/" in u]), 6)       # (one page of each list: the rest isn't asked for yet)
        got = [u for k, _d, u in first if k == "sgdb-grid"]
        while not search.ended(("sgdb-grid",)):
            got += [u for _k, _d, u in search.batch(("sgdb-grid",))]
        self.assertEqual(got, [f"https://cdn2.steamgriddb.com/{n}.png" for n in range(212, 0, -1)])
        self.assertEqual(search.count(("sgdb-grid",)), (212, 212))
        self.assertFalse(search.ended())                                           # (two squares are left)
        self.assertEqual(list(search.batch(("sgdb-hero",))), [])

    def test_one_carts_first_batch_is_only_of_the_types_that_fit_it(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(n) for n in range(60)] + [item(n, dim="512x512") for n in range(100, 160)])
        got = list(self.search(net).batch(("sgdb-square",)))
        self.assertEqual([k for k, _d, _u in got], ["sgdb-square"] * sgdb_art.FIRST)
        self.assertFalse([u for u, _ in net.calls if "600x900" in u])

    def test_without_a_count_a_full_page_asks_for_the_next_and_the_same_page_again_ends_it(self):
        pages = []

        def get(url, headers):
            if "search/" in url:
                return 200, json.dumps({"data": [{"id": 1, "name": "Sky Quest"}]}).encode()
            if "/api/" not in url:
                return 200, png(1)
            pages.append(url)
            return 200, json.dumps({"data": [item(n) for n in range(50)]}).encode()
        search = self.search(get)
        list(search.batch())
        while not search.ended(("sgdb-grid",)):
            list(search.batch(("sgdb-grid",)))
        self.assertEqual(len([u for u in pages if "600x900" in u]), 2)

    def test_the_small_previews_are_fetched_and_the_full_address_kept(self):
        thumb = "https://cdn2.steamgriddb.com/77.jpg"
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(5, thumb=thumb), item(4, thumb="https://elsewhere.example/4.jpg")])
        job = self.fetch(net)
        self.assertEqual(sorted(job.full.values()), ["https://cdn2.steamgriddb.com/4.png", "https://cdn2.steamgriddb.com/5.png"])
        self.assertEqual([u for u, _ in net.calls if "/api/" not in u], [thumb, "https://cdn2.steamgriddb.com/4.png"])

    def test_the_next_batch_goes_on_from_the_first_and_a_refusal_ends_it(self):
        from cartshelf.scraper import MoreFanMade
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(n) for n in range(1, 61)])
        first = self.fetch(net)
        had = set(first.found)
        more = MoreFanMade(first, ("sgdb-grid",))
        more.run()
        self.assertEqual(len(set(more.found) - had), sgdb_art.MORE)
        self.assertTrue(more.finished)
        more.fan_made.client._get = lambda url, headers: (429, b"")
        last = MoreFanMade(more, ("sgdb-grid",))
        last.run()
        self.assertTrue(last.fan_made.ended())
        self.assertIn("too many requests", last.message)

    def test_never_adult_joke_flashing_animated_or_valve_branded(self):
        bad = [item(1, nsfw=True), item(2, humor=True), item(3, epilepsy=True), item(8, tags=["humor"]), item(4, mime="image/webp"), item(776125),
               item(6, url="https://elsewhere.example/6.png"), item(7, url="http://cdn2.steamgriddb.com/7.png")]
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=bad)
        self.assertEqual(self.fetch(net).found, {})
        asked = next(u for u, _ in net.calls if "/grids/" in u)
        for part in ("types=static", "nsfw=false", "humor=false", "epilepsy=false"):
            self.assertIn(part, asked)

    def test_posters_with_the_logo_come_first(self):
        grids = [item(9, style="no_logo"), item(2, style="alternate"), item(5, style="alternate"), item(7, style="no_logo")]
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=grids)
        list(self.search(net).batch())
        self.assertEqual([int(u.rsplit("/", 1)[1][0]) for u, _ in net.calls if "cdn2" in u], [5, 2, 9, 7])

    def test_other_answers_do_not_blame_the_key(self):
        for status, words in ((403, "answered 403"), (400, "answered 400"), (503, "answered 503")):
            self.assertIn(words, self.fetch(Net(status=status)).message)

    def test_a_key_no_header_can_hold_stays_out_of_the_words(self):
        for key in ("secret\nkey", "secret\u2019key"):
            with self.assertRaises(sgdb_art.Error) as got:
                self.was[0](sgdb_art.API, {"Authorization": "Bearer " + key})
            self.assertNotIn("secret", str(got.exception))

    def test_no_game_of_that_name_no_pictures(self):
        net = Net(games=[{"id": 7, "name": "Sky Quest Deluxe"}], grids=[item(5)])
        self.assertEqual(self.fetch(net).found, {})
        self.assertEqual(len(net.calls), 1)

    def test_the_key_goes_to_the_api_only_and_never_into_words(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(5)])
        self.fetch(net)
        for url, headers in net.calls:
            self.assertNotIn(KEY, url)
            self.assertEqual(KEY in str(headers), url.startswith(sgdb_art.API))
        with self.assertLogs("cartshelf", "INFO") as logs:
            job = self.fetch(Net(status=401))
        self.assertIn("refused the key", job.message)
        self.assertNotIn(KEY, " ".join(logs.output) + job.message)

    def test_closing_the_picker_stops_it(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(5), item(6)])
        search = self.search(net)
        search.client.stopped = lambda: any("cdn2" in u for u, _ in net.calls)
        self.assertEqual(len(list(search.batch())), 1)

    def test_too_many_requests_ends_it_at_once(self):
        net = Net(games=[{"id": 1, "name": "Sky Quest"}], grids=[item(5), item(6)], heroes=[item(7)])

        def busy(url, headers):
            status, data = net(url, headers)
            return (429, b"") if "cdn2" in url else (status, data)
        busy.calls = net.calls
        job = self.fetch(busy)
        self.assertEqual(len([u for u, _ in net.calls if "cdn2" in u]), 1)
        self.assertIn("too many requests", job.message)

    def test_says_who_asks_and_searches_a_few_names_at_most(self):
        net = Net()
        list(self.search(net, ["One", "Two", "Three", "Four", "Five"]).batch())
        self.assertEqual(len(net.calls), sgdb_art.NAMES)
        self.assertTrue(all(h["User-Agent"].startswith("CartShelf/") for _u, h in net.calls))

    def test_the_row_on_accounts_keeps_and_clears_the_key(self):
        from cartshelf import art_menus
        path = Path(self.tmp.name) / "accounts.json"
        path.write_text('{"ra_user": "someone"}', "utf-8")
        app = N(accounts=Accounts.load(path), cfg=N(roms_dir=str(Path(self.tmp.name) / "roms")))
        self.assertEqual([i.label for i in art_menus.account_rows(app)], ["ScreenScraper", "SteamGridDB key"])
        row = art_menus.account_rows(app)[1]
        row.load()
        self.assertEqual((row.shown(), row.secret), ("not set", True))
        row.change(f" {KEY} ")
        self.assertEqual((Accounts.load(path).sgdb_key, row.shown()), (KEY, "set"))
        row.change("")
        kept = json.loads(path.read_text("utf-8"))
        self.assertEqual((kept["sgdb_key"], kept["ra_user"]), ("", "someone"))

    HEX = "0123456789abcdef" * 2             # made up

    def key_app(self, raw=None, name="steamgriddb-key.txt", old=True):
        import os
        root = Path(self.tmp.name)
        drop = root / "Drop games here"
        drop.mkdir(exist_ok=True)
        app = N(cfg=N(roms_dir=str(root / "roms"), data_dir=str(root)), accounts=Accounts.load(root / "accounts.json"), notes=[])
        app.notify = lambda text, *a, **k: app.notes.append(text)
        if raw is not None:
            (drop / name).write_bytes(raw)
            if old:
                os.utime(drop / name, (1e9, 1e9))
        return app, drop / name

    def test_a_key_file_is_saved_then_deleted(self):
        h = self.HEX
        for name, raw in (("steamgriddb-key.txt", h.encode()), ("steamgriddb-key.txt.txt", b"\xef\xbb\xbf  " + h.encode() + b"\r\n\r\n"),
                          ("My_GRID_Key.TXT", h.encode("utf-16")), ("grid key.txt", b"key: " + h.encode())):
            app, f = self.key_app(raw, name)
            (Path(self.tmp.name) / "accounts.json").write_text('{"ra_user": "someone"}', "utf-8")
            with self.assertLogs("cartshelf", "INFO") as logs:
                sgdb_art.log.info("-")
                sgdb_art.take_key_file(app)
            kept = json.loads((Path(self.tmp.name) / "accounts.json").read_text("utf-8"))
            self.assertEqual((kept["sgdb_key"], kept["ra_user"], f.exists(), app.notes), (h, "someone", False, [sgdb_art.ADDED]), name)
            self.assertNotIn(h, " ".join(logs.output + app.notes))
            sgdb_art.take_key_file(app)
            self.assertEqual(len(app.notes), 1)

    def test_a_file_without_a_key_stays_and_is_told_once(self):
        for raw in (b"", b"not a key", b"x" * 9000, (self.HEX + " " + self.HEX[::-1]).encode(), b"\xff\xfe\x00"):
            app, f = self.key_app(raw)
            app.accounts.sgdb_key = KEY
            sgdb_art.take_key_file(app)
            sgdb_art.take_key_file(app)
            self.assertEqual((app.accounts.sgdb_key, f.exists(), app.notes), (KEY, True, [sgdb_art.NOT_A_KEY]))

    def test_other_files_and_ones_still_copied_are_left(self):
        from unittest import mock
        from cartshelf import drop_sort
        for name in ("notes.txt", "grid.txt", "key.txt", "grid-key.gba", "._grid-key.txt"):
            app, f = self.key_app(self.HEX.encode(), name)
            sgdb_art.take_key_file(app)
            self.assertEqual((app.accounts.sgdb_key, f.exists(), app.notes), ("", True, []))
            f.unlink()
        app, f = self.key_app(b"", old=False)                                # made, its words not written yet
        sgdb_art.take_key_file(app)
        app, f = self.key_app(self.HEX.encode())
        with mock.patch.object(drop_sort, "open_by_samba", return_value={str(f)}):
            sgdb_art.take_key_file(app)
        self.assertEqual((f.exists(), app.notes), (True, []))
        sgdb_art.take_key_file(app)
        self.assertEqual((f.exists(), app.notes), (False, [sgdb_art.ADDED]))

    def test_the_file_stays_when_the_key_cannot_be_saved(self):
        from unittest import mock
        app, f = self.key_app(self.HEX.encode())
        with mock.patch.object(Accounts, "save", return_value=False):
            sgdb_art.take_key_file(app)
        self.assertEqual((app.accounts.sgdb_key, f.exists(), app.notes), ("", True, [sgdb_art.NOT_SAVED]))

    def test_accounts_and_the_drop_folder_take_it(self):
        from cartshelf import art_menus, drop_sort
        app, f = self.key_app(self.HEX.encode())
        row = art_menus.account_rows(app)[1]
        self.assertEqual((row.get(), f.exists()), (self.HEX, False))
        app, f = self.key_app(self.HEX[::-1].encode())
        w = drop_sort.Watcher(f.parent, Path(self.tmp.name) / "roms", Path(self.tmp.name))
        w.tick(app, 100.0)
        w.thread.join()
        self.assertEqual((app.accounts.sgdb_key, f.exists(), app.notes), (self.HEX[::-1], False, [sgdb_art.ADDED]))
        self.assertNotIn(self.HEX[::-1], "".join(p.read_text("utf-8", "replace") for p in f.parent.iterdir()))

    def test_the_file_can_be_taken_out(self):
        import cartshelf
        from cartshelf import art_menus
        kept = cartshelf.__dict__.pop("sgdb_art", None)
        try:
            sys.modules["cartshelf.sgdb_art"] = None                       # as if deleted
            job = ArtFetch(N(system=N(id="gba"), path=Path("Sky Quest.gba"), title="Sky Quest", key="gba:x", label=None, choices=()),
                           art_kinds.FETCHED, self.dest, Accounts(sgdb_key=KEY), get=lambda url: (404, b""), more=True)
            job.run()
            self.assertIn("No pictures", job.message)
            self.assertEqual([i.label for i in art_menus.account_rows(N(accounts=Accounts()))], ["ScreenScraper"])
            from cartshelf import drop_sort
            drop_sort.take_key(N())
        finally:
            sys.modules["cartshelf.sgdb_art"] = sgdb_art
            cartshelf.sgdb_art = kept


if __name__ == "__main__":
    unittest.main()
