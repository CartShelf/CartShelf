"""whats_new.py: which versions' notes show after an update, the card's buttons, and that every slide fits the SP's card."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import scale, whats_new  # noqa: E402
from cartshelf.whats_new import Card, Slide  # noqa: E402

NOTES = {"1.2": (Slide("", "C", "c"),), "1.1": (Slide("", "B", "b"), Slide("", "B2", "b2")), "1.0": (Slide("", "A", "a"),)}
SMALL = Slide("", "small", "s", rank=3)


class Pending(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        (self.data / "update").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def seen(self):
        return (self.data / "update" / "seen").read_text().strip()

    def test_fresh_install_shows_nothing_and_marks_seen(self):
        self.assertEqual(whats_new.pending(self.data, "1.2", NOTES), [])
        self.assertEqual(self.seen(), "1.2")

    def test_fresh_install_without_update_folder(self):
        self.tmp.cleanup()
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        self.assertEqual(whats_new.pending(self.data, "1.2", NOTES), [])
        self.assertEqual(self.seen(), "1.2")

    def test_wifi_update_trial_note(self):
        (self.data / "update" / "trial").write_text("1.2 from 1.1\n")
        self.assertEqual([s.head for s in whats_new.pending(self.data, "1.2", NOTES)], ["C"])
        self.assertFalse((self.data / "update" / "seen").exists())     # written only when the card closes

    def test_manual_install_from_ok_marks_newest_first(self):
        for v in ("0.9", "1.0", "1.2"):          # ok-1.2 = this version (not "before")
            (self.data / "update" / f"ok-{v}").write_text("ok\n")
        self.assertEqual([s.head for s in whats_new.pending(self.data, "1.2", NOTES)], ["C", "B", "B2"])

    def test_seen_wins_and_same_version_again_is_nothing(self):
        (self.data / "update" / "seen").write_text("1.0\n")
        (self.data / "update" / "trial").write_text("1.2 from 0.5\n")
        self.assertEqual([s.head for s in whats_new.pending(self.data, "1.2", NOTES)], ["C", "B", "B2"])
        (self.data / "update" / "seen").write_text("1.2\n")
        self.assertEqual(whats_new.pending(self.data, "1.2", NOTES), [])

    def test_version_without_notes_marks_seen(self):
        (self.data / "update" / "seen").write_text("1.2\n")
        self.assertEqual(whats_new.pending(self.data, "1.3", NOTES), [])
        self.assertEqual(self.seen(), "1.3")

    def test_versions_compare_as_numbers(self):
        self.assertEqual([s.head for s in whats_new.slides_between("0.9.9", "0.9.10", {"0.9.10": (Slide("", "X", "x"),),
                                                                                        "0.9.9": (Slide("", "Y", "y"),)})], ["X"])

    def test_long_jump_most_important_across_versions(self):
        """owner, 2026-12-15: cap at 6, the most important from all the versions skipped; shown newest version first."""
        R1 = lambda h: Slide("", h, "x", rank=1)   # noqa: E731
        notes = {"2.0": (Slide("", "20n", "x"), SMALL, R1("20big")),
                 "1.9": (Slide("", "19n", "x"), Slide("", "19n2", "x")),
                 "1.8": (SMALL,),
                 "1.7": (R1("17big"), R1("17big2"), Slide("", "17n", "x")),
                 "1.6": (R1("16big"),)}
        got = [s.head for s in whats_new.slides_between("1.5", "2.0", notes)]
        # rank 1 first (20big, 17big, 17big2, 16big), then rank 2 by newest (20n, 19n); 19n2 / 17n / smalls left out
        self.assertEqual(got, ["20n", "20big", "19n", "17big", "17big2", "16big"])
        one = [s.head for s in whats_new.slides_between("1.9", "2.0", notes)]
        self.assertEqual(one, ["20n", "small", "20big"])       # one version: everything, small ones too, in its order
        only_small = {"2.0": (SMALL,), "1.9": (Slide("", "s2", "x", rank=3),)}
        self.assertEqual([s.head for s in whats_new.slides_between("1.0", "2.0", only_small)], ["small", "s2"])

    def test_importance_wins_across_versions(self):
        """owner, 2026-12-16: "decide the 6 most important" for a long jump, "dynamic": any range, by each slide's importance."""
        I = lambda h, n: Slide("", h, "x", rank=1, importance=n)   # noqa: E731
        notes = {"3.0": (I("a", 10), I("b", 90), I("c", 20)),
                 "2.0": (I("d", 80), I("e", 5)),
                 "1.0": (I("f", 70), I("g", 60), I("h", 15), I("i", 50))}
        self.assertEqual([s.head for s in whats_new.slides_between("0.9", "3.0", notes)], ["b", "c", "d", "f", "g", "i"])
        self.assertEqual([s.head for s in whats_new.slides_between("1.0", "3.0", notes)], ["a", "b", "c", "d", "e"])   # all fit
        one = {"3.0": tuple(I(str(n), n) for n in (10, 70, 30, 90, 50, 20, 60, 40))}
        self.assertEqual([s.head for s in whats_new.slides_between("2.0", "3.0", one)], ["70", "30", "90", "50", "60", "40"])

    def test_seven_ties(self):
        """owner, 2026-12-16: "What will you do if there are 7 ties": the newer version wins, then the order in its list."""
        I = lambda h: Slide("", h, "x", rank=1, importance=50)   # noqa: E731
        notes = {"3.0": (I("a"), I("b")), "2.0": (I("c"), I("d"), I("e")), "1.0": (I("f"), I("g"))}
        self.assertEqual([s.head for s in whats_new.slides_between("0.1", "3.0", notes)], ["a", "b", "c", "d", "e", "f"])
        one = {"3.0": tuple(I(h) for h in "abcdefg")}
        self.assertEqual([s.head for s in whats_new.slides_between("2.0", "3.0", one)], list("abcdef"))

    def test_huge_jump_keeps_the_biggest(self):
        """owner, 2026-12-16: "jumping from like 0.9.5 to 1.8.7 ... still pluck out the 6 important changes"."""
        notes = {f"1.{n}.0": tuple(Slide("", f"{n}-{k}", "x", rank=1, importance=10 + (n * 7 + k * 13) % 60) for k in range(4))
                 for n in range(40)}
        notes["1.3.0"] += (Slide("", "big old", "x", rank=1, importance=99),)
        notes["1.38.0"] += (Slide("", "big new", "x", rank=1, importance=98),)
        got = whats_new.slides_between("0.9.5", "1.39.0", notes)
        self.assertEqual(len(got), whats_new.MAX_SLIDES)
        self.assertIn("big old", [s.head for s in got])
        self.assertIn("big new", [s.head for s in got])
        self.assertEqual(sorted((whats_new.score(s) for s in got), reverse=True),
                         sorted((whats_new.score(s) for v in notes.values() for s in v), reverse=True)[:whats_new.MAX_SLIDES])

    def test_no_importance_falls_back_to_rank(self):
        self.assertEqual(whats_new.score(Slide("", "a", "x", rank=1)), 60)
        self.assertEqual(whats_new.score(Slide("", "a", "x", rank=3)), 20)
        self.assertEqual(whats_new.score(Slide("", "a", "x", rank=3, importance=95)), 95)

    def test_toast_says_since_after_a_jump(self):
        from unittest import mock
        (self.data / "update" / "trial").write_text("9.9.9 from 0.0.1\n")
        app = type("A", (), {"whats_new": None})()
        many = {"9.9.9": (Slide("", "a", "x"),), "9.9.8": (Slide("", "b", "x"),)}
        with mock.patch.object(whats_new, "NOTES", many):
            whats_new.start(app, self.data, "9.9.9")
        self.assertEqual(app.whats_new.since, "0.0.1")
        (self.data / "update" / "trial").write_text("9.9.9 from 9.9.8\n")
        (self.data / "update" / "seen").unlink(missing_ok=True)
        app.whats_new = None
        with mock.patch.object(whats_new, "NOTES", many):
            whats_new.start(app, self.data, "9.9.9")
        self.assertIsNone(app.whats_new.since)               # one version: no "since"

    def test_at_most_max_slides(self):
        many = {"2.0": tuple(Slide("", str(i), "x") for i in range(whats_new.MAX_SLIDES + 3))}
        self.assertEqual(len(whats_new.slides_between("1.0", "2.0", many)), whats_new.MAX_SLIDES)


