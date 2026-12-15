"""The user's own stickers (own_stickers.py; owner, 2026-11-28: "easy to add new ones without a whole new build"): PNGs in <data>/stickers
on the Desk Editor's sheet when it opens, as normal stickers; a gone or broken file skipped quietly. Made-up pictures only: nothing of the
owner's is read here."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk, desk_look, own_stickers, pointer  # noqa: E402
from needs_android import needs_android  # Android-only parts: skipped where cartshelf/android isn't there (the public copy)  # noqa: E402


def picture(path: Path, w=120, h=80, pad=20):
    """A made-up sticker: a blob on a see-through canvas with `pad` empty pixels round it."""
    s = pygame.Surface((w + 2 * pad, h + 2 * pad), pygame.SRCALPHA)
    pygame.draw.ellipse(s, (200, 120, 40, 255), (pad, pad, w, h))
    pygame.image.save(s, str(path))


class Base(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.addCleanup(pygame.quit)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.folder = self.data / "stickers"
        self.folder.mkdir()
        old = list(own_stickers._root)
        self.addCleanup(lambda: own_stickers._root.__setitem__(slice(None), old))
        own_stickers.use(self.data)
        self.addCleanup(desk_look.clear)
        desk_look.clear()


class Folder(Base):
    def test_the_folder_as_it_is_when_asked(self):
        picture(self.folder / "b-cat.png")
        picture(self.folder / "A dog.PNG")
        (self.folder / "notes.txt").write_text("x")
        picture(self.folder / ".hidden.png")
        self.assertEqual(own_stickers.names(), ["own:A dog.PNG", "own:b-cat.png"])
        picture(self.folder / "c.png")                                   # a new file: there the next time (no restart)
        self.assertIn("own:c.png", own_stickers.names())

    def test_no_folder_none(self):
        own_stickers.use(self.data / "nowhere")
        self.assertEqual(own_stickers.names(), [])

    def test_only_a_file_name_never_a_path(self):
        self.assertIsNone(own_stickers.path("own:../theme.png"))
        self.assertIsNone(own_stickers.path("own:"))
        self.assertIsNone(own_stickers.picture("own:../x.png"))

    def test_titles(self):
        self.assertEqual(own_stickers.title("own:pebble-by-friend.png"), "Pebble by friend")
        self.assertEqual(own_stickers.title("own:big_tail.png"), "Big tail")

    def test_trimmed_to_what_shows(self):
        picture(self.folder / "a.png", 120, 80, 20)
        self.assertEqual(own_stickers.picture("own:a.png").get_size(), (120, 80))

    def test_gone_or_broken_is_none(self):
        (self.folder / "broken.png").write_bytes(b"not a picture")
        self.assertIsNone(own_stickers.picture("own:broken.png"))
        self.assertIsNone(own_stickers.picture("own:gone.png"))


class Drawn(Base):
    def test_fitted_like_a_built_in_with_its_border(self):
        picture(self.folder / "a.png", 120, 80, 0)
        s = desk_look.sticker("own:a.png")
        b = 2 * desk_look.P(desk_look.BORDER_W)
        self.assertEqual(max(s.get_size()), desk_look.art_side() + b)              # the longest side as a built-in's art
        self.assertEqual(s.get_size()[0] - b, desk_look.art_side())
        self.assertIs(desk_look.sticker("own:a.png"), s)                           # made once
        self.assertIsNotNone(desk_look.sticker("own:a.png", peel=True))
        self.assertIsNotNone(desk_look.placed("own:a.png", 30, False, 1.5))

    def test_a_gone_file_is_skipped_quietly(self):
        c = pygame.Surface((720, 480))
        before = pygame.image.tobytes(c, "RGB")
        self.assertIsNone(desk_look.sticker("own:gone.png"))
        self.assertIsNone(desk_look.draw_one(c, "own:gone.png", 100, 100))
        desk_look.draw_stickers(c, [desk.Placement("own:gone.png", 100, 100)])
        desk_look.warm([desk.Placement("own:gone.png", 100, 100)])
        self.assertEqual(pygame.image.tobytes(c, "RGB"), before)

    def test_on_the_desk_like_the_others(self):
        picture(self.folder / "a.png")
        c = pygame.Surface((720, 480))
        before = pygame.image.tobytes(c, "RGB")
        desk_look.draw_stickers(c, [desk.Placement("own:a.png", 300, 200, 45, True)])
        self.assertNotEqual(pygame.image.tobytes(c, "RGB"), before)


CAT = ["..W....W..",            # a made-up pixel-art sticker with its own white rim (W) round a dark/orange body, 6 px blocks
       ".WDW..WDW.",
       "WDDDWWDDDW",
       "WDDDDDDDDW",
       "WDOODDOODW",
       "WDDDOODDDW",
       ".WDDDDDDW.",
       "..WWWWWW.."]


def pixel_sticker(path: Path, rows=CAT, block=6, rim=(255, 255, 255)):
    """Blocks with hard edges (alpha 0 or 255) on a see-through canvas, like Pebble's."""
    cols = {"W": rim, "D": (33, 33, 33), "O": (187, 135, 30)}
    s = pygame.Surface((len(rows[0]) * block + 8, len(rows) * block + 8), pygame.SRCALPHA)
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch in cols:
                s.fill(cols[ch], (4 + i * block, 4 + j * block, block, block))
    pygame.image.save(s, str(path))


