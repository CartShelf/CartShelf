"""arcade_names (group 2, 2026-11-22): made-up lists in temp folders, no network."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_arcade_names as maker  # noqa: E402

from cartshelf import arcade_names as an  # noqa: E402
from cartshelf import arcade_table, systems  # noqa: E402

LIST = """<!-- made up -->
<game>
\t<mamename>zapper</mamename>
\t<realname>Zapper &amp; Co (World 910522)</realname>
</game>
<game>
\t<mamename>zapperj</mamename>
\t<realname>Zapper &amp; Co (Japan)</realname>
</game>
<game><mamename>lonely</mamename><realname>Lonely Game (Rev 2)</realname></game>
<game><mamename>broken</mamename><realname>
"""


class NameTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.list = self.dir / "mamenames.xml"
        self.list.write_text(LIST, encoding="utf-8")

    def test_order(self):
        local, table = {"aa": "Local (USA)"}, {"aa": "Table", "bb": "Table B", "pacman": "Table Pac"}
        self.assertEqual(an.title("aa", "My Name", local, table), "My Name")
        self.assertEqual(an.title("aa", "AA", local, table), "Local")       # the name only repeats the code
        self.assertEqual(an.title("AA", "", None, table), "Table")
        self.assertEqual(an.title("pacman", "", None, table), "Table Pac")
        self.assertEqual(an.title("pacman", "", None, {}), "Pac-Man")       # typed by hand
        self.assertEqual(an.title("zz9", "", None, {}), "ZZ9")

    def test_local_list_reads_only_the_wanted_codes(self):
        self.assertEqual(an.read_names(self.list, ["ZAPPER", "broken", "nope"]), {"zapper": "Zapper & Co (World 910522)"})
        self.assertEqual(an.read_names(self.list, []), {})
        self.assertEqual(self.list.read_text(encoding="utf-8"), LIST)       # never written
        self.assertEqual([p.name for p in self.dir.iterdir()], ["mamenames.xml"])

    def test_clones_keep_their_tags_only_when_needed(self):
        codes = ["zapper", "zapperj", "lonely"]
        got = an.titles([(c, "") for c in codes], an.read_names(self.list, codes), {})
        self.assertEqual(got, {"zapper": "Zapper & Co (World 910522)", "zapperj": "Zapper & Co (Japan)",
                               "lonely": "Lonely Game"})
        mine = an.titles([("zapper", "Same"), ("zapperj", "Same")], an.read_names(self.list, codes), {})
        self.assertEqual(set(mine.values()), {"Same"})                      # the user's own names always win

    def test_missing_damaged_and_huge_lists(self):
        self.assertEqual(an.read_names(self.dir / "none.xml", ["a"]), {})
        self.assertEqual(an.read_names(self.dir, ["a"]), {})                # a folder
        bad = self.dir / "bad.xml"
        bad.write_bytes(b"\xff\xfe\x00<mamename>a</mamename" * 50)
        self.assertEqual(an.read_names(bad, ["a"]), {})
        with mock.patch.object(an, "MAX_BYTES", 10):
            self.assertEqual(an.read_names(self.list, ["zapper"]), {})

    def test_bios_hidden_but_never_a_titled_file(self):
        f = self.dir / "bioses.xml"
        f.write_text("<bios>mybios</bios>\n<device>mydev</device>", encoding="utf-8")
        extra = an.read_not_games(f, self.dir / "none.xml")
        self.assertEqual(extra, {"mybios", "mydev"})
        for code in ("neogeo", "NEOGEO", "mybios", "mydev"):
            self.assertTrue(an.hidden(code, "", extra), code)
        self.assertTrue(an.hidden("neogeo", "neogeo"))
        self.assertFalse(an.hidden("neogeo", "A Real Title"))
        self.assertFalse(an.hidden("sf2", "", extra))

    def test_both_arcade_shelves_on_every_build(self):      # (was "no shelf yet" until the shelves came, 2026-11-30)
        for build in ("lite", "pc", "android"):
            self.assertEqual(set(an.SYSTEMS) & {s.id for s in systems.for_build(build)}, set(an.SYSTEMS), build)


class TableTests(unittest.TestCase):
    def test_table(self):
        self.assertGreater(len(arcade_table.TABLE), 500)
        for code, name in arcade_table.TABLE.items():
            self.assertTrue(maker.CODE.match(code) and name.strip() == name and name.isprintable(), code)
        self.assertEqual(arcade_table.TABLE["sf2"], "Street Fighter II")
        for text in ("CC0", maker.QUERY, "Read 20"):                       # source, query and date kept with it
            self.assertIn(text, arcade_table.__doc__)

    def test_own_titles_and_bios(self):
        for code in (*an.OWN, *an.BIOS):
            self.assertTrue(maker.CODE.match(code), code)
        self.assertFalse(set(an.OWN) & set(arcade_table.TABLE))            # only what the table lacks
        self.assertFalse(an.BIOS & (set(an.OWN) | set(arcade_table.TABLE)))

    def test_maker(self):
        def row(c, t):
            return {"code": {"value": c}, "title": {"value": t}}
        table = maker.rows({"results": {"bindings": [row("b", "B  \n Game"), row("a", 'A "x"'), row("bad/code", "X"),
                                                     row("two", "One"), row("two", "Other"), row("dup", "D"),
                                                     row("dup", "D")]}})
        self.assertEqual(table, {"a": 'A "x"', "b": "B Game", "dup": "D"})
        ns = {}
        exec(maker.module(table, "2026-01-01"), ns)
        self.assertEqual(ns["TABLE"], table)


if __name__ == "__main__":
    unittest.main()