class EveryStart(unittest.TestCase):
    """owner, 2026-12-15 8:09 PM: every start version jumping to 0.9.10 gets the right slides (0.9.8 was never released; an unknown older one counts as before 0.9.5). Against the real NOTES."""

    def heads(self, old, new="0.9.10"):
        return [s.head for s in whats_new.slides_between(old, new)]

    def test_each_start(self):
        new = ["Update check", "Recovery screen", "What's new"]
        page = new + ["File sharing", "Sharing timer"]   # v0.9.9's page also holds 0.9.7's (no page of its own)
        # 8 notable since: the 6 most important by their importance (owner, 2026-12-16), newest version first
        first = ["Update check", "Recovery screen", "File sharing", "Wi-Fi updates", "In-game menu", "Saves battery"]
        expect = {
            "0.8.0": first,
            "0.9.4": first,
            "0.9.5": page,                                              # the first public version
            "0.9.6": page,
            "0.9.7": page,
            "0.9.8": page,                                              # never released
            "0.9.8b": page,                                             # a test build's name
            "v0.9.9": new,
            "0.9.10": [],
            "0.9.11": [],                                               # a downgrade
        }
        for old, heads in expect.items():
            with self.subTest(old=old):
                self.assertEqual(self.heads(old), heads)

    def test_gift_jump_0_9_5_to_0_9_12(self):
        """owner, 2026-12-16 (the gift handhelds run 0.9.5): the 6 most important of 0.9.9-0.9.12, newest version first."""
        self.assertEqual(self.heads("0.9.5", "0.9.12"),
                         ["Time zone", "Game Boy colours", "CPU speed", "Drop folder", "File sharing", "Update check"])

    def test_every_slide_has_an_importance(self):
        for v, slides in whats_new.NOTES.items():
            for s in slides:
                with self.subTest(version=v, head=s.head):
                    self.assertTrue(1 <= s.importance <= 100)

    def test_to_0_9_11(self):
        mine = [s.head for s in whats_new.NOTES["0.9.11"]][:whats_new.MAX_SLIDES]
        self.assertEqual(self.heads("0.9.10", "0.9.11"), mine)                  # one version: its smaller changes too
        older = self.heads("0.9.9", "0.9.11")
        self.assertEqual(older[0], mine[0])                                      # several: the big ones only, newest first
        self.assertIn("Recovery screen", older)
        self.assertNotIn("Video previews", older)

    def test_every_gap_shows_something_and_fits_the_cap(self):
        versions = sorted(whats_new.NOTES, key=whats_new.version_key)
        newest = versions[-1]
        for old in ["0.0.1", *versions[:-1]]:
            with self.subTest(old=old):
                got = whats_new.slides_between(old, newest)
                self.assertTrue(got)
                self.assertLessEqual(len(got), whats_new.MAX_SLIDES)

    def test_from_the_files_a_0_9_5_handheld(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "update"
            d.mkdir()
            (d / "ok-0.9.5").write_text("ok\n")                  # 0.9.5 ran before, no seen file (pre-0.9.10)
            got = whats_new.pending(tmp, "0.9.10")
            self.assertEqual([s.head for s in got], ["Update check", "Recovery screen", "What's new", "File sharing", "Sharing timer"])
            self.assertEqual(whats_new.before(tmp, "0.9.10"), "0.9.5")
            (d / "ok-0.9.6").write_text("ok\n")                  # then updated to 0.9.6 once: the newest older mark wins
            self.assertEqual(whats_new.before(tmp, "0.9.10"), "0.9.6")


class SideBySide(unittest.TestCase):
    """owner, 2026-12-15, updated from 0.9.5 to 0.9.10: File sharing, something else, Sharing timer ("there was an update in between
    the two updates"). Slides about the same thing now sit side by side."""

    SHIPPED_0_9_10 = {      # the 0.9.10 zip's list, with another slide between the two
        "0.9.10": (Slide("", "Update check", "x", rank=1), Slide("", "Recovery screen", "x", rank=1), Slide("", "What's new", "x", rank=1)),
        "0.9.9": (Slide("network", "File sharing", "x", "Controls & Wi-Fi > File sharing", rank=1),
                  Slide("game", "Something else", "x", "This game", rank=1),
                  Slide("network", "Sharing timer", "x", "Controls & Wi-Fi > File sharing", rank=1),
                  Slide("info", "Updates ask first", "x", "System > System Information", rank=3)),
        "0.9.5": (Slide("info", "Wi-Fi updates", "x", "System > System Information", rank=1),
                  Slide("controllers", "In-game menu", "x", "Press MENU in a game", rank=1), Slide("", "Saves battery", "x", rank=1)),
    }

    def test_from_0_9_5(self):
        got = [s.head for s in whats_new.slides_between("0.9.5", "0.9.10", self.SHIPPED_0_9_10)]
        self.assertEqual(got, ["Update check", "Recovery screen", "What's new", "File sharing", "Sharing timer", "Something else"])

    def test_one_version_too(self):
        got = [s.head for s in whats_new.slides_between("0.9.8", "0.9.9", self.SHIPPED_0_9_10)]
        self.assertEqual(got, ["File sharing", "Sharing timer", "Something else", "Updates ask first"])

    def test_same_topic_across_versions(self):
        notes = {"2.0": (Slide("", "Update check", "a", rank=1), Slide("", "Other", "b", rank=1)),
                 "1.9": (Slide("", "Else", "c", rank=1), Slide("", "Update check", "d", rank=1))}
        self.assertEqual([s.line for s in whats_new.slides_between("1.0", "2.0", notes)], ["a", "d", "b", "c"])

    def test_real_notes_never_split_a_topic(self):
        versions = sorted(whats_new.NOTES, key=whats_new.version_key)
        for new in versions:
            for old in ["0.0.1", "0.9.5", "0.9.8", *versions]:
                got = [whats_new.topic(s) for s in whats_new.slides_between(old, new)]
                for t in set(got):
                    at = [i for i, x in enumerate(got) if x == t]
                    with self.subTest(old=old, new=new, topic=t):
                        self.assertEqual(at, list(range(at[0], at[0] + len(at))))


class Buttons(unittest.TestCase):
    def test_next_back_done_and_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = Card([Slide("", "A", "a"), Slide("", "B", "b")], "1.2", tmp)
            self.assertTrue(card.asking)                  # the toast first: See what's new / Skip
            self.assertFalse(card.action("right"))
            self.assertEqual(card.sel, 1)
            self.assertFalse(card.action("left"))
            self.assertFalse(card.action("a"))            # See what's new: the slides
            self.assertFalse(card.asking)
            self.assertFalse(card.action("left"))
            self.assertEqual(card.i, 0)
            self.assertFalse(card.action("a"))
            self.assertEqual(card.i, 1)
            self.assertFalse(card.action("left"))
            self.assertFalse(card.action("x"))        # other buttons: nothing
            self.assertFalse(card.action("right"))
            self.assertTrue(card.action("a"))         # Done on the last
            self.assertEqual((Path(tmp) / "update" / "seen").read_text().strip(), "1.2")
            self.assertTrue(Card([Slide("", "A", "a")] * 3, "1.2", tmp).action("b"))   # B on the toast: skipped
            skip = Card([Slide("", "A", "a")] * 3, "1.2", tmp)
            skip.action("right")
            self.assertTrue(skip.action("a"))             # A on Skip
            rest = Card([Slide("", "A", "a")] * 3, "1.2", tmp)
            rest.action("a")
            self.assertFalse(rest.action("a"))
            self.assertTrue(rest.action("b"))             # B in the slides: skip all the rest

    def test_waits_while_a_menu_is_open(self):
        class App:
            mode, menu, page, entry, loading, pending, scanning = "shelf", None, None, None, None, None, None
        app = App()
        app.whats_new = Card([Slide("", "A", "a")], "1.2")
        self.assertTrue(whats_new.action(app, "b"))
        self.assertIsNone(app.whats_new)
        app.whats_new, app.menu = Card([Slide("", "A", "a")], "1.2"), object()
        self.assertFalse(whats_new.action(app, "a"))
        self.assertIsNotNone(app.whats_new)


class Source(unittest.TestCase):
    def test_json_is_the_source(self):
        import json
        raw = json.loads(whats_new.SOURCE.read_text(encoding="utf-8"))
        versions = [v for v in raw if not v.startswith("_")]
        self.assertEqual(versions, sorted(versions, key=whats_new.version_key, reverse=True), "newest version first")
        for v in versions:
            for i in raw[v]:
                self.assertIn(i.get("rank"), (1, 2, 3), f"{v} {i.get('head')}: rank 1 / 2 / 3")
        self.assertEqual(set(whats_new.NOTES), set(versions))

    def test_unreadable_is_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "w.json").write_text("{nope")
            self.assertEqual(whats_new.load(Path(tmp) / "w.json"), {})
            self.assertEqual(whats_new.load(Path(tmp) / "missing.json"), {})


