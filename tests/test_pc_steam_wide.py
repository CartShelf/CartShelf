"""pc/steam.py wide art ("art for every label shape", 2026-11-22): Steam's header (with its title), else its hero, is
offered as a "shape" choice next to the cover, read from Steam's own cache; a Steam game on a wide cart picks it
through shapes.best_choice, on its own shelf it keeps the cover. Made-up Steam folders, no real files."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import shapes  # noqa: E402
from cartshelf.pc import steam  # noqa: E402


def picture(path: Path, w: int, h: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(pygame.Surface((w, h)), str(path))
    return path


class SteamWideTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "Steam")
        self.cache = self.root / "appcache" / "librarycache"
        (self.root / "steamapps").mkdir(parents=True)
        (self.root / "steamapps" / "libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n "0" { "path" "%s" }\n}\n' % str(self.root).replace("\\", "\\\\"), encoding="utf-8")
        for appid, name in (("10", "Tall And Wide"), ("20", "Wide Only"), ("30", "Hero Only")):
            (self.root / "steamapps" / f"appmanifest_{appid}.acf").write_text(
                '"AppState"\n{\n "appid" "%s"\n "name" "%s"\n "StateFlags" "4"\n "installdir" "D%s"\n}\n'
                % (appid, name, appid), encoding="utf-8")

    def test_header_first_then_hero_and_nested_folders(self):
        picture(self.cache / "10" / "library_600x900.jpg", 60, 90)
        picture(self.cache / "10" / "library_hero.jpg", 192, 62)
        picture(self.cache / "10" / "abc123" / "header.jpg", 46, 21)       # newer Steam: a hashed subfolder
        self.assertEqual(steam.wide(self.root, "10").name, "header.jpg")   # the title, not the logo-free hero
        picture(self.cache / "30" / "library_hero.jpg", 192, 62)
        self.assertEqual(steam.wide(self.root, "30").name, "library_hero.jpg")
        self.assertIsNone(steam.wide(self.root, "99"))

    def test_choices_cover_then_wide_without_repeats(self):
        tall = picture(self.cache / "10" / "library_600x900.jpg", 60, 90)
        head = picture(self.cache / "10" / "header.jpg", 46, 21)
        only = picture(self.cache / "20" / "library_header.jpg", 46, 21)   # no cover: the header IS the cover
        games = {g.key: g for g in steam.games(self.root)["steam"]}
        both = games["steam:10"]
        self.assertEqual(both.choices, (("art", tall), ("shape", head)))
        self.assertEqual((both.label_kind, both.label), ("art", tall))      # its own shelf: the cover, as before
        self.assertEqual(games["steam:20"].choices, (("art", only),))       # same file: offered once
        self.assertEqual(both.uri, "steam://rungameid/10")

    def test_a_wide_cart_picks_the_header_a_tall_one_the_cover(self):
        tall = picture(self.cache / "10" / "library_600x900.jpg", 600, 900)
        head = picture(self.cache / "10" / "header.jpg", 460, 215)
        g = next(g for g in steam.games(self.root)["steam"] if g.key == "steam:10")
        self.assertEqual(shapes.best_choice(g, "sms"), ("shape", head))
        self.assertEqual(shapes.best_choice(g, "snes"), ("shape", head))
        self.assertEqual(shapes.best_choice(g, "nes"), ("art", tall))

    def test_hero_and_logo_are_offered_only_as_a_pair(self):
        tall = picture(self.cache / "10" / "library_600x900.jpg", 600, 900)
        hero = picture(self.cache / "10" / "library_hero.jpg", 1920, 620)
        mark = self.cache / "10" / "x9" / "logo.png"                       # hashed subfolder, PNG only
        mark.parent.mkdir(parents=True)
        pygame.image.save(pygame.Surface((64, 32), pygame.SRCALPHA), str(mark))
        picture(self.cache / "20" / "library_hero.jpg", 1920, 620)          # a hero without a logo: no compose
        games = {g.key: g for g in steam.games(self.root)["steam"]}
        kinds = dict((k, p) for k, p in games["steam:10"].choices)
        self.assertEqual((kinds["hero"], kinds["logoart"]), (hero, mark))
        self.assertEqual(games["steam:10"].label, tall)                     # never a label on its own
        self.assertNotIn("hero", [k for k, _ in games["steam:20"].choices])
        self.assertEqual(steam.logo(self.root, "10"), mark)
        self.assertIsNone(steam.logo(self.root, "20"))


if __name__ == "__main__":
    unittest.main()