class OwnEdge(Base):
    """Owner, 2026-12-05: "pebble sticker shouldn't have this extra outline on it". An own sticker whose picture already has a light rim
    gets no second border; others keep it, built-ins are as before."""

    def setUp(self):
        super().setUp()
        own_stickers._pictures.clear()                                   # (read once per opening: each test draws its own pictures)
        self.addCleanup(own_stickers._pictures.clear)

    def rim_of(self, s):
        shows = pygame.mask.from_surface(s)
        inner = shows
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            inner = inner.overlap_mask(shows, d)
        rim = shows.copy()
        rim.erase(inner, (0, 0))
        return [tuple(s.get_at(p))[:3] for p in rim.outline()]

    def test_a_white_rimmed_pixel_sticker_gets_no_extra_border(self):
        pixel_sticker(self.folder / "cat.png")
        pic = own_stickers.picture("own:cat.png")
        self.assertTrue(desk_look.own_edge(pic))
        s = desk_look.sticker("own:cat.png")
        whole = desk_look.art_side() + 2 * desk_look.P(desk_look.BORDER_W)
        self.assertEqual(max(s.get_size()), whole)                                 # as big on the desk as a bordered one
        w, h = pic.get_size()
        k = whole / max(w, h)
        same = pygame.transform.smoothscale(pic, (round(w * k), round(h * k)))
        self.assertEqual(pygame.image.tobytes(s, "RGBA"), pygame.image.tobytes(same, "RGBA"))   # just the picture, nothing round it
        self.assertNotIn(desk_look.BORDER, self.rim_of(s))

    def test_a_plain_blob_still_gets_its_border(self):
        picture(self.folder / "a.png", 120, 80, 0)
        self.assertFalse(desk_look.own_edge(own_stickers.picture("own:a.png")))
        s = desk_look.sticker("own:a.png")
        self.assertEqual(max(s.get_size()), desk_look.art_side() + 2 * desk_look.P(desk_look.BORDER_W))
        rim = self.rim_of(s)
        self.assertGreater(rim.count(desk_look.BORDER), 0.9 * len(rim))           # the cream die-cut border, as before

    def test_what_counts_as_its_own_edge(self):
        blob = pygame.Surface((40, 30), pygame.SRCALPHA)
        pygame.draw.ellipse(blob, (240, 240, 240), blob.get_rect())
        self.assertTrue(desk_look.own_edge(blob))                                  # all light: its own edge
        dark_rim = [r.replace("W", "D").replace("O", "W") for r in CAT]             # light inside, a dark outline
        pixel_sticker(self.folder / "d.png", dark_rim)
        self.assertFalse(desk_look.own_edge(own_stickers.picture("own:d.png")))
        pixel_sticker(self.folder / "y.png", rim=(250, 230, 60))                    # a bright but coloured rim isn't a die-cut edge
        self.assertFalse(desk_look.own_edge(own_stickers.picture("own:y.png")))
        half = pygame.Surface((40, 40), pygame.SRCALPHA)
        half.fill((255, 255, 255))
        half.fill((33, 33, 33), (0, 0, 40, 20))                                   # half the rim light: not enough
        self.assertFalse(desk_look.own_edge(half))
        self.assertFalse(desk_look.own_edge(pygame.Surface((5, 5), pygame.SRCALPHA)))   # nothing shows

    def test_peel_still_folds_a_borderless_one(self):
        pixel_sticker(self.folder / "cat.png", ["WWWWWWWW"] + ["WDDDDDDW"] * 6 + ["WWWWWWWW"])
        flat = desk_look.sticker("own:cat.png")
        peeled = desk_look.sticker("own:cat.png", peel=True)
        self.assertEqual(peeled.get_size(), flat.get_size())
        w = flat.get_width()
        self.assertEqual(flat.get_at((w - 3, 2)).a, 255)
        self.assertEqual(peeled.get_at((w - 3, 2)).a, 0)                           # the corner folded back
        back = [tuple(peeled.get_at((x, y)))[:3] for x in range(w) for y in range(flat.get_height())]
        self.assertTrue(any(abs(c[0] - desk_look.BACK[0]) < 40 and abs(c[2] - desk_look.BACK[2]) < 40 and c[0] > c[2] for c in back))
        self.assertIsNotNone(desk_look.placed("own:cat.png", 30, True, 1.5))

    def test_built_ins_never_asked(self):
        with mock.patch.object(desk_look, "own_edge", side_effect=AssertionError("built-ins keep their border")):
            for name in desk.STICKERS:
                s = desk_look.sticker(name)
                self.assertEqual(s.get_width(), desk_look.art_side() + 2 * desk_look.P(desk_look.BORDER_W))
                self.assertIn(desk_look.BORDER, self.rim_of(s))