class Fits(unittest.TestCase):
    """Every slide written in NOTES fits the card on the SP (720x480): the headline on one line, the line on at most two."""

    @classmethod
    def setUpClass(cls):
        pygame.init()
        scale.set_scale(1)
        from cartshelf import art, menu_look
        art._fonts.clear()                       # an earlier test may have quit pygame, leaving dead cached fonts
        menu_look.clear()

    def test_every_slide_fits(self):
        from cartshelf import menu_look as ml
        from cartshelf.art import font
        room = whats_new.text_room()
        for v, slides in whats_new.NOTES.items():
            self.assertTrue(whats_new.version_key(v), v)
            self.assertTrue(slides, v)
            for s in slides:
                self.assertLessEqual(font(whats_new.HEAD).size(s.head)[0], room, f"{v}: headline too long: {s.head!r}")
                self.assertLessEqual(font(whats_new.WHERE).size(s.where)[0], room, f"{v}: 'where' too long: {s.where!r}")
                lines = ml.wrap(s.line, font(whats_new.LINE), room, 3)
                self.assertLessEqual(len(lines), 2, f"{v}: line wraps to {len(lines)} lines: {s.line!r}")
                self.assertEqual(" ".join(lines), s.line, f"{v}: line cut: {s.line!r}")
                if s.icon:
                    self.assertIn(s.icon, ml.ICONS.values(), f"{v}: no icon called {s.icon!r}")

    def test_draws(self):
        class App:
            mode, menu, page, entry, loading, pending, scanning = "home", None, None, None, None, None, None
        app = App()
        c = pygame.Surface((720, 480))
        for slides in whats_new.NOTES.values():
            app.whats_new = Card(slides, "9.9")
            whats_new.draw(c, app)                        # the toast
            app.whats_new.asking = False
            for i in range(len(slides)):
                app.whats_new.i = i
                whats_new.draw(c, app)


