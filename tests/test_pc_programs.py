"""The user's own programs as plain icons, on the Systems page or in folders (owner's pictures programs-1 / -3, 2026-11-23). Made-up files; nothing is
opened."""
import json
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

from cartshelf import art, folders, launcher, pick, shapes  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.pc import custom, custom_menus  # noqa: E402

ICON = (210, 40, 90)


def icon(path=None, size=(64, 64)):
    s = pygame.Surface(size, pygame.SRCALPHA)
    pygame.draw.rect(s, ICON, s.get_rect().inflate(-8, -8))
    return s


class Base(unittest.TestCase):
    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)   # (the PC profile draws at 1.5x: never left for the next test module)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        pygame.init()
        pygame.display.set_mode((10, 10))
        art.reset_fonts()
        self.base = Path(tmp.name)
        (self.base / "roms/gba").mkdir(parents=True)
        (self.base / "roms/gba/A.gba").write_bytes(b"x")
        self.data = self.base / "data"
        for p in (mock.patch.object(custom, "program_icon", icon), mock.patch("cartshelf.pc.installed_launchers", lambda: set()),
                  mock.patch("cartshelf.pc.sources", lambda *a, **k: []), mock.patch("cartshelf.pc._DATA", [None])):
            p.start()
            self.addCleanup(p.stop)

    def exe(self, name):
        p = self.base / f"{name}.exe"
        p.write_bytes(b"MZ")
        return p

    def add(self, name, where="systems", folder=None):
        key = custom.add_program(self.data, None, self.exe(name))
        if folder:
            fid = next((f["id"] for f in folders.load(self.data)["folders"] if f["name"] == folder), None) or folders.new(self.data, folder)
            folders.add(self.data, fid, key)
        custom.set_where(self.data, key, where)
        return key

    def make(self, profile="pc"):
        from cartshelf.app import App
        cfg = load_config(str(self.base / "roms"), str(self.data), dry_run=True, windowed=True, profile=profile)
        app = App(cfg, headless=True)
        if profile == "pc":
            self.again(app)
        return app

    def again(self, app):
        app.library.update(custom.games(self.data))
        app.build_shelves()

    def ids(self, app):
        return [s.id for s in app.shelves]

    def at(self, app, key):
        app.mode, app.home_i = "home", self.ids(app).index("prog-" + key)
        app.home_cam = float(app.home_i)
        return app.shelves[app.home_i]

    def game(self, app, key):
        return next(g for g in app.library["user-programs"] if g.key == key)


class Saved(Base):
    def shown(self):
        by_key = {g.key: g for gs in custom.games(self.data).values() for g in gs}
        return [g.key for *_, g in custom.page_shelves(self.data, by_key)]

    def test_one_from_before_stays_in_its_folder_and_the_file_is_kept(self):
        key = self.add("Old", "folder", "Apps")
        data = custom.load(self.data)
        del data["shelves"][0]["programs"][0]["where"]
        custom.save(self.data, data)
        before = custom.path_for(self.data).read_bytes()
        self.assertEqual((custom.where_of(self.data, key), self.shown()), ("folder", []))
        self.assertEqual(custom.path_for(self.data).read_bytes(), before)

    def test_the_word_and_the_folders_can_t_get_apart(self):
        key = self.add("X")
        fid = folders.new(self.data, "Apps")
        for word, inside, outside in (("systems", "both", "systems"), ("folder", "folder", "systems"), ("both", "both", "systems"), ("moon", "folder", "systems")):
            data = json.loads(custom.path_for(self.data).read_text(encoding="utf-8"))
            data["shelves"][0]["programs"][0]["where"] = word
            custom.path_for(self.data).write_text(json.dumps(data), encoding="utf-8")
            folders.add(self.data, fid, key)
            self.assertEqual((custom.where_of(self.data, key), bool(self.shown())), (inside, inside != "folder"), word)
            folders.remove(self.data, fid, key)
            self.assertEqual((custom.where_of(self.data, key), self.shown()), (outside, [key]), word)
        folders.add(self.data, fid, key)
        folders.delete(self.data, fid)
        self.assertEqual(self.shown(), [key])
        self.assertEqual(custom.where_of(self.data, "user-programs:p99"), "folder")
        self.assertRaises(ValueError, custom.set_where, self.data, key, "moon")

    def test_the_word_stays_when_something_else_is_changed(self):
        key = self.add("X", "both", "Apps")
        custom.rename_program(self.data, key, "Why")
        custom.set_picture(self.data, key, None)
        self.assertEqual(custom.where_of(self.data, key), "both")


