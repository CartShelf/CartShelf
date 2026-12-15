"""Custom launch settings (launch_options.py, owner 2026-12-06; contract launch-settings-spec-2026-12-06.md): the declaration
`<ports>/.cartshelf/<stem>.options.json`, the values file `<stem>.env` (sourced by the port's .sh), and START > This game >
Custom launch settings. Made-up ports and files only."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import launch_options as lo  # noqa: E402
from cartshelf import menus  # noqa: E402

GOOD = {"version": 1,
        "info": "Made-up options for a made-up port.\nRead when it starts.",
        "options": [
            {"key": "QUEST_BUTTONS", "label": "Button layout", "default": "xbox", "info": "Which button is A.",
             "choices": [{"value": "xbox", "label": "Xbox (A at the bottom)"},
                         {"value": "nintendo", "label": "Nintendo (A on the right)"}]},
            {"key": "QUEST_WALK", "label": "D-pad", "default": "run",
             "choices": [{"value": "run", "label": "Run"}, {"value": "walk", "label": "Walk"},
                         {"value": "walk-1.5", "label": "Walk, slower"}]}]}

HOSTILE_VALUES = ["$(reboot)", "`reboot`", "a;reboot", "a b", "a\nQUEST_X=1", "a'b", 'a"b', "a|b", "a&b", "a>b", "$HOME",
                  "", "x" * 33, "a\rb", "a\x00b", "é", "a=b", "a/b", "a\\b", "*", "~"]
HOSTILE_KEYS = ["quest", "1QUEST", "QUEST-X", "QUEST X", "QUEST;X", "$(X)", "Q" * 42, "", "PATH", "IFS", "LD_PRELOAD",
                "LD_LIBRARY_PATH", "HOME", "ESUDO", "GPTOKEYB", "DEVICE_ARCH", "BASH_ENV", "ENV", "LC_ALL", "PS4",
                "QUEST\nX", "QUEST=X"]


def port(roms, script="Quest.sh", title="Quest"):
    return SimpleNamespace(system=SimpleNamespace(id="ports"), path=Path(roms, "ports", script), title=title,
                           key="ports/" + script)


class Base(unittest.TestCase):
    def setUp(self):
        lo._told.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms = Path(tmp.name, "roms")
        self.dir = self.roms / "ports" / ".cartshelf"
        self.dir.mkdir(parents=True)
        (self.roms / "ports" / "Quest.sh").write_bytes(b"#!/bin/sh\n")
        self.game = port(self.roms)
        self.decl_path, self.env_path = self.dir / "Quest.options.json", self.dir / "Quest.env"
        self.app = SimpleNamespace(notify=mock.Mock())

    def declare(self, data):
        self.decl_path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def env(self):
        return self.env_path.read_bytes()


class Files(Base):
    def test_next_to_the_launcher(self):
        self.assertEqual(lo.files(self.game), (self.decl_path, self.env_path))

    def test_not_a_port_has_none(self):
        for g in (SimpleNamespace(system=SimpleNamespace(id="gba"), path=Path(self.roms, "gba", "Quest.sh")),
                  SimpleNamespace(system=SimpleNamespace(id="steam"), path=Path("C:/Steam/Quest.exe")),
                  SimpleNamespace(system=SimpleNamespace(id="ports"), path=Path(self.roms, "ports", "Quest.squashfs")),
                  SimpleNamespace(system=SimpleNamespace(id="ports"), path=Path(self.roms, "ports", ".sh")),
                  SimpleNamespace(path=Path("x.sh"))):
            self.assertIsNone(lo.files(g), g)
            self.assertIsNone(lo.declaration(g))


class Declaration(Base):
    def test_good_one(self):
        self.declare(GOOD)
        d = lo.declaration(self.game)
        self.assertEqual(d.keys(), ("QUEST_BUTTONS", "QUEST_WALK"))
        self.assertEqual(d.info, "Made-up options for a made-up port. Read when it starts.")   # a paragraph: no newline
        self.assertEqual(d.options[0].choices, (("xbox", "Xbox (A at the bottom)"), ("nintendo", "Nintendo (A on the right)")))
        self.assertEqual(d.options[1].info, "")

    def test_missing_is_none_and_quiet(self):
        with self.assertNoLogs(lo.log, "WARNING"):
            self.assertIsNone(lo.declaration(self.game))

    def bad(self):
        out = []

        def put(path, value):
            d = copy.deepcopy(GOOD)
            node = d
            for k in path[:-1]:
                node = node[k]
            if value is KeyError:
                del node[path[-1]]
            else:
                node[path[-1]] = value
            out.append((path, d))
        put(("version",), 2)
        put(("version",), True)
        put(("version",), "1")
        put(("version",), KeyError)
        put(("options",), [])
        put(("options",), {"a": 1})
        put(("options",), KeyError)
        put(("options",), [dict(GOOD["options"][0], key=f"QUEST_{i}") for i in range(17)])
        put(("options", 0, "choices"), [{"value": f"v{i}", "label": "X"} for i in range(13)])
        put(("options", 1, "key"), "QUEST_BUTTONS")                      # twice
        put(("options", 0, "default"), "sega")
        put(("options", 0, "default"), KeyError)
        put(("options", 0, "choices"), [{"value": "xbox", "label": "X"}])
        put(("options", 0, "choices", 1, "value"), "xbox")              # twice
        put(("options", 0, "choices", 1, "label"), "")
        put(("options", 0, "choices", 1, "label"), 5)
        put(("options", 0, "choices", 1), "nintendo")
        put(("options", 0, "label"), KeyError)
        put(("options", 0, "label"), "   \n ")
        put(("options", 0, "info"), ["a"])
        put(("info",), {"text": "x"})
        put(("options", 0), "QUEST_BUTTONS")
        for key in HOSTILE_KEYS:
            put(("options", 0, "key"), key)
        for value in HOSTILE_VALUES:
            put(("options", 0, "choices", 1, "value"), value)
        return out

    def test_bad_ones_are_none_logged_once_never_raise(self):
        for path, data in self.bad():
            with self.subTest(path=path, value=repr(data)[:80]):
                lo._told.clear()
                self.declare(data)
                with self.assertLogs(lo.log, "WARNING") as got:
                    self.assertIsNone(lo.declaration(self.game))
                    self.assertIsNone(lo.declaration(self.game))         # again: not logged twice
                self.assertEqual(len(got.output), 1, got.output)
                self.assertIsNone(lo.game_row(self.app, self.game))

    def test_broken_files(self):
        for raw in ("", "{", "[]", "null", "1", '{"version": 1, "options": [', "\x00\xff", "[" * 5000 + "]" * 5000):
            with self.subTest(raw=raw[:20]):
                lo._told.clear()
                self.decl_path.write_bytes(raw.encode("latin-1"))
                with self.assertLogs(lo.log, "WARNING"):
                    self.assertIsNone(lo.declaration(self.game))

    def test_too_big_or_a_folder(self):
        self.decl_path.write_bytes(b" " * (lo.MAX_BYTES + 1))
        with self.assertLogs(lo.log, "WARNING"):
            self.assertIsNone(lo.declaration(self.game))
        self.decl_path.unlink()
        self.decl_path.mkdir()
        lo._told.clear()
        with self.assertLogs(lo.log, "WARNING"):
            self.assertIsNone(lo.declaration(self.game))

    def test_long_words_are_cut_and_unknown_fields_ignored(self):
        d = copy.deepcopy(GOOD)
        d["options"][0]["label"] = "L" * 200
        d["info"] = "I " * 1000
        d["future"] = {"x": 1}
        d["options"][0]["future"] = 2
        self.declare(d)
        got = lo.declaration(self.game)
        self.assertEqual(len(got.options[0].label), lo.LABEL_CHARS)
        self.assertLessEqual(len(got.info), lo.INFO_CHARS)

    def test_sixteen_options_and_twelve_choices_are_fine(self):
        """The manager's limits (2026-12-06, for StS2's 13 rows and 11-step sliders)."""
        d = {"version": 1, "options": [{"key": f"QUEST_{i}", "label": f"Option {i}", "default": "v0",
                                        "choices": [{"value": f"v{j}", "label": f"V{j}"} for j in range(12)]}
                                       for i in range(16)]}
        self.declare(d)
        got = lo.declaration(self.game)
        self.assertEqual((len(got.options), len(got.options[0].choices)), (16, 12))


class Values(Base):
    def setUp(self):
        super().setUp()
        self.declare(GOOD)
        self.decl = lo.declaration(self.game)

    def test_defaults_without_a_file(self):
        self.assertEqual(lo.read_values(self.decl, self.env_path), {"QUEST_BUTTONS": "xbox", "QUEST_WALK": "run"})

    def test_round_trip(self):
        lo.write_values(self.decl, self.env_path, {"QUEST_BUTTONS": "nintendo", "QUEST_WALK": "walk-1.5"})
        self.assertEqual(self.env(), b"QUEST_BUTTONS=nintendo\nQUEST_WALK=walk-1.5\n")
        self.assertEqual(lo.read_values(self.decl, self.env_path), {"QUEST_BUTTONS": "nintendo", "QUEST_WALK": "walk-1.5"})

    def test_every_option_written_default_where_unchanged(self):
        self.assertTrue(lo.set_value(self.game, "QUEST_WALK", "walk"))
        self.assertEqual(self.env(), b"QUEST_BUTTONS=xbox\nQUEST_WALK=walk\n")
        self.assertNotIn(b"\r", self.env())

    def test_hostile_file_lines_are_defaults(self):
        self.env_path.write_bytes(b"QUEST_BUTTONS=$(reboot)\nQUEST_WALK=walk;reboot\nPATH=/tmp\nQUEST_BUTTONS =nintendo\n"
                                  b"export QUEST_WALK=walk\nQUEST_WALK='walk'\nLD_PRELOAD=x.so\n\xff\xfe")
        self.assertEqual(lo.read_values(self.decl, self.env_path), {"QUEST_BUTTONS": "xbox", "QUEST_WALK": "run"})

    def test_good_lines_kept_among_bad_and_crlf(self):
        self.env_path.write_bytes(b"# a comment\r\nQUEST_WALK=walk\r\nJUNK\r\nQUEST_BUTTONS=sega\r\n")
        self.assertEqual(lo.read_values(self.decl, self.env_path), {"QUEST_BUTTONS": "xbox", "QUEST_WALK": "walk"})

    def test_a_folder_or_huge_values_file_is_defaults(self):
        self.env_path.write_bytes(b"QUEST_WALK=walk\n" * 10000)
        self.assertEqual(lo.read_values(self.decl, self.env_path)["QUEST_WALK"], "run")

    def test_hostile_values_never_written(self):
        lo.write_values(self.decl, self.env_path, {"QUEST_WALK": "walk"})
        before = self.env()
        for value in HOSTILE_VALUES + ["sega", "Walk", None, 1]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    lo.write_values(self.decl, self.env_path, {"QUEST_WALK": value})
                with self.assertRaises(ValueError):
                    lo.set_value(self.game, "QUEST_WALK", value)
                self.assertEqual(self.env(), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["Quest.env", "Quest.options.json"])

    def test_hostile_keys_never_written(self):
        lo.write_values(self.decl, self.env_path, {})
        before = self.env()
        for key in HOSTILE_KEYS + ["QUEST_OTHER"]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    lo.write_values(self.decl, self.env_path, {key: "walk"})
                self.assertFalse(lo.set_value(self.game, key, "walk"))
                self.assertEqual(self.env(), before)

    def test_a_tampered_declaration_in_memory_is_still_refused(self):
        """Belt and braces: render checks the patterns itself, not only parse."""
        bad = lo.Declaration("", (lo.Option("PATH", "Path", "x", "", (("x", "X"), ("y", "Y"))),))
        with self.assertRaises(ValueError):
            lo.render(bad, {})
        bad = lo.Declaration("", (lo.Option("QUEST_A", "A", "$(x)", "", (("$(x)", "X"), ("y", "Y"))),))
        with self.assertRaises(ValueError):
            lo.render(bad, {})

    def test_atomic_write_old_file_stays_on_failure(self):
        lo.write_values(self.decl, self.env_path, {"QUEST_WALK": "walk"})
        before = self.env()
        with mock.patch.object(lo.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                lo.write_values(self.decl, self.env_path, {"QUEST_WALK": "run"})
        self.assertEqual(self.env(), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["Quest.env", "Quest.options.json"])  # no tmp left

    def test_atomic_write_goes_through_a_temporary_file_in_the_same_folder(self):
        seen = []
        real = os.replace

        def spy(src, dst):
            seen.append((Path(src), Path(dst), Path(src).read_bytes()))
            self.assertFalse(Path(dst).exists() and Path(dst).read_bytes() == Path(src).read_bytes())
            real(src, dst)
        with mock.patch.object(lo.os, "replace", spy):
            lo.write_values(self.decl, self.env_path, {"QUEST_BUTTONS": "nintendo"})
        (src, dst, data), = seen
        self.assertEqual((src.parent, dst), (self.dir, self.env_path))
        self.assertTrue(src.name.endswith(".tmp"))
        self.assertEqual(data, b"QUEST_BUTTONS=nintendo\nQUEST_WALK=run\n")
        self.assertFalse(src.exists())

    def test_a_seeded_file_shows_its_values_and_a_bad_line_waits_for_the_next_write(self):
        """A port's install may seed the .env once from its old settings (manager, 2026-12-06): its valid values show, not the
        defaults; an invalid one shows the default and its line stays until a change writes the file again."""
        seeded = b"QUEST_WALK=walk-1.5\nQUEST_BUTTONS=gamecube\nQUEST_OLD=1\n"
        self.env_path.write_bytes(seeded)
        page = lo.page(self.app, self.game).load()
        self.assertEqual([i.shown() for i in page.items], ["Xbox (A at the bottom)", "Walk, slower"])
        self.assertEqual(self.env(), seeded)                                # opening wrote nothing
        page.items[0].cycle(1)
        self.assertEqual(self.env(), b"QUEST_BUTTONS=nintendo\nQUEST_WALK=walk-1.5\n")   # kept, put right, old key gone

    def test_written_only_when_the_value_changes(self):
        self.assertTrue(lo.set_value(self.game, "QUEST_WALK", "walk"))
        with mock.patch.object(lo, "write_values") as w:
            self.assertFalse(lo.set_value(self.game, "QUEST_WALK", "walk"))
        w.assert_not_called()

    def test_no_declaration_nothing_written(self):
        self.decl_path.unlink()
        self.assertFalse(lo.set_value(self.game, "QUEST_WALK", "walk"))
        self.assertFalse(self.env_path.exists())

    def test_the_shell_reads_what_was_written(self):
        """The port side's two lines, run by a real sh where there is one: the values arrive, nothing else runs."""
        import shutil
        import subprocess
        sh = shutil.which("sh")
        if sh is None:
            self.skipTest("no POSIX sh here")
        lo.write_values(self.decl, self.env_path, {"QUEST_BUTTONS": "nintendo", "QUEST_WALK": "walk-1.5"})
        out = subprocess.run([sh, "-c", '[ -f "$1" ] && . "$1"; echo "$QUEST_BUTTONS/$QUEST_WALK"', "sh", str(self.env_path)],
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(out.stdout.strip(), "nintendo/walk-1.5")


class Page(Base):
    def setUp(self):
        super().setUp()
        self.declare(GOOD)

    def test_row_and_rows(self):
        row = lo.game_row(self.app, self.game)
        self.assertEqual((row.label, row.kind), ("Custom launch settings", "submenu"))
        page = row.action().load()
        self.assertEqual(page.title, "Custom launch settings")
        self.assertEqual([(i.label, i.kind) for i in page.items], [("Button layout", "choice"), ("D-pad", "choice")])
        self.assertEqual(page.paragraph, ("Made-up options for a made-up port. Read when it starts.",))
        self.assertEqual([i.help for i in page.items], ["Which button is A.", ""])
        self.assertEqual([i.shown() for i in page.items], ["Xbox (A at the bottom)", "Run"])
        self.assertTrue(all(menus.choosable(i) for i in page.items))          # the info words are no rows of their own

    def test_left_right_cycles_and_saves_at_once(self):
        page = lo.page(self.app, self.game).load()
        walk = page.items[1]
        walk.cycle(1)
        self.assertEqual(self.env(), b"QUEST_BUTTONS=xbox\nQUEST_WALK=walk\n")
        walk.cycle(1)
        self.assertEqual(self.env(), b"QUEST_BUTTONS=xbox\nQUEST_WALK=walk-1.5\n")
        walk.cycle(1)                                                        # round the end
        self.assertEqual(self.env(), b"QUEST_BUTTONS=xbox\nQUEST_WALK=run\n")
        walk.cycle(-1)
        self.assertEqual(self.env(), b"QUEST_BUTTONS=xbox\nQUEST_WALK=walk-1.5\n")
        again = lo.page(self.app, self.game).load()                          # opened again: what was saved
        self.assertEqual([i.shown() for i in again.items], ["Xbox (A at the bottom)", "Walk, slower"])

    def test_a_failed_save_says_so_and_never_raises(self):
        page = lo.page(self.app, self.game).load()
        with mock.patch.object(lo.os, "replace", side_effect=OSError("read-only")):
            page.items[0].cycle(1)
        self.app.notify.assert_called_once()
        self.assertFalse(self.env_path.exists())

    def test_declaration_gone_since_this_game_opened(self):
        build = lo.game_row(self.app, self.game).action
        self.decl_path.unlink()
        page = build()
        self.assertEqual(page.items, [])
        self.assertTrue(page.paragraph)

    def test_many_options_are_one_page(self):
        """StS2's 13 rows: one page that scrolls like other long pages (manager, 2026-12-06), no More."""
        self.declare(many(13))
        page = lo.page(self.app, self.game)
        self.assertEqual([i.label for i in page.items], [f"Option {i}" for i in range(13)])
        self.assertEqual(page.paragraph, ("Many options.",))


def many(n):
    return {"version": 1, "info": "Many options.",
            "options": [{"key": f"QUEST_{i}", "label": f"Option {i}", "default": "v0", "info": f"Row {i}.",
                         "choices": [{"value": f"v{j}", "label": f"Step {j}"} for j in range(11)]} for i in range(n)]}


class ThisGame(unittest.TestCase):
    """The real (headless) App: the row only for a port with a good declaration, in the Emulator row's place; 7 rows at most."""

    def make(self, profile, device, declare=True, achievements=True):
        import shutil
        import pygame
        from cartshelf import ra_menus, port_menus
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(pygame.quit)
        for sid, n in (("gba", "Amber.gba"), ("ports", "Quest.sh"), ("ports", "Other.sh")):
            (tmp / "roms" / sid).mkdir(parents=True, exist_ok=True)
            (tmp / "roms" / sid / n).write_bytes(b"x")
        if declare:
            (tmp / "roms" / "ports" / ".cartshelf").mkdir()
            (tmp / "roms" / "ports" / ".cartshelf" / "Quest.options.json").write_text(json.dumps(GOOD), encoding="utf-8")
        ach = (lambda app, game: menus.Item("Achievements   15 / 40", "submenu", action=lambda: None)) if achievements else \
            (lambda app, game: None)
        for p in (mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": profile}), mock.patch.object(menus, "on_device", return_value=device),
                  mock.patch("cartshelf.pc.sources", lambda *a: []), mock.patch("cartshelf.pc.esde_install", return_value=None),
                  mock.patch.object(ra_menus, "game_row", ach), mock.patch.object(port_menus, "game_row", lambda app, game: None)):
            p.start()
            self.addCleanup(p.stop)
        return App(load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True, scale=1), headless=True)

    def game_rows(self, app, sid, title):
        game = next(g for g in app.library[sid] if g.title == title)
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        return [i.label for i in menus.this_game(app, game).items]

    def test_handheld_port_with_a_declaration(self):
        app = self.make("rg34xx-sp", True)
        got = self.game_rows(app, "ports", "Quest")
        self.assertIn(lo.TITLE, got)
        self.assertLessEqual(len(got), menus.THIS_GAME_ROWS, got)
        self.assertNotIn("Emulator", got)
        self.assertEqual(got[got.index("Info") + 1:got.index(lo.TITLE)], ["While playing"])
        self.assertFalse([r for r in got if r.endswith("cart shape")], got)          # the page was full: the shape row gave way

    def test_shape_row_stays_when_there_is_room(self):
        app = self.make("rg34xx-sp", True, achievements=False)
        got = self.game_rows(app, "ports", "Quest")
        self.assertIn(lo.TITLE, got)
        self.assertTrue([r for r in got if r.endswith("cart shape")], got)
        self.assertLessEqual(len(got), menus.THIS_GAME_ROWS, got)

    def test_absent_without_a_declaration_or_for_another_port(self):
        app = self.make("rg34xx-sp", True)
        self.assertNotIn(lo.TITLE, self.game_rows(app, "ports", "Other"))
        app = self.make("rg34xx-sp", True, declare=False)
        got = self.game_rows(app, "ports", "Quest")
        self.assertNotIn(lo.TITLE, got)
        self.assertTrue([r for r in got if r.endswith("cart shape")], got)           # as it was

    def test_absent_for_non_ports_on_every_build(self):
        for profile, device in (("rg34xx-sp", True), ("pc", False), ("desktop-dev", False)):
            with self.subTest(profile=profile):
                app = self.make(profile, device)
                self.assertNotIn(lo.TITLE, self.game_rows(app, "gba", "Amber"))
                for game in (g for games in app.library.values() for g in games):
                    if game.system.id != "ports":
                        self.assertIsNone(lo.game_row(app, game), game.title)

    def test_pc_build_has_no_ports_at_all(self):
        app = self.make("pc", False)
        self.assertFalse(app.library.get("ports"), "ports are handheld-only (systems.HANDHELD_ONLY)")

    def test_the_page_is_walked_like_every_other(self):
        app = self.make("rg34xx-sp", True)
        game = next(g for g in app.library["ports"] if g.title == "Quest")
        page = next(i for i in menus.this_game(app, game).items if i.label == lo.TITLE).action().load()
        self.assertEqual([i.label for i in page.items], ["Button layout", "D-pad"])

    def test_thirteen_rows_scroll_on_the_real_screen(self):
        """Drawn by menu_look like every page: the chosen row is always on screen, the page scrolls to it and back."""
        from cartshelf import menu_look
        app = self.make("rg34xx-sp", True)
        game = next(g for g in app.library["ports"] if g.title == "Quest")
        lo.files(game)[0].write_text(json.dumps(many(13)), encoding="utf-8")
        page = next(i for i in menus.this_game(app, game).items if i.label == lo.TITLE).action().load()
        self.assertEqual(len(page.items), 13)
        menu_look.draw_rows(app.canvas, page)
        self.assertEqual(page.top, 0)
        page.sel = 12
        menu_look.draw_rows(app.canvas, page)
        self.assertGreater(page.top, 0)
        self.assertLessEqual(page.top, 12)
        shown = page.sel - page.top
        self.assertLess(shown, menu_look.ROWS)
        page.sel = 0
        menu_look.draw_rows(app.canvas, page)
        self.assertEqual(page.top, 0)


if __name__ == "__main__":
    unittest.main()