if __name__ == "__main__":
    unittest.main()


class AfterStart(unittest.TestCase):
    """self_update.after_start opens the card from the trial note BEFORE mark_ok removes it (the handheld's start)."""

    def test_trial_then_mark_ok(self):
        from unittest import mock
        from cartshelf import __version__, self_update

        class Cfg:
            dry_run = False

        with tempfile.TemporaryDirectory() as tmp:
            Cfg.data_dir = tmp
            (Path(tmp) / "update").mkdir()
            (Path(tmp) / "update" / "trial").write_text(f"{__version__} from 0.0.1\n")
            app = type("A", (), {"cfg": Cfg, "_after": None, "notify": lambda *a, **k: None, "whats_new": None})()
            with mock.patch("cartshelf.config.on_device", return_value=True), \
                    mock.patch("cartshelf.menus.knulli_build", return_value=True), \
                    mock.patch.object(self_update, "refresh_scripts", return_value=[]), \
                    mock.patch("cartshelf.fail_screen.prepare", return_value=None):
                self_update.after_start(app)
            self.assertIsNotNone(app.whats_new)
            self.assertEqual(app.whats_new.version, __version__)
            self.assertFalse((Path(tmp) / "update" / "trial").exists())        # mark_ok ran after
            self.assertTrue((Path(tmp) / "update" / f"ok-{__version__}").exists())