class SystemsPage(Base):
    def test_each_of_the_three(self):
        keys = {w: self.add(w.title(), w, None if w == "systems" else "Apps") for w in ("systems", "folder", "both")}
        app = self.make()
        self.assertEqual([i for i in self.ids(app) if i.startswith("prog-")], ["prog-" + keys["systems"], "prog-" + keys["both"]])
        inside = next(s for s in app.shelves if s.title == "Apps")
        self.assertEqual({g.key for g in inside.games}, {keys["folder"], keys["both"]})
        from cartshelf import add_system
        self.assertEqual(add_system.subtitle(app, self.at(app, keys["both"])), "Program")

    def test_a_opens_it_and_enters_nothing(self):
        key = self.add("X")
        app = self.make()
        self.at(app, key)
        last, here = app.state.last_shelf, app.shelf.id
        app.cfg.dry_run = False
        with mock.patch.object(launcher, "open_uri", return_value=(True, "")) as opened, mock.patch.object(app, "enter_shelf") as enter:
            app.on_action("a")
            app.on_action("a")                                    # (the loading screen is up: once)
        opened.assert_called_once()
        enter.assert_not_called()
        self.assertEqual((app.mode, app.shelf.id, app.state.last_shelf), ("home", here, last))
        self.assertEqual(app.shelves[app.home_i].id, "prog-" + key)          # still the one in view, though Recently Played is new
        self.assertEqual(app.state.recents[0], key)
        self.assertEqual(app.loading["game"].key, key)

    def test_one_that_can_t_be_opened_says_why(self):
        key = self.add("X")
        app = self.make()
        self.at(app, key)
        app.cfg.dry_run = False
        with mock.patch.object(launcher, "open_uri", return_value=(False, "gone")):
            app.on_action("a")
        self.assertEqual(app.loading["error"], "gone")

    def test_it_is_no_shelf(self):
        key = self.add("X")
        app = self.make()
        app.mode = "home"
        app.enter_shelf(self.ids(app).index("prog-" + key))
        self.assertEqual(app.mode, "home")
        app.enter_shelf(self.ids(app).index("gba"))
        for _ in range(len(app.shelves) + 1):
            app.switch_shelf(1)
            self.assertIsNone(app.shelf.program)
        app.mode = "home"
        with mock.patch.object(pick, "choose", wraps=pick.choose) as choose:
            app.random_game()
        self.assertNotIn(key, [g.key for g in choose.call_args.args[0]])

    def test_after_the_folders_in_the_order_added_whatever_the_sort(self):
        keys = [self.add(n) for n in ("Zeta", "Alpha")]
        folders.new(self.data, "Mine")
        app = self.make()
        for sort in ("default", "az", "games", "recent", "year"):
            app.cfg.systems_sort = sort
            app.build_shelves()
            ids = self.ids(app)
            self.assertEqual([i for i in ids if i.startswith("prog-")], ["prog-" + k for k in keys], sort)
            self.assertLess(max(ids.index(i) for i in ids if i.startswith("folder-")), ids.index("prog-" + keys[0]), sort)
            self.assertLess(ids.index("prog-" + keys[1]), ids.index("gba"), sort)

    def test_hidden_removed_and_in_a_locked_kiosk(self):
        key = self.add("X")
        app = self.make()
        app.set_hidden(app.shelves[self.ids(app).index("prog-" + key)].program, True)
        self.assertNotIn("prog-" + key, self.ids(app))
        app.state.set_hidden(key, False)
        app.build_shelves()
        self.assertIn("prog-" + key, self.ids(app))
        with mock.patch.object(type(app.kiosk), "locked", new_callable=mock.PropertyMock, return_value=True):
            app.build_shelves()
            self.assertNotIn("prog-" + key, self.ids(app))
        custom.remove_program(self.data, key)
        self.again(app)
        self.assertNotIn("prog-" + key, self.ids(app))

    def test_its_picture_is_the_icon(self):
        key = self.add("X")
        pic = custom.page_picture(self.data, "prog-" + key, 220)
        self.assertEqual(pic.get_size(), (220, 220))                        # without the icon's see-through edge
        self.assertEqual(pic.get_at((110, 110))[:3], ICON)
        self.assertIsNone(custom.page_picture(self.data, "prog-user-programs:p9", 220))
        self.assertIsNone(custom.page_picture(self.data, "gba", 220))
        app = self.make()
        self.at(app, key)
        app.render()
        self.assertAlmostEqual(app.renderer.consoles.aspect("prog-" + key), 1.0, delta=.02)

    def test_one_without_any_picture_still_stands_there(self):
        with mock.patch.object(custom, "program_icon", lambda p: None):
            key = self.add("X")
            app = self.make()
            self.at(app, key)
            app.render()
            self.assertEqual(self.game(app, key).system.media, "port")

    def test_start_and_the_card_are_the_program_s(self):
        key = self.add("X")
        app = self.make()
        self.at(app, key)
        app.open_menu()
        self.assertEqual(app.menu.items[0].label, "This program")
        page = app.menu.items[0].action()
        self.assertEqual(page.title, "This program")
        labels = [i.label for i in page.items]
        for want in ("Favorite", "Rename", "Change picture", "Show it on", "Hide this program"):
            self.assertIn(want, labels)
        app.menu = None
        from cartshelf import hold_menu
        self.assertEqual([i.label for i in hold_menu.system_menu(app, app.shelves[app.home_i]).items][:2], ["Open", "This program"])

    def test_the_kiosk_s_rows_in_a_folder(self):
        from cartshelf.kiosk import ALLOWED
        self.assertEqual(ALLOWED["This program"], ALLOWED["This game"])