class Editor(Base):
    def test_kept_in_desk_json_and_on_the_sheet_after_the_five(self):
        picture(self.folder / "a.png")
        path = self.data / "desk.json"
        desk.save(path, [desk.Placement("heart", 100, 100), desk.Placement("own:a.png", 200, 100), desk.Placement("own:gone.png", 300, 100)])
        got = desk.load(path)
        self.assertEqual([p.sticker for p in got], ["heart", "own:a.png", "own:gone.png"])   # a gone one stays in the file, drawn as nothing
        ed = desk.Editor(got, posters=[], own=own_stickers.names())
        self.assertEqual(ed.sheet_items, list(desk.STICKERS) + ["own:a.png", desk.POSTER])
        ed.sheet, ed.sheet_sel = True, 5
        ed.action("a")                                                   # already on the desk: lifted, as a built-in
        self.assertEqual(ed.chosen.sticker, "own:a.png")

    def test_a_new_one_is_put_on_the_desk(self):
        picture(self.folder / "a.png")
        ed = desk.Editor([], posters=None, own=own_stickers.names())
        ed.sheet, ed.sheet_sel = True, ed.sheet_items.index("own:a.png")
        ed.action("a")
        self.assertEqual([p.sticker for p in ed.placements], ["own:a.png"])

    def test_many_own_ones_a_window_of_seven(self):
        for i in range(10):
            picture(self.folder / f"s{i:02}.png", 40, 40, 0)
        items = list(desk.STICKERS) + own_stickers.names() + [desk.POSTER]
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        pointer._hits.clear()
        c = pygame.Surface((720, 480))
        desk_look._sheet(c, 12, set(), items)
        picks = [h[2] for h in pointer._hits if h[1] == "pick"]
        self.assertEqual(len(picks), desk_look.SHEET_SHOWN)
        self.assertEqual([p[0] for p in picks], list(range(9, 16)))     # round the chosen one, the real indexes
        pointer._hits.clear()
        desk_look._sheet(c, 0, set(), list(desk.STICKERS) + [desk.POSTER])
        self.assertEqual([h[2][0] for h in pointer._hits if h[1] == "pick"], list(range(6)))   # (as before: all six)


@needs_android
class OnThePhone(Base):
    """The finger panel (android/desk_touch.py; manager's go, 2026-11-29): its tiles show the user's own stickers too; with more than its
    tiles, the last one is "More" and shows the next ones (one tap, no page of its own)."""

    def test_five_or_fewer_as_ever(self):
        from cartshelf.android import desk_touch
        ed = desk.Editor([], own=[])
        self.assertEqual(desk_touch.page(ed, 5), (list(desk.STICKERS), None))

    def test_more_than_the_tiles_go_in_pages(self):
        from cartshelf.android import desk_touch
        own = [f"own:s{i}.png" for i in range(9)]
        ed = desk.Editor([], own=own)
        every = list(desk.STICKERS) + own
        seen = []
        for k in range(4):
            shown, more = desk_touch.page(ed, 5)
            self.assertEqual((len(shown) <= 4, more), (True, (k, 4)))
            seen += shown
            desk_touch.next_page(ed, 5)
        self.assertEqual(seen, every)                                  # every sticker on one page or another, in order
        self.assertEqual(desk_touch.page(ed, 5)[1], (0, 4))            # round again

    def test_the_editor_gets_the_folder_and_a_gone_one_is_an_empty_tile(self):
        from types import SimpleNamespace
        from cartshelf.android import desk_touch
        picture(self.folder / "a.png")
        app = SimpleNamespace(desk=[], poster_keys=lambda: None)
        with mock.patch.object(desk_touch, "upright", lambda a: False):
            ed = desk_touch.editor(app)
        self.assertIn("own:a.png", ed.own)
        self.assertIsNotNone(desk_touch._tile("own:a.png", 60, False))
        self.assertIsNone(desk_touch._tile("own:gone.png", 60, False))


class InTheApp(unittest.TestCase):
    def test_the_folder_is_read_as_the_editor_opens(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            (base / "roms" / "gba").mkdir(parents=True)
            (base / "roms" / "gba" / "A.gba").write_bytes(b"x")
            from cartshelf.app import App
            from cartshelf.config import load_config
            with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch("cartshelf.pc.installed_launchers", lambda: set()), \
                    mock.patch("cartshelf.pc.esde_install", return_value=None), mock.patch.object(pygame.mouse, "set_visible"):
                app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
                app.mode = "home"
                app.open_desk_editor()
                self.assertFalse([n for n in app.desk_editor.sheet_items if own_stickers.is_own(n)])
                app.desk_editor = None
                (base / "data" / "stickers").mkdir()
                picture(base / "data" / "stickers" / "pebble.png")       # put in while CartShelf runs
                app.open_desk_editor()
                self.assertIn("own:pebble.png", app.desk_editor.sheet_items)
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
