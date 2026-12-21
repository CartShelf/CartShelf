"""Any cart shape for Ports / Steam / Epic / Minecraft / the user's own programs (owner picked "A", carts and
discs, 2026-11-22; shapes.py + the Cart Editor's "Cart shape" grid)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, shapes  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def picture(path, size, colour=(200, 60, 60)):
    s = pygame.Surface(size)
    s.fill(colour)
    pygame.image.save(s, str(path))


class CartShapeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms = base / "roms"
        for sid, names in (("ports", ("Free Doom.sh", "Open Racer.sh")), ("nes", ("A.nes",))):
            (self.roms / sid).mkdir(parents=True)
            for n in names:
                (self.roms / sid / n).write_text("#!/bin/sh\n", encoding="utf-8")
        self.data = base / "data"
        self.app = self.make()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def make(self):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True), headless=True)
        app.cfg.animations = False
        return app

    def open_editor(self, sid, i=0):
        if os.environ.get("CARTSHELF_REAL_SIZES"):
            self.app.theme.bar_mode = "carts"                                  # (the Shuffle page has a row more with it Off: test_shuffle_bars)
        app = self.app
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.set_index(i)
        app.open_studio()
        st = app.studio
        self.assertIsNotNone(st)
        return st

    def test_choices_carts_and_discs_with_the_deck_first(self):
        media = [m for m, _ in shapes.choices()]
        self.assertEqual(media[0], "port")
        for m in ("snes", "nes", "n64", "gba", "nds", "disc", "cd", "umd", "floppy", "hucard"):
            self.assertIn(m, media)
        self.assertEqual(set(media), {m for m in art.MEDIA if not m.endswith("case")
                                      and m not in shapes.NOT_OFFERED})   # every cart + disc, once (not Moonlight's)
        with mock.patch.dict(art.MEDIA, {"newcart": art.MEDIA["nds"], "newcase": art.MEDIA["nds"]}):
            self.assertIn(("newcart", "Newcart"), shapes.choices())   # a shape added later joins on its own
            self.assertNotIn("newcase", dict(shapes.choices()))       # ... but never a game case (owner)
        names = dict(shapes.choices())
        for m in set(art.MEDIA) & {"dvd", "gcdisc", "switchcard"}:   # the PC build's
            self.assertNotEqual(names[m], m.title(), m)                                     # have real names

    def test_the_arcade_board_is_offered(self):
        # 2026-11-30: offered since the arcade shelves came (fbneo / mame); it waited in NOT_OFFERED before
        self.assertNotIn("pcb", shapes.NOT_OFFERED)
        self.assertIn(("pcb", "Arcade board"), shapes.choices())
        self.assertIn("pcb", [m for m, _ in shapes.choices("lite")])          # the handheld plays them too: on its grid
        st = self.open_editor("ports")
        game = st.game
        st.page = "shape"
        st.shape_sel = [m for m, _ in st.shape_choices()].index("pcb")
        self.app.render()
        st.action("a")
        self.assertEqual(game.system.media, "pcb")
        self.app.render()

    def test_only_ports_and_pc_shelves_get_the_tile(self):
        self.assertIn("shape", self.open_editor("ports").options())
        self.app.close_studio()
        self.assertNotIn("shape", self.open_editor("nes").options())
        for sid in ("steam", "epic", "minecraft", "user-u1"):
            self.assertTrue(shapes.flexible(sid))
        self.assertFalse(shapes.flexible("snes"))

    def test_a_for_this_game_y_for_the_shelf_saved_and_back_to_deck(self):
        st = self.open_editor("ports")
        game = st.game
        st.page = "shape"
        st.shape_sel = [m for m, _ in st.shape_choices()].index("snes")
        st.action("a")
        self.assertEqual(game.system.media, "snes")
        self.assertEqual(game.system.id, "ports")                # same system for launching
        other = next(g for g in self.app.library["ports"] if g is not game)
        self.assertEqual(other.system.media, "port")              # the rest stay Deck
        self.assertIn("shell", st.options())                      # a cart now: shell colour + finish
        st.shape_sel = [m for m, _ in st.shape_choices()].index("disc")
        st.action("y")                                            # the whole shelf: asks first
        self.assertEqual(st.page, "shelf_shape")
        self.assertEqual({g.system.media for g in self.app.library["ports"]}, {"snes", "port"})
        st.action("a")                                            # Change all
        self.assertEqual({g.system.media for g in self.app.library["ports"]}, {"disc"})
        saved = Theme.load(self.data / "theme.json")
        self.assertEqual(saved.cart_systems["ports"]["shape"], "disc")
        self.assertNotIn("shape", saved.cart_games.get(game.key, {}))   # it follows its shelf now
        self.assertNotIn("shell", st.options())                   # a disc has no shell colour
        self.app.render()
        st.shape_sel = 0
        st.action("y")                                            # Deck again: nothing stored
        st.action("a")
        self.assertEqual({g.system.media for g in self.app.library["ports"]}, {"port"})
        self.assertNotIn("ports", Theme.load(self.data / "theme.json").cart_systems)

    def test_a_game_matching_its_shelf_stores_nothing_and_the_game_wins_over_the_shelf(self):
        st = self.open_editor("ports")
        st.set_shelf_shape("n64", change_own=True)
        st.set_shape("n64")
        self.assertNotIn("shape", self.app.theme.cart_games.get(st.game.key, {}))
        st.set_shape("gba")
        self.assertEqual(st.game.system.media, "gba")
        self.assertEqual({g.system.media for g in self.app.library["ports"] if g is not st.game}, {"n64"})

    def test_only_the_games_that_follow_the_shelf(self):
        st = self.open_editor("ports")
        game = st.game
        other = next(g for g in self.app.library["ports"] if g is not game)
        self.assertEqual([w for w, _ in st.shelf_choices()], ["all", "cancel"])        # nothing of its own yet
        st.set_shape("gba")
        st._set(bottom="nes")
        st.page = "shape"
        st.shape_sel = [m for m, _ in st.shape_choices()].index("snes")
        st.action("y")
        self.assertEqual([t for _, t in st.shelf_choices()],
                         ["Change all 2", "Only the 1 that follows the shelf", "Cancel"])
        self.app.render()
        for back in (("b",), ("up", "a")):                                           # Back and Cancel change nothing
            before = (dict(self.app.theme.cart_systems or {}), dict(self.app.theme.cart_games))
            for a in back:
                st.action(a)
            self.assertEqual(st.page, "shape")
            self.assertEqual((dict(self.app.theme.cart_systems or {}), dict(self.app.theme.cart_games)), before)
            st.action("y")
        st.action("down")
        st.action("a")
        self.assertEqual((game.system.media, other.system.media), ("gba", "snes"))     # its own shape stays
        st.action("y")
        st.action("a")                                                               # Change all
        self.assertEqual((game.system.media, other.system.media), ("snes", "snes"))
        self.assertEqual(Theme.load(self.data / "theme.json").cart_games[game.key], {"bottom": "nes"})   # only the shape
        self.app.state.hidden.append(other.key)                                       # hidden games aren't counted
        self.assertEqual(st.shelf_choices()[0][1], "Change all 1")

    def test_start_menu_row_only_on_a_shelf_that_can_change(self):
        from cartshelf import menus
        app = self.app
        app.cfg.all_games_shelf = True
        app.build_shelves()

        def rows(sid):
            app.close_studio()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index(sid))
            app.set_index(next(i for i, g in enumerate(app.shelf.games) if sid != "all" or g.system.id == "ports"))
            return menus.this_game(app, app.game).items
        self.assertFalse([i for i in rows("nes") if "cart shape" in i.label])
        self.assertFalse([i for i in rows("all") if "cart shape" in i.label])         # mixed: not offered
        items = rows("ports")
        row = next(i for i in items if i.label.endswith("cart shape"))
        self.assertLessEqual(len(items), 7)
        with mock.patch.object(app.kiosk, "allows", return_value=False):
            self.assertEqual(menus.shelf_shape_items(app, app.game), [])
        row.action()
        st = app.studio
        self.assertEqual((st.page, st.shelf_only), ("shape", True))
        app.render()
        st.shape_sel = [m for m, _ in st.shape_choices()].index("disc")
        app.on_action("a")                                                           # A: the shelf here, asks first
        self.assertEqual(st.page, "shelf_shape")
        app.render()
        app.on_action("a")
        self.assertEqual({g.system.media for g in app.library["ports"]}, {"disc"})
        app.on_action("b")                                                           # back to the shelf
        self.assertIsNone(app.studio)

    def test_y_is_hidden_on_mixed_shelves_and_a_stays(self):
        from cartshelf import folders, studio
        app = self.app
        app.cfg.all_games_shelf = True
        game, other = app.library["ports"]
        app.state.favorites.append(game.key)
        app.state.recents.append(game.key)
        app.cfg.new_games_shelf = True
        app.state.new_games.append(game.key)
        from cartshelf.app import Shelf
        app.search_shelf = Shelf("search", "Search", [game], (90, 150, 200))
        fid = folders.new(app.cfg.data_dir, "Mine", None, [game.key])
        app.build_shelves()
        for sid in ("all", "favorites", "recents", "new", "search", folders.shelf_id(fid), "ports"):
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index(sid))
            app.set_index([g.key for g in app.shelf.games].index(game.key))
            app.open_studio()
            st = app.studio
            st.page, home = "shape", sid == "ports"
            with mock.patch.object(studio.ml, "hints", wraps=studio.ml.hints) as hints:
                app.render()
            keys = [k for call in hints.call_args_list for k, _ in call.args[1]]
            self.assertIn("A", keys, sid)
            self.assertEqual("Y" in keys, home, sid)
            st.page = "list"
            self.assertEqual("whole shelf" in studio.help_for(st, "shape"), home, sid)
            st.page = "shape"
            app.on_action("y")
            self.assertEqual(st.page, "shelf_shape" if home else "shape", sid)
            st.page = "shape"
            media = "snes" if game.system.media != "snes" else "gba"
            st.shape_sel = [m for m, _ in st.shape_choices()].index(media)
            app.on_action("a")                                    # A: this game, everywhere
            self.assertEqual((game.system.media, other.system.media), (media, "port"), sid)
            app.close_studio()

    # -- games with a picture of the whole cart (owner's SP bug, 2026-11-23: the Ports picker "doesn't seem to work")

    def cart_photos(self, box_art=False):
        """Deck-style whole-cart pictures (see-through, 600 x 900: the older port cart maker), cover red."""
        self.data = self.data.with_name("data3" + str(box_art))   # (no saved library from before)
        for n in ("Free Doom", "Open Racer"):
            p = self.data / "cartphotos" / "ports" / f"{n}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            s = pygame.Surface((600, 900), pygame.SRCALPHA)
            pygame.draw.rect(s, (40, 40, 48, 255), (10, 10, 580, 880), border_radius=40)
            pygame.draw.rect(s, (200, 60, 60, 255), (62, 84, 476, 700))
            pygame.image.save(s, str(p))
            if box_art:
                (self.data / "boxart" / "ports").mkdir(parents=True, exist_ok=True)
                picture(self.data / "boxart" / "ports" / f"{n}.png", (600, 900), (60, 60, 200))
        self.app = self.make()

    def drawn(self, game):
        return pygame.image.tobytes(self.app.renderer.art._base(game), "RGBA")

    def test_a_game_with_a_whole_cart_picture_really_changes_shape(self):
        for box_art, kind in ((False, "cover"), (True, "art")):
            self.cart_photos(box_art)
            st = self.open_editor("ports")
            game, theme = st.game, self.app.theme
            own = self.drawn(game)
            self.assertEqual(art.label_choice(theme, game)[0], "cart")               # the Deck: its picture, as before
            for media in ("snes", "disc", "gba", "nes"):
                st.set_shape(media)
                self.assertEqual(art.label_choice(theme, game)[0], kind, media)
                got = self.app.renderer.art._base(game)
                # drawn as that shape: exactly our cart with this label
                path = art.label_choice(theme, game)[1]
                lw, lh = art.label_size(media)
                label = art.image_label(path, lw, lh, "ports", art.fit_spec(game, kind, path, media))
                want = art.render_media(media, label, game.title, game.system.short,
                                        shell=self.app.renderer.art._shell(game, label))
                self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(want, "RGBA"), (media, kind))
                colour = label.get_at((lw // 2, lh // 2))[:3]
                self.assertGreater(colour[0] if kind == "cover" else colour[2], 150, (media, colour))
                self.app.render()
            st.set_shape("port")
            self.assertEqual(self.drawn(game), own)                                  # back on its own shape
            self.app.close_studio()

    def extra_art(self, name, kinds):
        """shapes/ports/<game>/: the Scrape Helper's hero (blue) and logo (yellow) ..."""
        d = self.data / "shapes" / "ports" / name
        d.mkdir(parents=True, exist_ok=True)
        if "hero" in kinds:
            picture(d / "hero.jpg", (1280, 400), (40, 40, 220))
        if "logo" in kinds:
            s = pygame.Surface((300, 120), pygame.SRCALPHA)
            pygame.draw.rect(s, (240, 220, 40, 255), (10, 10, 280, 100))
            pygame.image.save(s, str(d / "logo.png"))
        if "square" in kinds:
            picture(d / "square.png", (500, 500), (20, 200, 20))

    def test_logo_on_art_comes_before_the_cut_cover(self):
        for kinds, want in ((("hero", "logo"), "compose"), (("hero",), "cover"), (("logo",), "cover"), ((), "cover"),
                            (("hero", "logo", "square"), "compose")):
            self.cart_photos(box_art="".join(kinds) or "none")
            base = self.data
            for p in list(base.glob("boxart/ports/*")):          # (cart_photos' box art: not here)
                p.unlink()
            self.extra_art("Free Doom", kinds)
            self.data = base.with_name(base.name + "x")
            base.rename(self.data)
            self.app = self.make()
            theme = self.app.theme
            st = self.open_editor("ports", [g.title for g in self.shelf_games()].index("Free Doom"))
            game = st.game
            self.assertEqual(art.label_choice(theme, game)[0], "cart")            # the Deck: its picture, as ever
            own = self.drawn(game)
            photo = next(p for k, p in game.choices if k == "cart")
            for media in ("snes", "gba", "disc", "nds"):
                st.set_shape(media)
                kind, path = art.label_choice(theme, game)
                self.assertEqual(kind, want, (kinds, media))
                lw, lh = art.label_size(media)
                label = art.image_label(path, lw, lh, "ports", art.fit_spec(game, kind, path, media))
                got = self.app.renderer.art._base(game)
                made = art.render_media(media, label, game.title, game.system.short,
                                        shell=self.app.renderer.art._shell(game, label))
                self.assertEqual(pygame.image.tobytes(got, "RGBA"), pygame.image.tobytes(made, "RGBA"), (kinds, media))
                if want == "compose":
                    self.assertEqual(path.name, "hero.jpg")
                    self.assertTrue(any(label.get_at((x, y))[0] > 180 and label.get_at((x, y))[2] < 120
                                        for x in range(0, lw, 3) for y in range(0, lh, 3)), (kinds, media))   # the logo
                self.app.render()
            # a cart picture picked on the Deck: Logo on art still comes first; picked on this very shape: its cover
            st._set(label=str(photo), label_shape="port")
            self.assertEqual(art.label_choice(theme, game)[0], want, kinds)
            st._set(label=str(photo), label_shape="nds")
            self.assertEqual(art.label_choice(theme, game), ("cover", photo), kinds)
            st._set(label=None, label_shape=None)
            self.assertEqual(art.label_choice(theme, game)[0], want, kinds)
            st.page = "shape"                             # the grid's tiles and the label page know it too
            self.app.render()
            if want == "compose":
                from cartshelf.studio import label_choices
                self.assertIn(("compose", path), label_choices(game))
            st.set_shape("port")
            self.assertEqual(self.drawn(game), own)       # back on the Deck: pixel-identical
            self.app.close_studio()

    def test_the_whole_shelf_and_a_restart_too(self):
        self.cart_photos()
        st = self.open_editor("ports")
        st.set_shelf_shape("snes", change_own=True)
        again = self.make()
        for app in (self.app, again):
            for g in app.library["ports"]:
                self.assertEqual((g.system.media, art.label_choice(app.theme, g)[0]), ("snes", "cover"))

    def test_the_editor_offers_the_cover_not_the_cart_photo_on_another_shape(self):
        self.cart_photos()
        st = self.open_editor("ports")
        photo = next(p for k, p in st.game.choices if k == "cart")
        self.assertIn(("cart", photo), st.choices)
        st._set(label=str(photo), label_shape="port")                                # picked on its own shape
        st.set_shape("snes")
        self.assertEqual(art.label_choice(self.app.theme, st.game), ("cover", photo))
        second = self.data / "cartphotos" / "ports" / st.game.path.stem / "02.png"     # another one, picked on the Deck
        second.parent.mkdir(parents=True)
        second.write_bytes(photo.read_bytes())
        st.game.choices = tuple(st.game.choices) + (("cart", second),)
        st._set(label=str(second), label_shape="port")
        self.assertEqual(art.label_choice(self.app.theme, st.game), ("cover", second))   # its cover, not the first's
        st._set(label=None, label_shape=None)
        self.assertEqual(art.label_choice(self.app.theme, st.game), ("cover", photo))
        self.app.close_studio()
        st = self.open_editor("ports")
        self.assertIn(("cover", photo), st.choices)
        self.assertNotIn(("cart", photo), st.choices)
        self.assertEqual(st.choices[st.printer], ("cover", photo))                   # the one in use is chosen
        self.assertIn("shell", st.options())                                         # a drawn cart has a shell to colour
        st._set(label=str(photo), label_shape="snes")                                # picked here
        self.assertEqual(art.label_choice(self.app.theme, st.game), ("cover", photo))
        for page in ("printer", "shape"):
            st.page = page
            self.app.render()

    def test_an_unknown_cart_photo_gives_a_printed_label_on_another_shape(self):
        self.cart_photos()
        g = self.app.library["ports"][0]
        photo = next(p for k, p in g.choices if k == "cart")
        picture(photo, (500, 500))
        shapes._sizes.clear()
        st = self.open_editor("ports", [x.key for x in self.shelf_games()].index(g.key))
        st.set_shape("snes")
        self.assertEqual(art.label_choice(self.app.theme, g), ("text", None))

    def shelf_games(self):
        return next(s for s in self.app.shelves if s.id == "ports").games

    def test_use_for_all_keeps_the_shapes_and_labels(self):
        from cartshelf import menus
        st = self.open_editor("ports")
        game, theme = st.game, self.app.theme
        st.set_shelf_shape("nes", change_own=True)
        st.set_shape("snes")
        st._set(colour="#112233", finish="clear", label="text", bottom="gba", shuffled=True)
        self.app.close_studio()
        item = next(i for i in menus.cart_colour_menu(self.app, game=game).items if i.label.startswith("Use for all"))
        item.action().items[-1].action()                                # (it asks first: yes)
        self.assertEqual(theme.cart_systems["ports"], {"shape": "nes", "colour": "#112233", "finish": "clear"})
        self.assertEqual(theme.cart_games[game.key], {"shape": "snes", "label": "text", "bottom": "gba", "shuffled": True})
        saved = Theme.load(self.data / "theme.json")
        self.assertEqual((saved.cart_systems["ports"], saved.cart_games[game.key]),
                         (theme.cart_systems["ports"], theme.cart_games[game.key]))
        theme.cart_games[game.key] = {"colour": "#445566"}              # nothing else of its own: its entry goes
        item = next(i for i in menus.cart_colour_menu(self.app, game=game).items if i.label.startswith("Use for all"))
        item.action().items[-1].action()                                # (it asks first: yes)
        self.assertNotIn(game.key, theme.cart_games)

    def test_reset_clears_only_the_colours(self):
        from cartshelf import menus
        st = self.open_editor("ports")
        game, theme = st.game, self.app.theme
        st.set_shelf_shape("nes", change_own=True)
        st.set_shape("snes")
        st._set(colour="#112233", finish="clear", label="text", bottom="gba", shuffled=True)
        self.app.close_studio()

        def reset(**page):
            item = next(i for i in menus.cart_colour_menu(self.app, **page).items if i.label.startswith("Reset"))
            item.action()
            return item
        item = reset(game=game)
        self.assertIn("shape and label stay", item.help)
        keeps = {"shape": "snes", "label": "text", "bottom": "gba", "shuffled": True}
        self.assertEqual(theme.cart_games[game.key], keeps)
        self.assertEqual(Theme.load(self.data / "theme.json").cart_games[game.key], keeps)
        theme.cart_games[game.key] = {"colour": "#445566", "finish": "clear"}       # nothing else: the entry goes
        reset(game=game)
        self.assertNotIn(game.key, theme.cart_games)
        theme.cart_systems["ports"].update(colour="#112233", finish="clear")        # the shelf's own page: its shape stays
        reset(system_id="ports")
        self.assertEqual(theme.cart_systems["ports"], {"shape": "nes"})

    # -- Shuffle shapes (owner, 2026-11-23) ---------------------------------------------------------------

    def shuffle_on(self):
        env = mock.patch.dict(os.environ, {"CARTSHELF_REAL_SIZES": "1"})      # the handheld's switch (off by default)
        env.start()
        self.addCleanup(env.stop)

    def more_ports(self, n=40):
        for i in range(n):
            (self.roms / "ports" / f"Game {i:02}.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        self.data = self.data.with_name("data2")         # (a start from the saved library would miss them)
        self.app = self.make()

    def test_the_selected_cart_is_built_at_the_deal_and_after_the_editor(self):
        """2026-12-02 render: right after a Shuffle, and on leaving the Cart Editor, the selected cart showed a blank stand-in for a frame
        (each edit drops it; its label for the new shape was asked of the thread)."""
        self.shuffle_on()
        self.more_ports(6)
        st = self.open_editor("ports")
        cache = self.app.renderer.art
        st.open_shuffle()
        st.ask_sel = [r[0] for r in st.shuffle_choices()].index("all")
        st.action("a")
        key = self.app.game.key
        self.assertIn(key, cache.base)
        before = cache.base[key]
        self.app.close_studio()
        self.assertIn(key, cache.base)
        self.assertIsNot(cache.base[key], before)                       # built anew (the editor's last word), not kept
        self.app.open_studio()
        with mock.patch.object(cache, "build_now") as build:
            self.app.studio.game = self.app.library["nes"][0]               # (not the selected one: nothing built for it)
            self.app.close_studio()
        build.assert_not_called()

    def test_the_dealer(self):
        import random
        keys = [f"k{i:02}" for i in range(60)]
        pool = [m for m, _ in shapes.choices()]
        for seed in range(30):
            got = shapes.deal(keys, {}, pool, random.Random(seed))
            row = [got[k] for k in keys]
            self.assertTrue(all(a != b for a, b in zip(row, row[1:])), seed)
            self.assertEqual(set(row), set(pool), seed)
            fixed = {keys[i]: "gba" for i in (3, 5, 20, 59)}
            got = shapes.deal(keys, fixed, pool, random.Random(seed))
            self.assertFalse(set(got) & set(fixed))
            row = [fixed.get(k) or got[k] for k in keys]
            self.assertTrue(all(a != b for a, b in zip(row, row[1:])), seed)
        self.assertEqual(set(shapes.deal(keys, {}, ["nes"], random.Random(1)).values()), {"nes"})   # nothing else to use
        two = shapes.deal(keys, {}, ["nes", "gb"], random.Random(1))
        self.assertTrue(all(two[a] != two[b] for a, b in zip(keys, keys[1:])))

    def test_shuffle_asks_first_stays_after_a_restart_and_goes_back(self):
        self.shuffle_on()
        self.more_ports()
        st = self.open_editor("ports")
        st.page = "shape"
        st.action("x")
        self.assertEqual(st.page, "shuffle")
        self.assertEqual([w for _, w in st.shuffle_choices()], ["Colours too: Off", "Shuffle all 42", "Cancel"])
        self.app.render()
        for back in (("b",), ("down", "a")):                            # Back and Cancel change nothing
            for a in back:
                st.action(a)
            self.assertEqual(st.page, "shape")
            self.assertFalse(self.app.theme.cart_games)
            st.action("x")
        st.action("a")
        self.assertEqual(st.page, "shape")
        games = sorted(self.app.library["ports"], key=lambda g: g.title.casefold())
        row = [g.system.media for g in games]
        self.assertGreater(len(set(row)), 10)
        self.assertTrue(all(a != b for a, b in zip(row, row[1:])))      # neighbours never match, A-Z
        self.assertEqual({g.system.id for g in games}, {"ports"})       # still launch as ports
        self.app.render()
        again = self.make()                                             # a restart: the same shapes
        self.assertEqual([g.system.media for g in sorted(again.library["ports"], key=lambda g: g.title.casefold())], row)
        st.action("x")
        self.assertEqual([w for _, w in st.shuffle_choices()], ["Colours too: Off", "Shuffle all 42 again", "Cancel"])
        st.action("a")
        self.assertNotEqual([g.system.media for g in games], row)
        st.shape_sel = 0
        st.action("y")                                                  # one shape for the shelf: back to normal
        self.assertEqual([w for w, _ in st.shelf_choices()], ["all", "cancel"])       # nothing counts as picked
        st.action("a")
        self.assertEqual({g.system.media for g in games}, {"port"})
        self.assertFalse(Theme.load(self.data / "theme.json").cart_games)

    def test_a_picked_shape_is_not_a_shuffled_one(self):
        self.shuffle_on()
        self.more_ports(8)
        st = self.open_editor("ports")
        game = st.game
        st.set_shape("gba")
        st._set(bottom="nes", label="text")
        st.page = "shape"
        st.action("x")
        self.assertEqual([w for _, w in st.shuffle_choices()],
                         ["Colours too: Off", "Shuffle all 10", "Only the 9 that follow the shelf", "Cancel"])
        self.app.render()
        st.action("down")
        st.action("a")                                                  # only those that follow
        self.assertEqual(game.system.media, "gba")
        self.assertNotIn("shuffled", self.app.theme.cart_games[game.key])
        games = sorted(self.app.library["ports"], key=lambda g: g.title.casefold())
        row = [g.system.media for g in games]
        self.assertTrue(all(a != b for a, b in zip(row, row[1:])))      # the picked one counts as a neighbour
        st.action("x")
        st.action("a")                                                  # all: the picked one is shuffled too
        own = self.app.theme.cart_games[game.key]
        self.assertTrue(own["shuffled"])
        self.assertEqual((own["bottom"], own["label"]), ("nes", "text"))   # everything else of its own stays
        st.set_shape("snes")                                            # picked again by hand
        self.assertNotIn("shuffled", self.app.theme.cart_games[game.key])
        self.assertEqual(len(st.shelf_games()[1]), 1)
        st.set_shelf_shape("nes", change_own=False)                     # shuffled ones follow, the picked one stays
        self.assertEqual(game.system.media, "snes")
        self.assertEqual({g.system.media for g in games if g is not game}, {"nes"})

    # -- "Colours too" (owner, 2026-11-23)

    def dealt(self):
        return {k: v["dealt"] for k, v in (self.app.theme.cart_games or {}).items() if "dealt" in v}

    def open_shuffle(self, n=40):
        self.shuffle_on()
        self.more_ports(n)
        st = self.open_editor("ports")
        st.page = "shape"
        st.action("x")
        return st

    def test_colours_too_is_off_each_time_it_opens(self):
        st = self.open_shuffle()
        self.assertEqual((st.deal_colours, st.ask_sel), (False, 1))
        st.action("up")
        st.action("a")
        self.assertEqual((st.deal_colours, st.page, st.shuffle_choices()[0][1]), (True, "shuffle", "Colours too: On"))
        for a in ("left", "right", "a"):
            st.action(a)
        self.assertFalse(st.deal_colours)
        st.action("a")
        self.app.render()
        st.action("down")
        st.action("a")                                                  # shuffled with colours
        self.assertEqual(st.page, "shape")
        self.assertTrue(self.dealt())
        st.action("x")
        self.assertEqual(st.shuffle_choices()[0][1], "Colours too: Off")
        st.action("a")                                                  # shuffled without: none left
        self.assertEqual(self.dealt(), {})

    def test_each_takes_a_known_colour_of_its_new_shapes_console(self):
        from cartshelf import cart_console, console_colours as cc
        from cartshelf.shells import resolve
        st = self.open_shuffle()
        st.deal_colours = True
        st.shuffle_shelf(True)
        games = self.app.library["ports"]
        seen = {}
        for g in games:
            sid = cart_console.console_of(g.system)
            own = self.app.theme.cart_games[g.key]
            if not cart_console.presets(g.system):                      # SNES, discs, the Deck, PICO-8 ...: as they are
                self.assertNotIn("dealt", own)
                self.assertEqual(resolve(self.app.theme, g)[0], "original")
                continue
            got = (own["dealt"]["colour"], own["dealt"]["finish"])
            self.assertIn(got, [(c, f) for _, c, f in cc.palette(sid)])
            self.assertEqual(resolve(self.app.theme, g), got)
            seen.setdefault(sid, []).append(got)
        self.assertGreater(len(seen), 4)
        for sid, row in seen.items():                                   # none twice before each has been
            self.assertEqual(len(set(row)), min(len(row), len(cc.palette(sid))), sid)
        self.app.render()
        again = self.make()                                             # a restart: the same
        self.assertEqual({g.key: resolve(again.theme, g) for g in again.library["ports"]}, {g.key: resolve(self.app.theme, g) for g in games})

    def test_a_colour_of_its_own_wins_and_every_way_back(self):
        from cartshelf import menus
        from cartshelf.shells import resolve
        st = self.open_shuffle()
        st.deal_colours = True
        st.shuffle_shelf(True)
        theme, (key, other) = self.app.theme, list(self.dealt())[:2]
        games = {g.key: g for g in self.app.library["ports"]}
        dealt = theme.cart_games[key]["dealt"]
        theme.cart_systems["ports"] = {"colour": "#112233", "finish": "glitter"}
        self.assertEqual(resolve(theme, games[key]), (dealt["colour"], dealt["finish"]))           # over the shelf's
        theme.cart_games[key]["finish"] = "glossy"
        self.assertEqual(resolve(theme, games[key]), (dealt["colour"], "glossy"))
        theme.cart_games[key]["colour"] = "#445566"
        self.assertEqual(resolve(theme, games[key]), ("#445566", "glossy"))
        st.deal_colours = True
        st.shuffle_shelf(True)                                          # it stays its own through another shuffle
        self.assertEqual(theme.cart_games[key]["colour"], "#445566")
        page = menus.cart_colour_menu(self.app, game=games[other]).load()
        next(i for i in page.items if i.label == "Reset this cart").action()
        self.assertNotIn("dealt", theme.cart_games[other])
        self.assertIn("shape", theme.cart_games[other])
        st.set_shelf_shape("nes", change_own=False)                     # one shape for the shelf: all gone but its own colour
        self.assertEqual(self.dealt(), {})
        self.assertEqual(theme.cart_games[key]["colour"], "#445566")

    def test_a_picked_shape_takes_the_dealt_colour_away(self):
        st = self.open_shuffle()
        st.deal_colours = True
        st.shuffle_shelf(True)
        key = next(iter(self.dealt()))
        g = next(g for g in self.app.library["ports"] if g.key == key)
        self.app.set_index(self.app.shelf.games.index(g))
        self.app.close_studio()
        self.app.open_studio()
        self.assertEqual((self.app.studio.group, self.app.studio.shell_items()[self.app.studio.grid][1]), (1, self.dealt()[key]["colour"]))   # opens on it
        self.app.studio.set_shape("snes")
        self.assertNotIn("dealt", self.app.theme.cart_games[key])

    def test_a_broken_dealt_colour(self):
        from cartshelf import cart_console
        for bad in (None, 5, "x", [], {}, {"colour": "red"}, {"colour": 7, "finish": "clear"}):
            self.assertIsNone(cart_console.dealt({"dealt": bad}))
        self.assertEqual(cart_console.dealt({"dealt": {"colour": "#112233", "finish": "glitter"}}), ("#112233", "solid"))

    def test_the_words_stay_below_the_rows(self):
        st = self.open_shuffle(8)
        st.set_shape("gba")
        st.page = "shape"
        st.action("x")
        self.assertEqual(len(st.shuffle_choices()), 4)
        from cartshelf import studio
        with mock.patch.object(studio, "_centre", wraps=studio._centre) as words:
            self.app.render()
        at = {call.args[1]: call.args[4] for call in words.call_args_list}
        self.assertGreater(at["They keep their new shapes until you"], at["Cancel"] + 17)

    def test_hidden_games_are_left_alone(self):
        self.shuffle_on()
        self.more_ports(6)
        st = self.open_editor("ports")
        hidden = next(g for g in self.app.library["ports"] if g is not st.game)
        self.app.state.hidden.append(hidden.key)
        self.assertEqual(st.shuffle_choices()[1][1], "Shuffle all 7")
        self.assertEqual(st.shuffle_shelf(True), 7)
        self.assertNotIn(hidden.key, self.app.theme.cart_games)
        self.assertEqual(hidden.system.media, "port")

    def test_shuffle_only_where_it_belongs(self):
        from cartshelf import studio
        app = self.app
        app.cfg.all_games_shelf = True
        app.build_shelves()

        def hint_keys(sid):
            app.close_studio()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index(sid))
            app.set_index(next(i for i, g in enumerate(app.shelf.games) if g.system.id == "ports"))
            app.open_studio()
            app.studio.page = "shape"
            with mock.patch.object(studio.ml, "hints", wraps=studio.ml.hints) as hints:
                app.render()
            app.on_action("x")
            return [k for call in hints.call_args_list for k, _ in call.args[1]], app.studio.page
        self.assertNotIn("X", hint_keys("ports")[0])                    # the handheld: off until its speed test
        self.assertEqual(hint_keys("ports")[1], "shape")
        self.shuffle_on()
        self.assertIn("X", hint_keys("ports")[0])
        self.assertEqual(hint_keys("ports")[1], "shuffle")
        self.assertNotIn("X", hint_keys("all")[0])                      # a mixed shelf: not offered
        self.assertEqual(hint_keys("all")[1], "shape")
        self.assertNotIn("shape", self.open_editor("nes").options())    # a console: no shape page at all
        app.close_studio()
        with mock.patch.object(app.kiosk, "allows", return_value=False):
            app.open_studio()
            self.assertIsNone(app.studio)                               # kiosk mode: no Cart Editor, so no Shuffle

    def test_a_steam_games_page_stays_within_seven_rows(self):
        from types import SimpleNamespace
        from cartshelf import menus
        app = self.app
        system = SimpleNamespace(id="steam", name="Steam", media="port", short="Steam")
        game = SimpleNamespace(key="steam:1", title="Game", system=system, path=Path("1"), choices=[])
        with mock.patch.object(type(app), "shelf", new_callable=mock.PropertyMock,
                               return_value=SimpleNamespace(id="steam", title="Steam", games=[game])):
            app.mode = "shelf"
            labels = [i.label for i in menus.this_game(app, game).items]
        self.assertIn("Steam cart shape", labels)
        self.assertIn("Emulator", labels)
        self.assertLessEqual(len(labels), 7)

    def test_choices_survive_a_rescan_and_a_restart(self):
        st = self.open_editor("ports")
        key = st.game.key
        st.set_shape("snes")
        self.app.close_studio()
        self.app.rescan()
        for _ in range(600):
            self.app.update(1 / 60, time.monotonic())
            if self.app.scanning is None:
                break
        by_key = {g.key: g for g in self.app.library["ports"]}
        self.assertEqual(by_key[key].system.media, "snes")
        pygame.quit()
        app2 = self.make()
        by_key = {g.key: g for g in app2.library["ports"]}
        self.assertEqual(by_key[key].system.media, "snes")
        self.assertEqual({g.system.media for k, g in by_key.items() if k != key}, {"port"})

    def test_a_shape_it_no_longer_draws_falls_back_to_the_deck(self):
        self.app.theme.cart_systems["ports"] = {"shape": "gone"}
        self.app.build_shelves()
        self.assertEqual({g.system.media for g in self.app.library["ports"]}, {"port"})

    def test_untouched_games_keep_their_own_system_objects(self):
        """The handheld's usual case: nothing chosen, nothing changes (no copies, no reordering)."""
        before = {g.key: g.system for gs in self.app.library.values() for g in gs}
        self.app.build_shelves()
        for gs in self.app.library.values():
            for g in gs:
                self.assertIs(g.system, before[g.key])
                self.assertNotIn("_choices0", g.__dict__)

    def test_the_best_fitting_picture_goes_first_unless_one_was_picked(self):
        game = self.app.library["ports"][0]
        tall, wide = Path(self.tmp.name) / "tall.png", Path(self.tmp.name) / "wide.png"
        picture(tall, (60, 90))
        picture(wide, (120, 56))
        game.choices = (("box", tall), ("box", wide))
        game.label_kind, game.label = "box", tall
        self.app.theme.cart_games[game.key] = {"shape": "snes"}  # a wide label
        shapes.apply(self.app.theme, self.app.library)
        self.assertEqual(game.label, wide)
        self.assertEqual(art.label_choice(self.app.theme, game)[1], wide)
        self.app.theme.cart_games[game.key] = {"shape": "nds"}   # a tall card
        shapes.apply(self.app.theme, self.app.library)
        self.assertEqual(game.label, tall)
        self.app.theme.cart_games[game.key] = {"shape": "snes", "label": str(tall)}   # the user's pick wins
        shapes.apply(self.app.theme, self.app.library)
        self.assertEqual(art.label_choice(self.app.theme, game)[1], tall)
        self.app.theme.cart_games.pop(game.key)                    # Deck again: its own order back
        shapes.apply(self.app.theme, self.app.library)
        self.assertEqual((game.choices, game.label), (((("box", tall), ("box", wide))), tall))
        from cartshelf import library_cache
        self.app.theme.cart_games[game.key] = {"shape": "snes"}
        shapes.apply(self.app.theme, self.app.library)
        self.assertEqual(library_cache._game_dict(game)["label"], str(tall))   # the cache keeps its own order

    def test_picture_sizes_from_headers(self):
        p, j = Path(self.tmp.name) / "a.png", Path(self.tmp.name) / "a.jpg"
        picture(p, (37, 21))
        picture(j, (40, 30))
        self.assertEqual(shapes.picture_size(p), (37, 21))
        self.assertEqual(shapes.picture_size(j), (40, 30))
        self.assertIsNone(shapes.picture_size(Path(self.tmp.name) / "missing.png"))

    def test_every_shape_draws_on_the_shelf_and_in_the_grid_with_the_label_in_its_area(self):
        from cartshelf import studio
        st = self.open_editor("ports")
        st.page = "shape"
        st.lite = False                                             # every shape there is (the PC's grid)
        for i, (media, _) in enumerate(shapes.choices()):
            st.shape_sel = i
            st.action("a")
            self.assertEqual(st.game.system.media, media)
            self.app.render()                                       # the editor with that cart on the bench
            pic = studio.shape_picture(self.app.renderer, st, media, 120)
            self.assertEqual(pic.get_size(), art.media_size(media, 120))
            lw, lh = art.label_size(media)
            self.assertGreater(lw * lh, 0)
        self.app.close_studio()
        self.app.mode = "shelf"
        self.app.render()

    # -- the handheld's grid (owner's B, 2026-11-23: 2 columns; shapes of consoles it can't play are hidden) -----------------
    HIDDEN = {"switchcard", "dvd", "gcdisc", "n3dscard"}

    def grid(self, i=0):
        st = self.open_editor("ports", i)
        self.assertTrue(st.lite)
        st.page = "shape"
        return st

    def test_the_handheld_offers_what_it_plays(self):
        st = self.grid()
        got = [m for m, _ in st.shape_choices()]
        self.assertEqual({m for m, _ in shapes.choices()} - set(got), self.HIDDEN)
        self.assertEqual(got, [m for m, _ in shapes.choices() if m not in self.HIDDEN])      # in the same order
        from cartshelf.systems import for_build
        self.assertLessEqual(set(got), {s.media for s in for_build("lite")} | {"port", "sfc"})      # sfc: the SNES's PAL / Japan shell
        for build in ("", "pc", "android"):
            self.assertEqual(shapes.choices(build), shapes.choices())                        # the others: all of them

    def test_a_shape_picked_before_stays_and_is_listed(self):
        st = self.open_editor("ports")
        st.set_shape("switchcard")
        self.app.close_studio()
        st = self.grid()
        self.assertEqual(st.shape_choices()[st.shape_sel], ("switchcard", "Switch game card"))
        self.app.render()
        others = [m for m, _ in st.shape_choices()]
        st.shape_sel = others.index("gb")
        st.action("a")
        self.assertEqual(st.game.system.media, "gb")
        self.assertEqual([m for m, _ in st.shape_choices()], others)                         # nothing moves under the fingers
        self.app.close_studio()
        self.assertNotIn("switchcard", [m for m, _ in self.grid().shape_choices()])          # gone with the next visit

    def test_the_other_games_dont_offer_it(self):
        st = self.open_editor("ports")
        st.set_shape("dvd")
        self.app.close_studio()
        self.assertNotIn("dvd", [m for m, _ in self.grid(1).shape_choices()])

    def test_steps(self):
        st = self.grid()
        n = len(st.shape_choices())
        last_row = (n - 1) // 2
        for start, a, end in ((0, "right", 1), (0, "left", n - 1), (n - 1, "right", 0), (0, "down", 2), (3, "up", 1),
                              (0, "up", last_row * 2), (1, "up", min(n - 1, last_row * 2 + 1)), (last_row * 2, "down", 0),
                              (0, "r", 6), (1, "r", 7), (7, "l", 1), (3, "l", 1), (n - 2, "r", min(n - 1, last_row * 2 + (n - 2) % 2))):
            st.shape_sel = start
            st.action(a)
            self.assertEqual(st.shape_sel, end, (start, a))
        st.shape_sel = 0
        seen = set()
        for _ in range(n):
            seen.add(st.shape_sel)
            st.action("right")
        self.assertEqual((len(seen), st.shape_sel), (n, 0))

    def test_the_chosen_one_is_always_seen_big_and_named(self):
        from cartshelf import pointer, studio
        st = self.grid()
        app = self.app
        opts = st.shape_choices()
        for i, (media, name) in enumerate(opts):
            st.shape_sel = i
            tiles, words = [], []
            real_text = studio.text
            with mock.patch.object(pointer, "hit", lambda r, *a: tiles.append((pygame.Rect(r), a[1][0])) if a[:1] == ("pick",) else None), \
                    mock.patch.object(studio, "text", lambda size, t, col, *a: words.append((size, t)) or real_text(size, t, col, *a)):
                studio._draw_shapes(app.renderer, app.canvas, st)
            shown = [k for _, k in tiles]
            self.assertIn(i, shown)
            self.assertLessEqual(len(shown), 6)
            self.assertTrue(all(r.size == (128, 78) and app.canvas.get_rect().contains(r) for r, _ in tiles))
            self.assertTrue(all(not a.colliderect(b) for k, (a, _) in enumerate(tiles) for b, _ in tiles[:k]))
            self.assertIn((22, name), words)
            self.assertEqual((13, "in use") in words, media == st.game.system.media)
            left = len(opts) - (max(shown) + 1)
            self.assertEqual([t for _, t in words if t.endswith("more below")], [f"{left} more below"] if left else [])
            self.assertLess(max(r.bottom for r, _ in tiles), 440)

    def test_no_bar_when_all_are_seen(self):
        from cartshelf import studio
        st = self.grid()
        with mock.patch.object(st, "shape_choices", lambda: shapes.choices()[:5]):
            st.shape_sel = 4
            studio._draw_shapes(self.app.renderer, self.app.canvas, st)

    def test_names(self):
        self.assertEqual(dict(shapes.choices())["n3dscard"], "3DS game card")

    def test_the_pc_and_android_keep_theirs(self):
        st = self.grid()
        st.lite = False
        st.shape_sel = 0
        for a, end in (("left", 0), ("up", 0), ("down", 4), ("right", 5), ("r", 5)):
            st.action(a)
            self.assertEqual(st.shape_sel, end, a)

    def test_a_shuffle_deals_only_what_is_offered(self):
        st = self.open_editor("ports")
        with mock.patch.object(shapes, "deal", side_effect=lambda keys, fixed, pool, rng: self.assertFalse(set(pool) & self.HIDDEN) or {}) as deal:
            st.shuffle_shelf(True)
        self.assertTrue(deal.called)


if __name__ == "__main__":
    unittest.main()
