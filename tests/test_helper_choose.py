"""Scrape Helper: choosing between covers, better matching, and Send to your phone (fake sources and folders only: no
request ever leaves the PC, no real name is sent anywhere)."""
import io
import json
import os
import socket
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CARTSHELF_NO_ESDE"] = "1"

import pygame  # noqa: E402

from cartshelf import scraper  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402
from scrapehelper import candidates, cards, choose, match, picks, sendart, sgdb  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.update_idletasks()
    _r.destroy()
    HAVE_TK = True
except Exception:
    HAVE_TK = False


def _surface(w, h, colour, alpha=None):
    surf = pygame.Surface((w, h), pygame.SRCALPHA if alpha is not None else 0, 32)
    surf.fill(colour + ((alpha,) if alpha is not None else ()))
    return surf


def _save(surf, name):
    buf = io.BytesIO()
    pygame.image.save(surf, buf, name)
    return buf.getvalue()


def png(w=40, h=30, colour=(200, 40, 40), mode="RGB"):
    return _save(_surface(w, h, colour, 128 if mode == "RGBA" else None), "x.png")


def jpg(w=40, h=30, colour=(40, 40, 200)):
    return _save(_surface(w, h, colour), "x.jpg")


def picture_size(data):
    return pygame.image.load(io.BytesIO(data)).get_size()


def box(kind, body=b""):
    return struct.pack(">I4s", 8 + len(body), kind) + body


def mp4(entry=b"avc1"):
    stsd = box(b"stsd", struct.pack(">II", 0, 1) + box(entry, bytes(78)))
    trak = box(b"trak", box(b"tkhd", bytes(84)) + box(b"mdia", box(b"hdlr", bytes(8) + b"vide" + bytes(12))
                                                    + box(b"minf", box(b"stbl", stsd))))
    return box(b"ftyp", b"isom0000isom") + box(b"moov", box(b"mvhd", bytes(100)) + trak) + box(b"mdat", b"x" * 300)


# a 2 x 2 lossless WebP (made once with Pillow's encoder; pygame reads WebP, it can't write it)
WEBP = bytes.fromhex("5249464620000000574542505650384c140000002f01400000075081540820000a9afec78888fe07")


class NoNetwork(unittest.TestCase):
    """Every test here: a real connection attempt fails the test."""

    def setUp(self):
        def refuse(*a, **k):
            raise AssertionError("a test tried the network")
        for p in (mock.patch.object(socket, "create_connection", refuse),
                  mock.patch.object(socket.socket, "connect", refuse)):
            p.start()
            self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"CARTSHELF_HELPER_HOME": str(self.root / "home")})
        env.start()
        self.addCleanup(env.stop)
        (self.root / "card" / "system").mkdir(parents=True)
        self.card = cards.Card(self.root / "card")

    def rom(self, sid, name, folder=None):
        p = self.root / "card" / "roms" / (folder or sid) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"rom " + name.encode())
        return p

    def game(self, sid, name):
        return next(g for g in scan_system(BY_ID[sid], self.card.roms, self.card.data / "labels") if g.path.name == name)


# -- matching ------------------------------------------------------------------------------------------------------------

class NoPillowTests(unittest.TestCase):
    def test_new_code_never_needs_pillow(self):
        """The built helper has pygame, no Pillow: these must work without it."""
        for name in ("candidates", "choose", "match", "picks", "sendart", "ui_extra", "pictures"):
            text = (ROOT / "scrapehelper" / f"{name}.py").read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?m)^\s*(from PIL|import PIL)", name)

    def test_pictures_read_shrink_and_write(self):
        from scrapehelper import pictures
        self.assertEqual(pictures.size(WEBP), (2, 2))
        self.assertEqual(pictures.size(b"not a picture"), ())
        surf = pictures.load(png(400, 100))
        self.assertEqual(pictures.fit(surf, 100, 100).get_size(), (100, 25))
        self.assertFalse(pictures.see_through(surf))
        self.assertTrue(pictures.see_through(pictures.load(png(4, 4, mode="RGBA"))))
        self.assertTrue(pictures.encode(surf, ".jpg").startswith(b"\xff\xd8"))
        self.assertTrue(pictures.encode(surf, ".png").startswith(b"\x89PNG"))


class WordsTests(unittest.TestCase):
    def test_a_hack_says_whose_covers_they_are(self):
        from scrapehelper import ui_extra
        self.assertIn("the original game, Tin Parade;", ui_extra.hack_note("Moss Keeper (Hack of Tin Parade)"))
        self.assertIn("the original game, Moss Keeper;", ui_extra.hack_note("Moss Keeper (Hard Mode v2)"))

    def test_the_window_shows_cartshelfs_version(self):
        import cartshelf
        import scrapehelper
        self.assertEqual(scrapehelper.VERSION, cartshelf.__version__)