class ReleaseNotes(unittest.TestCase):
    """tools/release_notes.py: the GitHub release pages' "Notable changes" lists make whats_new.json (owner, 2026-12-15)."""

    BODY = """Some intro text.

## Notable changes
- **File sharing**: Copy games from your PC over Wi-Fi. *Controls & Wi-Fi > File sharing*
- **In-game menu** - Change settings without leaving the game. _This game > Update_
* **No where**: Just a line.

### Smaller changes
- **Updates ask first**: Press A on "Download update" to get it. *System > System Information*

## Install
- **Not this**: the install steps are not changes.
"""

    def setUp(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import release_notes
        self.rn = release_notes

    def test_parse(self):
        got = self.rn.parse(self.BODY)
        self.assertEqual([(i["head"], i["rank"]) for i in got],
                         [("File sharing", 1), ("In-game menu", 1), ("No where", 1), ("Updates ask first", 3)])
        self.assertEqual(got[0]["where"], "Controls & Wi-Fi > File sharing")
        self.assertEqual(got[0]["icon"], "network")
        self.assertEqual(got[1]["where"], "This game > Update")
        self.assertEqual(got[1]["icon"], "game")
        self.assertEqual((got[2]["where"], got[2]["icon"]), ("", ""))
        self.assertEqual(got[3]["line"], 'Press A on "Download update" to get it.')
        self.assertEqual(self.rn.parse("No list here.\n- **x**: y"), [])

    def test_importance_from_the_page_and_kept_from_before(self):
        body = ("## Notable changes\n- **Time zone**: Pick your time zone. *System > Advanced > Clock* <!-- importance 70 -->\n"
                "- **Device name**: Name it on Wi-Fi. *Controls & Wi-Fi > Network*\n")
        got = self.rn.parse(body)
        self.assertEqual((got[0]["importance"], got[0]["where"], got[0]["line"]), (70, "System > Advanced > Clock", "Pick your time zone."))
        self.assertNotIn("importance", got[1])
        before = {"0.9.12": [{"head": "Device name", "importance": 45}, {"head": "Time zone", "importance": 10}]}
        built = self.rn.build({"0.9.12": body}, before)["0.9.12"]
        self.assertEqual([i["importance"] for i in built], [70, 45])      # the page wins; else the one it had

    def test_page_text_has_no_scores(self):
        body = "## Notable changes\n- **A**: One. *Look* <!-- importance 70 -->\n- **B**: Two.\n"
        out = self.rn.public_body(body)
        self.assertNotIn("importance", out)
        self.assertEqual(out, "## Notable changes\n- **A**: One. *Look*\n- **B**: Two.\n")
        self.assertEqual([(i["head"], i["line"], i["where"]) for i in self.rn.parse(out)],
                         [(i["head"], i["line"], i["where"]) for i in self.rn.parse(body)])

    def test_show_fails_without_a_score(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "notes.md"
            f.write_text("## Notable changes\n- **A**: One. <!-- importance 70 -->\n- **B**: Two.\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(self.rn.main(["show", str(f)]), 1)
            self.assertIn("FAIL: no <!-- importance N --> on: B", out.getvalue())
            f.write_text("## Notable changes\n- **A**: One. <!-- importance 70 -->\n", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.rn.main(["show", str(f)]), 0)

    def test_build_from_fake_github(self):
        import io
        import json

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        rels = [{"tag_name": "v0.9.7", "body": self.BODY}, {"tag_name": "v0.9.6", "body": "No list."},
                {"tag_name": "v0.9.8", "body": self.BODY, "draft": True}, {"tag_name": "v1.0", "body": self.BODY, "prerelease": True},
                {"tag_name": "windows-v0.9.6", "body": self.BODY}]
        bodies = self.rn.fetch(opener=lambda req, timeout: Resp(json.dumps(rels).encode()))
        self.assertEqual(bodies, {"0.9.7": self.BODY, "0.9.6": "No list."})      # the Windows page never replaces the handheld one
        built = self.rn.build({**bodies, "0.9.10": "## Notable changes\n- **New**: A thing.\n"})
        self.assertEqual([v for v in built if not v.startswith("_")], ["0.9.10", "0.9.7"])     # newest first, no empty ones
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "w.json").write_text(json.dumps(built))
            self.assertEqual([s.head for s in whats_new.load(Path(tmp, "w.json"))["0.9.7"]],
                             ["File sharing", "In-game menu", "No where", "Updates ask first"])