class Pictures(Base):
    def look(self, app, key):
        self.at(app, key)
        app.render()
        pic = app.renderer.consoles._base("prog-" + key)
        return pic.get_at((pic.get_width() // 2, pic.get_height() // 2))[:3]

    def test_a_changed_picture_shows(self):
        key = self.add("X")
        app = self.make()
        self.assertEqual(self.look(app, key), ICON)
        own = self.base / "own.png"
        other = pygame.Surface((90, 90), pygame.SRCALPHA)
        pygame.draw.circle(other, (20, 200, 20), (45, 45), 45)
        pygame.image.save(other, str(own))
        custom.set_picture(self.data, key, own)
        self.again(app)
        self.assertEqual(self.look(app, key), (20, 200, 20))

    def test_a_new_program_with_an_id_used_before_has_its_own(self):
        key = self.add("X")
        app = self.make()
        self.look(app, key)
        custom.remove_program(self.data, key)
        self.again(app)
        with mock.patch.object(custom, "program_icon", lambda p: icon(p) if "X" in str(p) else (lambda s: (s.fill((9, 90, 200)), s)[1])(icon(p))):
            self.assertEqual(self.add("Y"), key)
            self.again(app)
            self.assertEqual(self.look(app, key), (9, 90, 200))


class InAFolder(Base):
    def test_seven_rows_and_what_it_is_called(self):
        from cartshelf import menus
        key = self.add("X", "folder", "Apps")
        app = self.make()
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        g = self.game(app, key)
        self.assertEqual(g.system.name, "Program")
        labels = [i.label for i in menus.this_game(app, g).items]
        self.assertLessEqual(len(labels), 7)
        self.assertIn("Folder", labels)                                 # one inline row (owner's pick A, 2026-11-28)
        self.assertNotIn("Remove from Apps", labels)

    def test_it_is_opened_not_played(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        folders.add(self.data, custom.folders_of(self.data, key)[0][0], "gba:A.gba")
        app.build_shelves()
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        app.fx.items.clear()
        from cartshelf import hold_menu, studio
        for i, g in enumerate(app.shelf.games):
            word = "Open" if g.key == key else "Play"
            app.set_index(i)
            app.cam = float(i)
            seen = []
            real, real_bar = app.renderer._hints, app.renderer._bar_hints
            with mock.patch.object(app.renderer, "_hints", side_effect=lambda c, h, *a, **k: (seen.append(h), real(c, h, *a, **k))[1]),                     mock.patch.object(app.renderer, "_bar_hints", side_effect=lambda c, b, h, *a, **k: (seen.append(h), real_bar(c, b, h, *a, **k))[1]):
                app.render()
            self.assertIn(("A", word), [tuple(x) for h in seen for x in h], g.key)
            self.assertEqual(hold_menu.game_items(app, g)[0].label, word)
        st = studio.Studio(app, self.game(app, key))
        self.assertEqual(studio.help_for(st, "shape"), "Any cart or disc for this program.")


class Plain(Base):
    def test_the_icon_alone_by_default(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        g = self.game(app, key)
        self.assertEqual(g.system.media, "plain")
        surf = app.renderer.art._base(g)
        n = art.base_h("plain")
        self.assertEqual(surf.get_size(), (n, n))
        self.assertEqual(surf.get_at((n // 2, n // 2))[:3], ICON)
        self.assertEqual(surf.get_at((3, n - 4))[:3], ICON)                 # nothing round it, to the edge

    def test_a_cart_shape_stays_a_choice_and_a_real_pick_stays_one(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        for media in ("snes", "port", "disc", "plain"):
            app.theme.cart_games = {key: {"shape": media}}
            app.build_shelves()
            self.assertEqual(self.game(app, key).system.media, media)
        app.theme.cart_games = {}
        app.build_shelves()
        self.assertEqual(self.game(app, key).system.media, "plain")

    def test_only_programs_are_offered_it(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        mine = shapes.choices_for(self.game(app, key).system)
        self.assertEqual(mine[0], ("plain", "Plain icon (default)"))
        self.assertIn(("port", "Deck"), mine)
        for build in ("", "lite"):
            self.assertNotIn("plain", dict(shapes.choices(build)))
        from cartshelf.systems import PC_SYSTEMS
        self.assertNotIn("plain", dict(shapes.choices_for(PC_SYSTEMS[0])))
        from cartshelf.studio import Studio
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        self.assertEqual(Studio(app, self.game(app, key)).options(), ["shape", "reset"])

    def test_its_tile_in_the_grid_is_the_bare_icon(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        from cartshelf import studio
        pic = studio.shape_picture(app.renderer, studio.Studio(app, self.game(app, key)), "plain", 60)
        self.assertEqual(pic.get_size(), (60, 60))
        self.assertEqual(pic.get_at((2, 57))[:3], ICON)

    def test_a_pick_in_the_editor_is_stored_and_taken_back(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        from cartshelf.studio import Studio
        st = Studio(app, self.game(app, key))
        st.set_shape("port")
        self.assertEqual(app.theme.cart_games[key]["shape"], "port")
        self.assertEqual(self.game(app, key).system.media, "port")
        st.set_shape("plain")
        self.assertNotIn("shape", (app.theme.cart_games or {}).get(key, {}))
        self.assertEqual(self.game(app, key).system.media, "plain")

    def test_a_picture_of_the_user_s_is_bare_too(self):
        key = self.add("X", "folder", "Apps")
        own = self.base / "wide.jpg"
        s = pygame.Surface((320, 100))
        s.fill((10, 200, 30))
        pygame.image.save(s, str(own))
        custom.set_picture(self.data, key, own)
        app = self.make()
        path, w, h, _, spec = app.renderer.art._label_args(self.game(app, key))
        self.assertEqual((Path(path), spec), (own, "plain"))
        pic = art.plain_picture(path, w, h)
        self.assertGreater(pic.get_at((w // 2, h - 2)).g, 150)
        self.assertEqual(pic.get_at((w // 2, 2)).a, 0)                      # wide: stands on the bottom edge, nothing above

    def test_a_picture_that_goes_away_is_its_name_on_the_deck(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        g = self.game(app, key)
        Path(g.label).write_bytes(b"no picture")
        app.renderer.art.clear()
        surf = app.renderer.art._base(g)
        self.assertGreater(surf.get_height(), surf.get_width())

    def test_random_leaves_programs_out(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        g = self.game(app, key)
        self.assertEqual(pick.without_programs([g], "pc"), [])
        folders.add(self.data, custom.folders_of(self.data, key)[0][0], "gba:A.gba")
        app.build_shelves()
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.title == "Apps"))
        self.assertEqual(len(app.shelf.games), 2)
        with mock.patch.object(pick, "choose", wraps=pick.choose) as choose:
            app.random_game()
        self.assertEqual([x.key for x in choose.call_args.args[0]], ["gba:A.gba"])
        self.assertEqual(pick.without_programs([g], "lite"), [g])


class Stickers(Base):
    def test_they_sit_on_the_icon_whatever_its_outline(self):
        from cartshelf import sticker_place

        def ball(path=None):
            s = pygame.Surface((256, 256), pygame.SRCALPHA)
            pygame.draw.circle(s, ICON, (128, 128), 126)
            return s
        with mock.patch.object(custom, "program_icon", ball):
            key = self.add("X", "folder", "Apps")
            app = self.make()
            g = self.game(app, key)
            pic = app.renderer.art._base(g)
            sticker_place.clear()
            self.addCleanup(sticker_place.clear)
            w, h = pic.get_size()
            for right in (False, True):
                fx, fy, fr = sticker_place.on_cart(app, g, right=right)
                for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
                    self.assertGreater(pic.get_at((int(fx * w + dx * fr * h * .9), int(fy * h + dy * fr * h * .9))).a, 200, (right, dx, dy))


class Moves(unittest.TestCase):
    def test_it_goes_into_no_slot(self):
        from cartshelf import anim
        self.assertEqual(anim.kind_of("plain"), "box")


class Menus(Base):
    def rows(self, page):
        return [i.label for i in page.items]

    def item(self, page, label):
        return next(i for i in page.items if i.label == label)

    def added(self, *changes):
        app = self.make()
        page = custom_menus.add_program_page(app).load()
        app.menu = page
        with mock.patch.object(app, "open_keyboard", lambda title, value, done, secret=False: done(str(self.exe("Paint")))):
            page.items[0].alt()
        for label, value in changes:
            self.item(page, label).change(value)
        with mock.patch.object(custom_menus, "refresh"):
            self.item(page, "Add it").action()
        return "user-programs:p1"

    def test_the_folder_s_rows_only_when_needed(self):
        app = self.make()
        page = custom_menus.add_program_page(app).load()
        app.menu = page
        self.assertEqual(self.rows(page), ["Choose...", "Name", "Show it on", "Add it"])
        with mock.patch.object(app, "open_keyboard", lambda title, value, done, secret=False: done(str(self.exe("Paint")))):
            page.items[0].alt()
        self.assertEqual(self.rows(page), ["Change...", "Name", "Show it on", "Add it"])
        for word in ("folder", "both"):
            self.item(page, "Show it on").change(word)
            self.assertEqual(self.rows(page)[2:], ["Show it on", "Folder", "New folder's name", "Add it"])
            self.assertEqual(page.items[2].value, word)
        self.item(page, "Show it on").change("systems")
        self.assertEqual(self.rows(page)[2:], ["Show it on", "Add it"])

    def test_adding_one_goes_on_the_systems_page(self):
        key = self.added()
        self.assertEqual((custom.where_of(self.data, key), custom.folders_of(self.data, key)), ("systems", []))

    def test_adding_one_to_both(self):
        key = self.added(("Show it on", "both"), ("New folder's name", "Apps"))
        self.assertEqual(custom.where_of(self.data, key), "both")
        self.assertEqual([n for _, n in custom.folders_of(self.data, key)], ["Apps"])

    def where(self, app, key):
        row = custom_menus.where_item(app, self.game(app, key))
        row.load()
        return row

    def test_to_the_systems_page_asks_and_takes_it_out_of_its_folders(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        self.where(app, key).change("systems")
        self.assertEqual(custom.where_of(self.data, key), "folder")         # asked first
        self.assertIn("Apps", app.menu.paragraph[0])
        with mock.patch.object(custom_menus, "refresh"):
            self.item(app.menu, "Take it out").action()
        self.assertEqual((custom.where_of(self.data, key), custom.folders_of(self.data, key)), ("systems", []))

    def test_both_keeps_the_folders(self):
        key = self.add("X", "folder", "Apps")
        app = self.make()
        self.where(app, key).change("both")
        self.assertEqual(custom.where_of(self.data, key), "both")
        self.assertEqual(len(custom.folders_of(self.data, key)), 1)
        self.assertIn("prog-" + key, self.ids(app))

    def test_into_a_folder_asks_which_and_none_picked_is_still_the_systems_page(self):
        key = self.add("X")
        folders.new(self.data, "Apps")
        app = self.make()
        self.where(app, key).change("folder")
        self.assertEqual(app.menu.title, "Add to folder")
        self.assertEqual(custom.where_of(self.data, key), "systems")
        self.assertIn("prog-" + key, self.ids(app))
        row = self.item(app.menu, "Apps")
        row.change(True)
        self.assertEqual(custom.where_of(self.data, key), "folder")
        self.assertNotIn("prog-" + key, self.ids(app))
        row.change(False)                                                    # out again: it must be somewhere
        self.assertEqual(custom.where_of(self.data, key), "systems")
        self.assertIn("prog-" + key, self.ids(app))


class ElseWhere(Base):
    def test_favourites_know_it(self):
        key = self.add("Paint")
        app = self.make()
        app.state.toggle_favorite(key)
        app.build_shelves()
        self.assertEqual([g.key for g in next(s for s in app.shelves if s.id == "favorites").games], [key])

    def test_the_handheld_never_sees_it(self):
        self.add("X")
        for profile in ("rg34xx-sp", "desktop-dev"):
            self.assertFalse([s for s in self.make(profile).shelves if s.program is not None])


if __name__ == "__main__":
    unittest.main()