class MatchTests(unittest.TestCase):
    NAMES = [
        # file stem, search name, sure, title on the shelf
        ("Tin Parade (Europe) (En,Fr)", "Tin Parade", True, "Tin Parade"),
        ("Legend of Moss, The - Dawn (USA)", "The Legend of Moss - Dawn", True, "The Legend of Moss - Dawn"),
        ("Moss Keeper (Hard Mode v2)", "Moss Keeper", False, "Moss Keeper (Hard Mode v2)"),
        ("Moss Keeper (USA) [h1]", "Moss Keeper", False, "Moss Keeper [h1]"),
        ("Moss Keeper (U) (patched)", "Moss Keeper", False, "Moss Keeper (patched)"),
        ("Moss Keeper (Tr)", "Moss Keeper", False, "Moss Keeper (Tr)"),
        ("Moss Keeper (T+Eng)", "Moss Keeper", False, "Moss Keeper (T+Eng)"),
        ("Moss Keeper Randomizer (v1.2)", "Moss Keeper Randomizer", False, "Moss Keeper Randomizer"),
        ("Tin Parade 2 (USA) (Rev 1)", "Tin Parade 2", True, "Tin Parade 2"),
        ("Tin Parade (Japan) (Beta) (2001-05-02)", "Tin Parade", True, "Tin Parade"),
        ("Tin Parade (USA) (SGB Enhanced) (GB Compatible)", "Tin Parade", True, "Tin Parade"),
        ("Tin Parade (U) [!]", "Tin Parade", True, "Tin Parade"),
        ("TinParadeDeluxe", "Tin Parade Deluxe", True, "Tin Parade Deluxe"),
        ("tin_parade_v1.5.0", "tin parade v1.5.0", True, "tin parade v1.5.0"),
        ("Tin.Parade.Deluxe", "Tin Parade Deluxe", True, "Tin Parade Deluxe"),
        ("Quiet Comet (USA)FPO", "Quiet Comet FPO", True, "Quiet Comet FPO"),
    ]

    def test_names(self):
        for stem, search, sure, title in self.NAMES:
            q = match.queries("gba", stem)[0]
            self.assertEqual((q.name, q.sure, match.shown_title(stem)), (search, sure, title), stem)

    def test_a_hack_is_never_sure_and_gets_no_other_regions(self):
        for stem, _, sure, _ in self.NAMES:
            if not sure:
                self.assertTrue(match.is_hack(stem), stem)
                self.assertFalse(any(q.sure for q in match.queries("gba", stem)), stem)
                self.assertEqual(match.region_names(stem), [], stem)

    def test_the_original_game_is_offered_but_never_sure(self):
        qs = match.queries("gba", "Moss Keeper (Hack of Tin Parade)")
        self.assertEqual([(q.name, q.why, q.sure) for q in qs],
                         [("Moss Keeper", "no hack tags", False), ("Tin Parade", "original", False)])

    def test_the_users_own_name_wins_new_key_then_the_old_ports_key(self):
        own = {"gba:Moss Keeper (USA)": "Moss Keeper Gold", "Tin": "Old Fix"}
        self.assertEqual(match.queries("gba", "Moss Keeper (USA)", user=own)[0], match.Query("Moss Keeper Gold", "own", True))
        self.assertEqual(match.queries("snes", "Moss Keeper (USA)", user=own)[0].name, "Moss Keeper")
        self.assertEqual(match.queries("gba", "Tin", user=own)[0].name, "Old Fix")

    def test_gamelist_title_and_arcade_codes(self):
        qs = match.queries("gba", "mk1", "Moss Keeper")
        self.assertEqual(qs[0].name, "Moss Keeper")
        qs = match.queries("mame", "mk2", arcade=lambda code: {"mk2": "Moss Keeper II"}.get(code, ""))
        self.assertEqual((qs[0].name, qs[0].why), ("Moss Keeper II", "arcade"))

    def test_other_regions_only_for_no_intro_names(self):
        self.assertEqual(match.region_names("Tin Parade (Europe) (En,Fr)")[:2], ["Tin Parade (USA)", "Tin Parade (World)"])
        self.assertNotIn("Tin Parade (Europe)", match.region_names("Tin Parade (Europe)"))
        for stem in ("tinparade", "Tin Parade (Hard Mode)", "Tin Parade (v1.0)"):
            self.assertEqual(match.region_names(stem), [], stem)


# -- the candidates ----------------------------------------------------------------------------------------------------

