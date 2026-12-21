"""Automatic label art (owner, 2026-12-19): libretro's git links followed, the logo label (pick B) written and drawn,
CartShelf's own ScreenScraper ID used only with the user's account, and Download art by itself."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, logo_label, ss_app  # noqa: E402
from cartshelf.library import scan_system  # noqa: E402
from cartshelf.scraper import Accounts, Libretro, ScrapeJob, linked_name  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402

pygame.init()


def png(size=(40, 30), colour=(200, 40, 40, 255)) -> bytes:
    s = pygame.Surface(size, pygame.SRCALPHA)
    s.fill(colour)
    buf = io.BytesIO()
    pygame.image.save(s, buf, "x.png")
    return buf.getvalue()


BOX, LOGO = png((114, 60), (30, 120, 200, 255)), png((50, 20), (250, 220, 0, 255))
GH = "https://raw.githubusercontent.com/libretro-thumbnails/Nintendo_-_Game_Boy_Advance/master/"


class Net:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url):
        self.calls.append(url)
        for prefix, answer in self.routes:
            if url.startswith(prefix):
                return answer
        return 404, b""


class LogoLabelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.roms, self.labels = root / "roms", root / "data" / "labels"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "Banjo (USA) (Rev 1).gba").write_bytes(b"rom")
        self.addCleanup(art.use_logo_labels, art.LOGO_LABELS["on"])

    def tearDown(self):
        self.tmp.cleanup()

    def games(self):
        return scan_system(BY_ID["gba"], self.roms, self.labels)

    def test_git_link_is_followed_once(self):
        self.assertEqual(linked_name(b"Banjo (USA).png"), "Banjo (USA).png")
        self.assertIsNone(linked_name(b"../../etc/passwd.png"))
        self.assertIsNone(linked_name(b"\x89PNG..."))
        net = Net([(GH + "Named_Boxarts/Banjo%20%28USA%29%20%28Rev%201%29.png", (200, b"Banjo (USA).png")),
                   (GH + "Named_Boxarts/Banjo%20%28USA%29.png", (200, BOX))])
        lib = Libretro(get=net)
        lib._misses = Libretro.SERVER_MISSES           # GitHub only
        self.assertEqual(lib.boxart("gba", "Banjo (USA) (Rev 1)"), BOX)

    def test_job_writes_logo_pair_and_the_label_becomes_the_logo_label(self):
        net = Net([(GH + "Named_Boxarts/", (200, BOX)), (GH + "Named_Logos/", (200, LOGO))])
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, logos=True)
        job.libretro._misses = Libretro.SERVER_MISSES
        job.run()
        self.assertEqual(job.progress.found, 1, job.progress.message)
        shapes = self.labels.parent / "shapes" / "gba" / "Banjo (USA) (Rev 1)"
        self.assertEqual(sorted(p.name for p in shapes.iterdir()), ["herobox.png", "logo.png"])
        self.assertEqual(list(shapes.parent.glob(".*part")), [])
        game = self.games()[0]
        art.use_logo_labels(False)      # box art the label's shape: the box art, as before ...
        self.assertEqual(art.shape_pick(game, (game.label_kind, game.label))[0], "art")
        art.use_logo_labels(True)       # ... the logo label on every cart (pick B)
        kind, hero = art.shape_pick(game, (game.label_kind, game.label))
        self.assertEqual(kind, "compose")
        spec = art.fit_spec(game, kind, hero, "gba")
        self.assertTrue(spec.blur, spec)
        label = art.image_label(hero, 120, 80, "gba", spec)
        self.assertEqual(label.get_size(), (120, 80))
        r, g, b, _ = label.get_at((2, 2))           # the blurred box art (a corner, clear of the logo), dimmed not black
        self.assertGreater(b, 60, (r, g, b))

    def test_job_lists_the_games_it_asked_about_found_or_not(self):
        (self.roms / "gba" / "Nothing Anywhere (USA).gba").write_bytes(b"rom")
        net = Net([(GH + "Named_Boxarts/Banjo", (200, BOX))])
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, auto=True)
        job.libretro._misses = Libretro.SERVER_MISSES
        job.run()
        self.assertEqual(sorted(job.asked), sorted(g.key for g in self.games()))
        again = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, auto=True)
        again.run()
        nothing = [g.key for g in self.games() if g.title.startswith("Nothing")]
        self.assertEqual(again.asked, nothing)    # (the job itself asks again: App._art_asked is what skips it)

    def test_logo_labels_off_shows_box_art_that_does_not_fit_either(self):
        # SP 4 labels2: with Logo labels off, a box far off the label's shape (GBA) still got the logo label
        global BOX
        square, BOX = BOX, png((60, 60), (30, 120, 200, 255))
        try:
            net = Net([(GH + "Named_Boxarts/", (200, BOX)), (GH + "Named_Logos/", (200, LOGO))])
            job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, logos=True)
            job.libretro._misses = Libretro.SERVER_MISSES
            job.run()
        finally:
            BOX = square
        game = self.games()[0]
        art.use_logo_labels(False)
        self.assertEqual(art.shape_pick(game, (game.label_kind, game.label))[0], "art")
        art.use_logo_labels(True)
        self.assertEqual(art.shape_pick(game, (game.label_kind, game.label))[0], "compose")

    def test_existing_box_art_gets_its_logo_without_a_new_lookup(self):
        (self.labels.parent / "boxart" / "gba").mkdir(parents=True)
        (self.labels.parent / "boxart" / "gba" / "Banjo (USA) (Rev 1).png").write_bytes(BOX)
        net = Net([(GH + "Named_Logos/", (200, LOGO))])
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, logos=True)
        job.libretro._misses = Libretro.SERVER_MISSES
        job.run()
        self.assertTrue(all("Named_Logos" in u for u in net.calls), net.calls)
        self.assertTrue(logo_label.has_pair(self.labels.parent, "gba", "Banjo (USA) (Rev 1)"))

    def test_auto_job_gives_up_without_network(self):
        from cartshelf.scraper import ScrapeError
        for n in range(5):
            (self.roms / "gba" / f"Game {n} (USA).gba").write_bytes(b"rom")

        def down(url):
            raise ScrapeError("network error at somewhere: no route")
        job = ScrapeJob(self.games(), self.labels, Accounts(), get=down, pause=0, logos=True, auto=True)
        job.run()
        self.assertIn("No internet", job.progress.message)
        self.assertEqual(job.progress.errors, 3)

    def test_builtin_developer_id(self):
        key = Path(self.tmp.name) / "ss_app.key"
        key.write_text(ss_app.pack("cartshelf", "s3cret"))
        self.assertNotIn("s3cret", key.read_text())
        with mock.patch.object(ss_app, "KEY_FILE", key):
            ss_app._cache.clear()
            self.addCleanup(ss_app._cache.clear)
            acc = Accounts()
            self.assertEqual((acc.dev_id, acc.dev_password), ("cartshelf", "s3cret"))
            self.assertTrue(acc.ss_ready)
            self.assertFalse(acc.ss_use)                     # no user account: libretro only
            acc.ss_user, acc.ss_password = "me", "pw"
            self.assertTrue(acc.ss_use)
            own = Accounts(ss_devid="mine", ss_devpassword="p")
            self.assertEqual(own.dev_id, "mine")             # one typed on Accounts wins
            self.assertTrue(own.ss_use)
        ss_app._cache.clear()
        self.assertFalse(Accounts().ss_ready or Accounts().ss_use)   # (this checkout has no key file)


    def test_id_only_asks_screenscraper_and_falls_back_to_libretro_when_refused(self):
        key = Path(self.tmp.name) / "ss_app.key"
        key.write_text(ss_app.pack("cartshelf", "s3cret"))
        with mock.patch.object(ss_app, "KEY_FILE", key):
            ss_app._cache.clear()
            self.addCleanup(ss_app._cache.clear)
            self.assertIsNone(ScrapeJob(self.games(), self.labels, Accounts(), pause=0).ss)       # default: sign-in needed
            net = Net([("https://api.screenscraper.fr/", (403, b"refused")), (GH + "Named_Boxarts/", (200, BOX))])
            job = ScrapeJob(self.games(), self.labels, Accounts(), get=net, pause=0, auto=True, id_only=True)
            job.libretro._misses = Libretro.SERVER_MISSES
            job.run()
        self.assertTrue(any("screenscraper" in u for u in net.calls))
        self.assertEqual(job.progress.found, 1, job.progress.message)      # libretro's box art after the refusal
        self.assertIsNone(job.ss)

    def test_media_list_without_parsing_the_whole_answer(self):
        from cartshelf.scraper import media_list
        answer = ('{"header":{"type":"not a media"},"response":{"jeu":{"noms":[{"region":"us","text":"A {b}"}],'
                  '"medias":[{"type":"support-texture","parent":"jeu","url":"https:\\/\\/x\\/t?a=1","region":"us","format":"png"},'
                  '{"type":"box-2D","parent":"jeu","url":"https://x/b","region":"eu"}]}}}')
        got = media_list(answer)
        self.assertEqual([m["type"] for m in got], ["support-texture", "box-2D"])
        self.assertEqual(got[0]["url"], "https://x/t?a=1")
        self.assertEqual(media_list('{"response":{"jeu":{}}}'), [])

    def test_owner_file_formats(self):
        for text in ('{"devid": "a", "devpassword": "b"}', "devid = a\ndevpassword = b\n", "Login: a\nPassword: b",
                     "\ufeffa\nb\n", "# CartShelf\nID=a\nPassword=b"):
            self.assertEqual(ss_app.parse_text(text), ("a", "b"), text)
        self.assertEqual(ss_app.parse_text("only one line"), ("", ""))

    def test_build_reads_the_owner_file_and_never_ships_a_checkout_key(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import make_port
        f = Path(self.tmp.name) / "screenscraper-dev.txt"
        f.write_text("devid = a\ndevpassword = b\n")
        with mock.patch.dict(os.environ, {"CARTSHELF_SS_DEV_FILE": str(f)}):
            self.assertEqual(make_port.owner_ss_id(), ("a", "b"))
        self.assertTrue(make_port.skipped(Path("cartshelf/ss_app.key")))


    def test_member_lines_for_a_test_sp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "dev"))
        import ss_account_put
        self.assertEqual(ss_account_put.member("devid = a\ndevpassword = b\nssuser = me\nsspassword = pw\n"), ("me", "pw"))
        self.assertEqual(ss_account_put.member("devid = a\ndevpassword = b"), ("", ""))     # never the developer password
        f, acc = Path(self.tmp.name) / "s.txt", Path(self.tmp.name) / "accounts.json"
        f.write_text("ssuser = me\nsspassword = pw\n")
        acc.write_text('{"ra_user": "x"}')
        with mock.patch.dict(os.environ, {"CARTSHELF_SS_DEV_FILE": str(f)}):
            self.assertEqual(ss_account_put.main([str(acc)]), 0)
        self.assertEqual(Accounts.load(acc).ss_user, "me")
        self.assertIn("ra_user", acc.read_text())


if __name__ == "__main__":
    unittest.main()
