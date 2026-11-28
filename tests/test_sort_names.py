"""Sort names (ES-DE gap #5, manager 2026-11-28): gamelist.xml's <sortname> is honoured and A-Z leaves out a leading "The", on every build; L2 / R2's
letters follow the same order. Only the order changes: titles are shown as they were."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import jump_tab, library, library_cache, sorting  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402

GAMELIST = """<?xml version="1.0"?>
<gameList>
  <game><path>./Zelda.sfc</path><name>The Legend of Zelda: A Link to the Past</name></game>
  <game><path>./FF6.sfc</path><name>Final Fantasy III</name><sortname>Final Fantasy 6</sortname></game>
  <game><path>./Mario.sfc</path><name>Super Mario World</name><sortname>  </sortname></game>
</gameList>
"""


def game(title, sort_name=""):
    return SimpleNamespace(title=title, sort_name=sort_name, key=title, system=BY_ID["snes"], year=None)


class Key(unittest.TestCase):
    def test_the_left_out_and_sortname_first(self):
        k = sorting.title_key
        self.assertEqual(k(game("The Legend of Zelda")), "legend of zelda")
        self.assertEqual(k(game("THE  Last Ninja")), "last ninja")
        self.assertEqual(k(game("Theme Park")), "theme park")                 # a word starting "The" stays
        self.assertEqual(k(game("The")), "the")                               # nothing after it: as it is
        self.assertEqual(k(game("Final Fantasy III", "Final Fantasy 6")), "final fantasy 6")
        self.assertEqual(k(game("The Hobbit", "Hobbit, The")), "hobbit, the")  # the user's own sort name wins as written
        self.assertEqual(k(SimpleNamespace(title="No field")), "no field")    # (a game made without the field)

    def test_a_to_z(self):
        games = [game("The Legend of Zelda"), game("Kirby"), game("Mega Man"), game("Final Fantasy III", "Final Fantasy 6"), game("Final Fantasy V")]
        self.assertEqual([g.title for g in sorting.sort_games(games, "az")],
                         ["Final Fantasy III", "Final Fantasy V", "Kirby", "The Legend of Zelda", "Mega Man"])

    def test_the_letter_tab_follows_it(self):
        app = SimpleNamespace(state=SimpleNamespace(is_favorite=lambda k: False))
        self.assertEqual(jump_tab.group(app, game("The Legend of Zelda"), "az"), (("letter", "L"), ("text", "L")))
        self.assertEqual(jump_tab.group(app, game("Final Fantasy III", "Zz"), "az")[0], ("letter", "Z"))


class Scan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms = Path(tmp.name) / "roms"
        (self.roms / "snes").mkdir(parents=True)
        for n in ("Zelda", "FF6", "Mario", "Kirby"):
            (self.roms / "snes" / f"{n}.sfc").write_bytes(b"x")
        (self.roms / "snes" / "gamelist.xml").write_text(GAMELIST, encoding="utf-8")
        self.labels = Path(tmp.name) / "labels"

    def test_read_sorted_and_kept_in_the_cache(self):
        games = library.scan_system(BY_ID["snes"], self.roms, self.labels)
        self.assertEqual([(g.title, g.sort_name) for g in games],
                         [("Final Fantasy III", "Final Fantasy 6"), ("Kirby", ""), ("The Legend of Zelda: A Link to the Past", ""),
                          ("Super Mario World", "")])                       # titles shown as ever; a blank <sortname> is none
        cache = self.roms.parent / "cache.json"
        library_cache.save(cache, {"snes": games}, self.roms, self.labels)
        back = library_cache.load(cache, self.roms, self.labels)["snes"]
        self.assertEqual([(g.title, g.sort_name) for g in back], [(g.title, g.sort_name) for g in games])
        self.assertEqual(library_cache.signature({"snes": back}), library_cache.signature({"snes": games}))
        games[0].sort_name = "Other"
        self.assertNotEqual(library_cache.signature({"snes": back}), library_cache.signature({"snes": games}))   # a new sort name: the quiet rescan sees it


if __name__ == "__main__":
    unittest.main()