class FakeClient:
    def __init__(self, games=(), grids=None):
        self.games, self.grid_map, self.asked = list(games), grids or {}, []

    def search(self, q):
        self.asked.append(("search", q))
        return self.games

    def grids(self, gid, dims, limit=4):
        self.asked.append(("grids", gid, dims))
        return [g for g in self.grid_map.get(gid, []) if dims.split(",")[0] in g["dims"]][:limit]

    def image(self, grid):
        return png(grid["width"] // 10, grid["height"] // 10)

    def thumb(self, grid):
        return png(30, 45)


class FinderTests(NoNetwork):
    def net(self, have=(), tgdb=None, ss=None):
        """A fake network: libretro has the files in `have` ("Named_Boxarts/Tin Parade (USA)")."""
        self.urls = []

        def get(url):
            self.urls.append(url)
            for h in have:
                if url.endswith("/" + "/".join(scraper.urllib.parse.quote(x) for x in h.split("/")) + ".png"):
                    return 200, png(60, 40)
            if tgdb and ("thegamesdb" in url or url.startswith("https://cdn/")):
                return tgdb(url)
            if ss and ("screenscraper" in url or url.startswith("https://ss/")):
                return ss(url)
            return 404, b""
        return get

    def finder(self, get, client=None, acc=None):
        sleeps = []
        f = candidates.Finder(acc or scraper.Accounts(), client, get=get, sleep=sleeps.append, clock=lambda: 0.0)
        return f, sleeps

    def test_libretro_box_art_other_region_and_title_screen(self):
        self.rom("gba", "Tin Parade (Europe).gba")
        g = self.game("gba", "Tin Parade (Europe).gba")
        get = self.net(have=["Named_Boxarts/Tin Parade (USA)", "Named_Titles/Tin Parade (USA)"])
        f, sleeps = self.finder(get)
        found = f.find(g, match.queries("gba", "Tin Parade (Europe)"))
        self.assertEqual([(c.source, c.what, c.name, c.note) for c in found],
                         [("libretro", "box art", "Tin Parade (USA)", "Other region"),
                          ("libretro", "title screen", "Tin Parade (USA)", "Title screen")])
        self.assertEqual(found[0].size, (60, 40))
        self.assertTrue(all(u.startswith(scraper.LIBRETRO_GITHUB) for u in self.urls))
        self.assertTrue(sleeps and all(abs(s - candidates.GAP["libretro"]) < 1e-9 for s in sleeps))   # a gap each time
        self.assertLessEqual(len(self.urls), 12)

    def test_a_hack_skips_libretro_and_marks_every_cover(self):
        self.rom("gba", "Moss Keeper (Hack of Tin Parade).gba")
        g = self.game("gba", "Moss Keeper (Hack of Tin Parade).gba")
        client = FakeClient([{"id": 7, "name": "Tin Parade"}],
                            {7: [{"id": 70, "width": 920, "height": 430, "dims": "920x430", "url": "u", "mime": "image/png",
                                  "author": {"name": "Ola"}}]})
        f, _ = self.finder(self.net(have=["Named_Boxarts/Moss Keeper (Hack of Tin Parade)"]), client)
        found = f.find(g, match.queries("gba", "Moss Keeper (Hack of Tin Parade)"))
        self.assertFalse([c for c in found if c.source == "libretro"])
        self.assertTrue(found)
        self.assertTrue(all(c.note in ("Cover of the original game", "May be the original game's cover") for c in found))
        self.assertIn(("search", "Tin Parade"), client.asked)

    def test_steamgriddb_wide_first_for_a_wide_label_with_author_and_fit(self):
        self.rom("gba", "Tin Parade.gba")
        g = self.game("gba", "Tin Parade.gba")
        grids = {1: [{"id": 11, "width": 920, "height": 430, "dims": "920x430", "author": {"name": "Ola"}},
                     {"id": 12, "width": 600, "height": 900, "dims": "600x900"}]}
        client = FakeClient([{"id": 1, "name": "Tin Parade"}, {"id": 2, "name": "Brass Band"}], grids)
        f, _ = self.finder(self.net(), client)
        found = [c for c in f.find(g, match.queries("gba", "Tin Parade")) if c.source == "steamgriddb"]
        self.assertEqual([c.ident for c in found], ["sgdb-11", "sgdb-12"])
        self.assertEqual((found[0].author, found[0].link), ("Ola", "https://www.steamgriddb.com/grid/11"))
        aspect = candidates.label_aspect(g)
        self.assertEqual(candidates.fit(found[0].size, aspect), "Fits")
        self.assertEqual(candidates.fit(found[1].size, aspect), "Blurred sides")
        self.assertEqual(candidates.fit((160, 100), aspect), "Trimmed a little")
        self.assertEqual(candidates.fit((150, 100), aspect), "Blurred sides")
        self.assertNotIn(("grids", 2, candidates.WIDE), client.asked)        # "Brass Band" isn't a match

    def test_thegamesdb_gives_every_hit_not_only_the_first(self):
        self.rom("snes", "Tin Parade.sfc")
        g = self.game("snes", "Tin Parade.sfc")

        def tgdb(url):
            if "ByGameName" in url:
                return 200, json.dumps({"data": {"games": [{"id": 1, "game_title": "Tin Parade"},
                                                           {"id": 2, "game_title": "Tin Parade 2"}]}}).encode()
            if "Images" in url:
                self.assertIn("games_id=1%2C2", url)
                return 200, json.dumps({"data": {"base_url": {"original": "https://cdn/o/", "thumb": "https://cdn/t/"},
                                                 "images": {"1": [{"id": 5, "side": "front", "filename": "a.jpg",
                                                                   "resolution": "600x900"}],
                                                            "2": [{"id": 6, "side": "front", "filename": "b.jpg"}]}}}).encode()
            return 200, jpg()
        f, _ = self.finder(self.net(tgdb=tgdb), acc=scraper.Accounts(tgdb_key="k"))
        found = [c for c in f.find(g, match.queries("snes", "Tin Parade")) if c.source == "thegamesdb"]
        self.assertEqual([(c.name, c.size) for c in found], [("Tin Parade", (600, 900)), ("Tin Parade 2", ())])
        self.assertTrue(found[0].preview().startswith(b"\xff\xd8"))
        self.assertTrue(any(u.startswith("https://cdn/t/") for u in self.urls))

    def test_screenscraper_addresses_with_the_log_in_never_leave_memory(self):
        self.rom("gba", "Tin Parade.gba")
        g = self.game("gba", "Tin Parade.gba")
        address = "https://ss/mediaJeu.php?devid=DEV&devpassword=SECRETPW&ssid=me&sspassword=MYPW&media=box"

        def ss(url):
            if "jeuInfos" in url:
                return 200, json.dumps({"response": {"jeu": {"medias": [
                    {"type": "box-2D", "region": "eu", "url": address}, {"type": "support-2D", "region": "us", "url": address}]}}}).encode()
            return 503, b""
        acc = scraper.Accounts(ss_devid="DEV", ss_devpassword="SECRETPW", ss_user="me", ss_password="MYPW")
        f, _ = self.finder(self.net(ss=ss), acc=acc)
        found = [c for c in f.find(g, match.queries("gba", "Tin Parade")) if c.source == "screenscraper"]
        self.assertEqual([(c.what, c.kind) for c in found], [("box (EU)", "art"), ("cart photo (US)", "cart")])
        with self.assertRaises(scraper.ScrapeError) as e:
            found[0].full()
        text = repr([vars(c) for c in found]) .replace(repr(found[0]._full), "")
        self.assertNotIn("SECRETPW", str(e.exception) + text.split("_full")[0])
        self.assertNotIn("SECRETPW", candidates._words(Exception(address)))
        f2 = candidates.Finder(acc, None, get=lambda url: (200, png()) if "mediaJeu" in url else ss(url),
                               sleep=lambda s: None, clock=lambda: 0.0)
        c = next(c for c in f2.find(g, match.queries("gba", "Tin Parade")) if c.source == "screenscraper")
        self.assertTrue(c.full().startswith(b"\x89PNG"))
        import hashlib
        names = [p.name for p in (self.root / "home" / "cache" / "choose").iterdir()]
        self.assertEqual(names, [c.ident])                   # named by game + kind, not by the address
        self.assertNotIn(hashlib.sha256(address.encode()).hexdigest()[:32], names)

    def test_one_source_failing_leaves_the_others(self):
        self.rom("gba", "Tin Parade (USA).gba")
        g = self.game("gba", "Tin Parade (USA).gba")

        class Broken(FakeClient):
            def search(self, q):
                raise sgdb.SGDBError("network error: timed out")
        f, _ = self.finder(self.net(have=["Named_Boxarts/Tin Parade (USA)"]), Broken())
        errors = []
        found = f.find(g, match.queries("gba", "Tin Parade (USA)"), errors)
        self.assertEqual([c.source for c in found], ["libretro"])
        self.assertEqual(errors, ["SteamGridDB: network error: timed out"])


# -- picks ----------------------------------------------------------------------------------------------------------

def cand(source="libretro", ident="libretro-aa", data=None, kind="art"):
    data = data or png(60, 40)
    return candidates.Candidate(source, "box art", "Tin Parade", ident, (60, 40), kind=kind, data=data, _full=lambda: data)


class PickTests(NoNetwork):
    def setUp(self):
        super().setUp()
        self.rom("gba", "Tin Parade.gba")
        self.theme = self.card.data / "theme.json"

    def theme_json(self):
        return json.loads(self.theme.read_text(encoding="utf-8"))

    def test_a_game_with_no_art_gets_it_as_its_box_art(self):
        p = picks.Picks(self.card, running=lambda: False)
        said = p.pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=False)
        self.assertIn("Rescan", said)
        g = self.game("gba", "Tin Parade.gba")
        self.assertEqual((g.label_kind, g.label), ("art", self.card.data / "boxart" / "gba" / "Tin Parade.png"))
        self.assertFalse(self.theme.exists())
        self.assertEqual(p.get(g.key)["source"], "libretro")
        self.assertIn("boxart/gba/Tin Parade.png", json.loads((self.card.data / "scrapehelper_files.json").read_text()))

    def test_a_label_scan_or_cart_photo_keeps_its_kind(self):
        p = picks.Picks(self.card, running=lambda: False)
        p.pick(self.game("gba", "Tin Parade.gba"), cand("screenscraper", "ss-1", kind="cart"), has_art=False)
        self.assertEqual(self.game("gba", "Tin Parade.gba").label_kind, "cart")

    def give_art(self):
        f = self.card.data / "boxart" / "gba" / "Tin Parade.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(jpg())
        self.theme.write_text(json.dumps({"preset": "desk", "cart_games": {"gba:Other.gba": {"colour": "#123456"},
                                                                           "gba:Tin Parade.gba": {"colour": "#ff0000"}}},
                                         indent=1), encoding="utf-8")

    def test_a_game_with_art_gets_alt_art_and_its_label_in_theme_json(self):
        self.give_art()
        before = self.theme_json()
        p = picks.Picks(self.card, running=lambda: False)
        p.pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        g = self.game("gba", "Tin Parade.gba")
        alt = self.card.data / "altart" / "gba" / "Tin Parade" / "helper-libretro-aa.png"
        self.assertIn(("alt", alt), g.choices)
        own = self.theme_json()["cart_games"]["gba:Tin Parade.gba"]
        self.assertEqual(own, {"colour": "#ff0000", "label": "/userdata/system/retroshelf/altart/gba/Tin Parade/helper-libretro-aa.png",  # RENAME-STEP2
                               "label_shape": "gba"})
        after = self.theme_json()
        after["cart_games"]["gba:Tin Parade.gba"] = before["cart_games"]["gba:Tin Parade.gba"]
        self.assertEqual(after, before)                              # nothing else changed
        self.assertTrue((self.card.data / "theme.json.before-helper-picks").is_file())

    def test_cartshelf_draws_the_pick_and_the_cart_editor_lists_it(self):
        from cartshelf import art, studio
        from cartshelf.theme import Theme
        self.give_art()
        pc = cards.Card(self.card.root, kind="pc", data_dir=self.card.data, roms_dir=self.card.roms)
        picks.Picks(pc, running=lambda: False).pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        g = self.game("gba", "Tin Parade.gba")
        theme = Theme.load(self.theme)
        alt = self.card.data / "altart" / "gba" / "Tin Parade" / "helper-libretro-aa.png"
        self.assertEqual(theme.cart_games[g.key]["label"], str(alt))                 # the PC place: this PC's own path
        self.assertEqual(art.label_choice(theme, g), ("alt", alt))
        self.assertIn(("alt", alt), studio.label_choices(g))

    def test_while_cartshelf_runs_the_pick_waits(self):
        self.give_art()
        before = self.theme.read_bytes()
        running = [True]
        p = picks.Picks(self.card, running=lambda: running[0])
        said = p.pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        self.assertIn("close it", said)
        self.assertEqual(self.theme.read_bytes(), before)
        self.assertEqual(p.pending(), ["gba:Tin Parade.gba"])
        self.assertEqual(p.apply_pending(), 0)
        running[0] = False
        self.assertEqual(p.apply_pending(), 1)
        self.assertIn("label", self.theme_json()["cart_games"]["gba:Tin Parade.gba"])
        self.assertEqual(picks.Picks(self.card).pending(), [])

    def test_undo_puts_the_earlier_label_back_or_leaves_the_users(self):
        self.give_art()
        g = self.game("gba", "Tin Parade.gba")
        p = picks.Picks(self.card, running=lambda: False)
        p.pick(g, cand(), has_art=True)
        p.undo(g)
        self.assertEqual(self.theme_json()["cart_games"]["gba:Tin Parade.gba"], {"colour": "#ff0000"})
        self.assertFalse((self.card.data / "altart" / "gba" / "Tin Parade" / "helper-libretro-aa.png").exists())
        p.pick(g, cand(), has_art=True)
        t = self.theme_json()
        t["cart_games"]["gba:Tin Parade.gba"]["label"] = "text"       # the user's own choice in the Cart Editor
        self.theme.write_text(json.dumps(t), encoding="utf-8")
        p.undo(g)
        self.assertEqual(self.theme_json()["cart_games"]["gba:Tin Parade.gba"]["label"], "text")

    def test_undo_of_a_main_pick_keeps_a_changed_file(self):
        g = self.game("gba", "Tin Parade.gba")
        p = picks.Picks(self.card, running=lambda: False)
        p.pick(g, cand(), has_art=False)
        f = self.card.data / "boxart" / "gba" / "Tin Parade.png"
        f.write_bytes(png(99, 99))                                     # the user put their own picture over it
        p.undo(g)
        self.assertTrue(f.is_file())

    def test_a_rerun_with_replace_keeps_the_pick(self):
        from scrapehelper import jobs
        g = self.game("gba", "Tin Parade.gba")
        picks.Picks(self.card, running=lambda: False).pick(g, cand(), has_art=False)
        f = self.card.data / "boxart" / "gba" / "Tin Parade.png"
        mine = f.read_bytes()
        asked = []
        job = jobs.RetroJob(self.card, scraper.Accounts(), systems=["gba"], replace=True, pause=0, ffmpeg="",
                            get=lambda url: (asked.append(url), (200, png(10, 10, (0, 255, 0))))[1])
        job.run()
        self.assertEqual(f.read_bytes(), mine)
        self.assertEqual(asked, [])

    def test_nothing_for_this_one_is_not_listed_again(self):
        self.rom("gba", "Quiet Comet.gba")
        self.assertEqual([r.game.path.name for r in choose.rows(self.card)], ["Quiet Comet.gba", "Tin Parade.gba"])
        picks.Picks(self.card).nothing(self.game("gba", "Quiet Comet.gba"))
        self.assertEqual([r.game.path.name for r in choose.rows(self.card)], ["Tin Parade.gba"])
        every = {r.game.path.name: r.status for r in choose.rows(self.card, every=True)}
        self.assertEqual(every, {"Quiet Comet.gba": "Nothing", "Tin Parade.gba": "No art"})

    def test_the_list_lists_hacks_and_extra_folders_by_cartshelfs_key(self):
        self.rom("megadrive", "Moss Keeper (Hard Mode v2).md", folder="genesis")
        f = self.card.data / "boxart" / "megadrive" / "Moss Keeper (Hard Mode v2).png"
        f.parent.mkdir(parents=True)
        f.write_bytes(png())
        rows = {r.key: (r.status, r.title) for r in choose.rows(self.card)}
        self.assertEqual(rows["megadrive:genesis/Moss Keeper (Hard Mode v2).md"], ("ROM hack", "Moss Keeper (Hard Mode v2)"))

    def test_a_card_that_cant_take_the_picture_changes_nothing(self):
        self.give_art()
        before = self.theme.read_bytes()
        p = picks.Picks(self.card, running=lambda: False)
        with mock.patch.object(Path, "write_bytes", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                p.pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        self.assertEqual(self.theme.read_bytes(), before)
        self.assertEqual(picks.Picks(self.card).entries, {})

    def test_a_theme_with_a_mark_before_the_text_keeps_everything_else(self):
        self.give_art()
        raw = self.theme.read_bytes()
        self.theme.write_bytes(b"\xef\xbb\xbf" + raw)                  # saved by Notepad
        picks.Picks(self.card, running=lambda: False).pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        t = self.theme_json()
        self.assertEqual(t["preset"], "desk")
        self.assertEqual(t["cart_games"]["gba:Other.gba"], {"colour": "#123456"})
        self.assertIn("label", t["cart_games"]["gba:Tin Parade.gba"])

    def test_a_theme_that_cant_be_read_is_never_written_over(self):
        self.give_art()
        self.theme.write_bytes(b'{"preset": "desk", "cart_games": {')      # damaged
        before = self.theme.read_bytes()
        p = picks.Picks(self.card, running=lambda: False)
        said = p.pick(self.game("gba", "Tin Parade.gba"), cand(), has_art=True)
        self.assertIn("can't be read", said)
        self.assertEqual(self.theme.read_bytes(), before)
        self.assertEqual(p.pending(), ["gba:Tin Parade.gba"])
        self.assertEqual(p.apply_pending(), 0)                          # still damaged: still waits
        self.assertEqual(self.theme.read_bytes(), before)
        self.assertEqual(p.undo(self.game("gba", "Tin Parade.gba")), "Undone.")   # it never reached theme.json
        self.assertEqual(self.theme.read_bytes(), before)

    def test_when_windows_cant_say_cartshelf_counts_as_running(self):
        pc = cards.Card(self.card.root, kind="pc", data_dir=self.card.data, roms_dir=self.card.roms)
        self.assertTrue(picks.cartshelf_running(pc, lambda: None))
        self.assertTrue(picks.cartshelf_running(pc, lambda: True))
        self.assertFalse(picks.cartshelf_running(pc, lambda: False))
        self.assertFalse(picks.cartshelf_running(self.card, lambda: True))           # a card: never

    def test_a_damaged_ledger_is_just_empty(self):
        self.card.data.mkdir(parents=True, exist_ok=True)
        for bad in ("{", "[1]", '{"gba:x": 5}'):
            (self.card.data / picks.LEDGER).write_text(bad, encoding="utf-8")
            p = picks.Picks(self.card)
            self.assertEqual((p.picked_keys(), p.pending(), p.get("gba:x")), (set(), [], {}))


# -- Send to your phone --------------------------------------------------------------------------------------------

class SendTests(NoNetwork):
    def setUp(self):
        super().setUp()
        self.d = self.card.data
        self.rom("gba", "Tin Parade.gba")
        self.rom("gba", "Moss.gba")

    def put(self, rel, data):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def rels(self, plan):
        return sorted(i.rel for i in plan.items)

    def test_the_layout_and_what_never_goes(self):
        self.put("labels/gba/Tin Parade.png", png())
        self.put("labels/gba/Tin Parade.jpg", jpg())                    # CartShelf picks the .png: so do we
        self.put("boxart/gba/Moss.jpeg", jpg())
        self.put("cartphotos/gba/Tin Parade/01.png", png())
        self.put("altart/gba/Tin Parade/helper-libretro-1.png", png())
        self.put("altart/gba/Tin Parade/x.part.png", png())
        self.put("shapes/gba/Tin Parade/wide.jpg", jpg(80, 30))
        self.put("shapes/gba/Tin Parade/logo.png", png(20, 10, mode="RGBA"))
        self.put("videos/gba/Tin Parade.mp4", mp4())
        for never in ("theme.json", "config.json", "state.json", "desk.json", "accounts.json", "folders.json",
                      "emulators.json", "scrapehelper_picks.json", "boxart/_sgdb_credits.json", "videos/_helper.json",
                      "consoles/gba.png", "covers/epic/x.png", "labels/gba/Unknown Game.png", "labels/snes/Tin Parade.png"):
            self.put(never, png() if never.endswith(".png") else b"{}")
        p = sendart.plan(self.card)
        self.assertEqual(self.rels(p), ["altart/gba/Tin Parade/helper-libretro-1.png", "boxart/gba/Moss.jpg",
                                        "cartphotos/gba/Tin Parade/01.png", "labels/gba/Tin Parade.png",
                                        "shapes/gba/Tin Parade/logo.png", "shapes/gba/Tin Parade/wide.jpg"])
        self.assertEqual(p.games, 2)
        with_clips = sendart.plan(self.card, clips=True)
        self.assertIn("videos/gba/Tin Parade.mp4", self.rels(with_clips))

    def test_clips_only_h264_and_not_too_big(self):
        self.put("videos/gba/Tin Parade.mp4", mp4(b"hvc1"))
        p = sendart.plan(self.card, clips=True)
        self.assertEqual((self.rels(p), p.left_out), ([], {"a clip the phone can't show (not H.264)": 1}))
        with mock.patch.object(sendart, "MAX_CLIP", 10):
            self.put("videos/gba/Tin Parade.mp4", mp4())
            self.assertEqual(sendart.plan(self.card, clips=True).left_out, {"a clip over 150 MB": 1})

    def test_big_odd_and_broken_pictures(self):
        big = png(5000, 1000, (10, 120, 30))
        self.put("boxart/gba/Tin Parade.png", big)
        self.put("labels/gba/Moss.webp", WEBP)                       # a WebP, as some sites send
        self.put("cartphotos/gba/Moss.png", b"not a picture")
        p = sendart.plan(self.card)
        items = {i.rel: i for i in p.items}
        self.assertEqual(sorted(items), ["boxart/gba/Tin Parade.jpg", "labels/gba/Moss.jpg"])
        self.assertEqual(picture_size(items["boxart/gba/Tin Parade.jpg"].body()), (4096, 819))
        self.assertTrue(items["boxart/gba/Tin Parade.jpg"].body().startswith(b"\xff\xd8"))
        self.assertTrue(self.d.joinpath("boxart/gba/Tin Parade.png").read_bytes() == big)   # the original stays
        self.assertEqual(p.left_out, {"a picture that is not a picture": 1})

    def test_logo_json_follows_its_picture(self):
        self.put("boxart/gba/Tin Parade.png", png(8000 // 2, 2000, (5, 5, 5)))
        self.put("shapes/gba/Tin Parade/logo.json", json.dumps({"src": "Tin Parade.png", "size": [4000, 2000],
                                                                "box": [100, 200, 1000, 600], "conf": 0.9}).encode())
        with mock.patch.object(sendart, "MAX_SIDE", 2000):
            p = sendart.plan(self.card)
        logo = json.loads(next(i for i in p.items if i.rel.endswith("logo.json")).body())
        self.assertEqual(logo, {"src": "Tin Parade.jpg", "size": [2000, 1000], "box": [50, 100, 500, 300]})
        self.put("shapes/gba/Moss/logo.json", json.dumps({"src": "gone.png", "size": [1, 1], "box": [0, 0, 1, 1]}).encode())
        self.assertEqual(sendart.plan(self.card).left_out.get("a logo note whose picture isn't going"), 1)

    def test_long_free_names_are_left_out_long_game_names_are_kept(self):
        long_game = "\u30e2" * 80                                      # 240 bytes: a game name has no limit
        self.rom("gba", long_game + ".gba")
        self.put(f"labels/gba/{long_game}.png", png())
        self.put("altart/gba/Moss/" + "\u30ac" * 70 + ".png", png())     # 210 bytes: a free name does
        p = sendart.plan(self.card)
        self.assertIn(f"labels/gba/{long_game}.png", self.rels(p))
        self.assertEqual(p.left_out, {"a picture name too long for the phone": 1})

    def test_copy_checks_keeps_carries_on_and_never_deletes(self):
        self.put("labels/gba/Tin Parade.png", png())
        self.put("boxart/gba/Moss.jpg", jpg())
        drive = self.root / "drive"
        drive.mkdir()
        (drive / "RetroShelf" / "labels").mkdir(parents=True)  # RENAME-STEP2
        (drive / "RetroShelf" / "mine.txt").write_text("the user's", encoding="utf-8")  # RENAME-STEP2
        p = sendart.plan(self.card)
        r = sendart.copy(p, drive)
        self.assertEqual((r.ok, r.written, r.same, r.message), (True, 2, 0, "Checked: 2 files, all the same."))
        self.assertTrue((drive / "RetroShelf-files.txt").is_file())  # RENAME-STEP2
        self.assertFalse((drive / "RetroShelf" / "RetroShelf-files.txt").exists())  # RENAME-STEP2
        self.assertEqual((drive / "RetroShelf" / "mine.txt").read_text(encoding="utf-8"), "the user's")  # RENAME-STEP2
        self.assertEqual(sendart.copy(p, drive).same, 2)
        (drive / "RetroShelf" / "boxart" / "gba" / "Moss.jpg").write_bytes(b"different")  # RENAME-STEP2
        r = sendart.copy(p, drive)
        self.assertEqual((r.kept, r.ok), (["boxart/gba/Moss.jpg"], True))
        self.assertEqual((drive / "RetroShelf" / "boxart" / "gba" / "Moss.jpg").read_bytes(), b"different")  # RENAME-STEP2
        self.assertEqual(sendart.copy(p, drive, replace=True).written, 1)
        self.assertFalse(list(drive.rglob("*.rs-part")))

    def test_a_bad_read_back_full_drive_and_stop(self):
        self.put("labels/gba/Tin Parade.png", png())
        drive = self.root / "drive"
        drive.mkdir()
        p = sendart.plan(self.card)
        with mock.patch.object(sendart, "_same", return_value=False):
            r = sendart.copy(p, drive)
        self.assertEqual((r.ok, r.bad), (False, ["labels/gba/Tin Parade.png"]))
        with mock.patch.object(sendart.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            r = sendart.copy(p, drive)
        self.assertTrue(r.message.startswith("Not enough space"))
        (self.root / "drive2").mkdir()
        r = sendart.copy(p, self.root / "drive2", cancelled=lambda: True)
        self.assertTrue(r.stopped)

    def test_each_folder_is_listed_once(self):
        for i in range(30):
            self.rom("gba", f"Game {i}.gba")
        self.put("labels/gba/Game 3.png", png())
        calls = []
        real = Path.iterdir

        def counting(self):
            calls.append(str(self))
            return real(self)
        with mock.patch.object(Path, "iterdir", counting):
            sendart.plan(self.card)
        labels = [c for c in calls if c.replace("\\", "/").endswith("labels/gba")]
        self.assertEqual(len(labels), 1)

    def test_a_picture_too_big_to_open_is_left_out_unopened(self):
        from scrapehelper import pictures
        huge = png(20, 20)
        huge = huge[:16] + (30000).to_bytes(4, "big") + (30000).to_bytes(4, "big") + huge[24:]   # 900 M pixels, says the header
        self.put("labels/gba/Moss.png", huge)
        with mock.patch.object(pictures.pygame.image, "load", side_effect=AssertionError("opened")):
            p = sendart.plan(self.card)
        self.assertEqual(p.left_out, {"a picture that is too big to open": 1})

    def test_at_most_40_extra_pictures_a_game(self):
        for i in range(30):
            self.put(f"altart/gba/Moss/{i:02}.png", png(10 + i, 10))
            self.put(f"cartphotos/gba/Moss/{i:02}.png", png(10 + i, 12))
        p = sendart.plan(self.card)
        extra = [i for i in p.items if i.rel.startswith(("altart/gba/Moss/", "cartphotos/gba/Moss/"))]
        self.assertEqual(len(extra), sendart.PER_GAME)
        self.assertEqual(p.left_out, {f"a picture over {sendart.PER_GAME} for one game": 20})

    def test_the_wifi_step_follows_the_switch(self):
        from scrapehelper import ui_extra
        self.assertTrue(sendart.WIFI_ART)                      # on since the owner's phone check (2026-11-28)
        with mock.patch.object(sendart, "WIFI_ART", False):
            self.assertIn("not pictures yet", ui_extra.wifi_steps()[0][1][0])
        words = ui_extra.wifi_steps()[0][1][0]
        self.assertIn("ROM folder > Add games and art over Wi-Fi", words)
        self.assertIn("drop the RetroShelf folder", words)  # RENAME-STEP2

    def test_a_copy_that_cant_start_is_never_ok(self):
        self.put("labels/gba/Tin Parade.png", png())
        p = sendart.plan(self.card)
        r = sendart.copy(p, self.root / "no such folder")
        self.assertEqual((r.ok, r.written, r.message.startswith("Can't write there")), (False, 0, True))
        (self.root / "small").mkdir()
        with mock.patch.object(sendart.shutil, "disk_usage", return_value=mock.Mock(free=10)):
            r = sendart.copy(p, self.root / "small")
        self.assertEqual((r.ok, r.written), (False, 0))
        self.assertFalse((self.root / "small" / "RetroShelf").exists())  # RENAME-STEP2

    def test_nothing_outside_the_folder(self):
        for bad in ("../x.png", "/x.png", "a/../../x.png", "C:/x.png"):
            with self.assertRaises(ValueError):
                sendart._inside(self.root / "RetroShelf", bad)  # RENAME-STEP2

    def test_only_the_phones_shelves(self):
        self.rom("switch", "Tin.nsp")
        self.put("boxart/switch/Tin.png", png())
        self.put("labels/gba/Moss.png", png())
        pc = cards.Card(self.card.root, kind="pc", data_dir=self.d, roms_dir=self.card.roms)
        ids = {s.id for s in sendart.phone_systems()}
        p = sendart.plan(pc)
        self.assertTrue(all(i.rel.split("/")[1] in ids for i in p.items))
        self.assertNotIn("ports", ids)


# -- the window ----------------------------------------------------------------------------------------------------

@unittest.skipUnless(HAVE_TK, "no display")
class PageTests(NoNetwork):
    def window(self):
        from scrapehelper import store, ui
        for p in (mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[]),
                  mock.patch.object(picks, "cartshelf_running", return_value=False),
                  mock.patch.object(ui_plan_gate(), "_running", staticmethod(lambda: False))):
            p.start()
            self.addCleanup(p.stop)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(lambda: (root.update(), root.destroy()))      # (pending theme events first: no Tcl noise)
        w = ui.Window(root, store.Settings())
        w.set_cards([self.card], str(self.card.root))
        root.update()
        return root, w

    def pump(self, root, w, until, n=200):
        import time
        for _ in range(n):
            root.update()
            w.poll()
            if until():
                return True
            time.sleep(0.01)
        return False

    def test_choose_lists_shows_covers_and_saves_a_pick(self):
        self.rom("gba", "Tin Parade.gba")
        root, w = self.window()
        found = [cand(), cand("steamgriddb", "sgdb-5", png(92, 43))]
        with mock.patch.object(candidates.Finder, "find", lambda self, g, q, errors=None: list(found)):
            w.show_choose()
            self.assertEqual((w.extra, w.next.cget("text"), w.page_title.cget("text")), ("choose", "Close", "Choose covers"))
            page = w.choose_page
            self.assertEqual([page.list.item(i)["values"][0] for i in page.list.get_children()], ["Tin Parade"])
            self.assertTrue(self.pump(root, w, lambda: len(page.tiles.winfo_children()) == 2 and len(page.tile_w) == 2))
            page.select(1)
            page.use()
            self.assertTrue(self.pump(root, w, lambda: "Saved" in page.said_l.cget("text")))
        self.assertTrue((self.card.data / "boxart" / "gba" / "Tin Parade.png").is_file())
        self.assertEqual(picks.Picks(self.card).get("gba:Tin Parade.gba")["source"], "steamgriddb")
        page.undo()
        self.assertFalse((self.card.data / "boxart" / "gba" / "Tin Parade.png").exists())
        w.forward()
        self.assertEqual((w.extra, w.step, w.choose_page.page.winfo_manager()), (None, 0, ""))

    def test_send_keeps_the_shelves_left_out_last_time_out(self):
        self.rom("gba", "Tin Parade.gba")
        self.rom("snes", "Quiet Comet.sfc")
        for rel in ("labels/gba/Tin Parade.png", "labels/snes/Quiet Comet.png"):
            f = self.card.data / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(png())
        root, w = self.window()
        with mock.patch.object(sendart, "removable_drives", return_value=[]):
            w.show_send()
            page = w.send_page
            self.assertEqual({k: v.get() for k, v in page.v_sys.items()}, {"gba": True, "snes": True})
            page.v_sys["snes"].set(False)                         # e.g. no emulator for it on this phone
            with mock.patch.object(sendart, "plan", side_effect=RuntimeError("stop here")):
                page._run(self.root, open_after=False)
            self.assertEqual(w.settings["send_left_out"], ["snes"])
            self.rom("n64", "Rocket Orchard.z64")                 # a shelf new since then starts chosen
            f = self.card.data / "labels/n64/Rocket Orchard.png"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(png())
            w.show(0)
            w.show_send()
            got = {k: v.get() for k, v in page.v_sys.items()}
        self.assertEqual((got["gba"], got["snes"], got.get("n64", True)), (True, False, True))
        page.busy = False

    def test_send_lists_the_phones_shelves_and_makes_a_checked_folder(self):
        self.rom("gba", "Tin Parade.gba")
        f = self.card.data / "labels" / "gba" / "Tin Parade.png"
        f.parent.mkdir(parents=True)
        f.write_bytes(png())
        root, w = self.window()
        out = self.root / "phone"
        out.mkdir()
        with mock.patch.object(sendart, "removable_drives", return_value=[]):
            w.show_send()
        page = w.send_page
        self.assertEqual(list(page.v_sys), ["gba"])
        self.assertEqual(str(page.drive_b.cget("state")), "disabled")
        with mock.patch.object(os, "startfile", create=True) as opened:
            page._run(out, open_after=True)
            self.assertTrue(self.pump(root, w, lambda: not page.busy, 500))
        self.assertIn("Checked: 1 files", page.said_l.cget("text"))
        opened.assert_called_once_with(str(out / "RetroShelf"))  # RENAME-STEP2
        self.assertTrue((out / "RetroShelf" / "labels" / "gba" / "Tin Parade.png").is_file())  # RENAME-STEP2

    def test_send_scrolls_when_the_shelves_dont_fit(self):
        """Owner's 0.9.1 screenshot at 150 %: the line under "Clips too" was cut off. Now the column scrolls."""
        import tkinter as tk
        root, w = self.window()
        with mock.patch.object(sendart, "removable_drives", return_value=[]):
            w.show_send()
        page = w.send_page
        for i in range(40):
            w._check(page.shelves, f"Shelf {i}", tk.BooleanVar(value=True), command=lambda: None)
        page.col.watch()
        root.update()
        page.col.fit()
        root.update()
        self.assertTrue(page.col.needed)
        self.assertEqual(page.col.bar.winfo_manager(), "pack")
        tall = float(str(page.col.canvas.cget("scrollregion")).split()[3])
        self.assertGreaterEqual(tall, page.col.inner.winfo_reqheight() - 10)     # scrolls down to the last line


def ui_plan_gate():
    from scrapehelper import plan
    return plan.Gate


if __name__ == "__main__":
    unittest.main()
