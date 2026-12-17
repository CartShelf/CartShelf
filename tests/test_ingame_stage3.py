"""The in-game menu's stage 3 (owner 2026-12-01, picks C tabs / This game = Favorite, While playing, Emulator / the RA refresh
only when the Achievements tab opens): the tabs and their keys, This game's edits going through changes.json to CartShelf (one
writer), the achievements' pieces drawn once per list, the background refresh (Wi-Fi, memory, pacing, never while playing, the key
never logged), and the pasted pages against the pygame ones."""
import json
import logging
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf.ingame import extras, geom, kit, menu as menu_mod, pad, watcher  # noqa: E402
import test_ingame_watcher as tw  # noqa: E402

INFO_GAME = {"key": "gba:Kirby.gba"}         # (game.json: no This game tab any more, owner 2026-12-01: "I just want the first 2 tabs")
PORT_ACH = {"source": "port", "note": "5 from Steam  ·  1 on this SP",    # (made-up numbers)
            "items": [{"id": f"ach{i}", "title": f"Badge {i}", "desc": f"Do thing {i}.", "earned": i % 3 == 0,
                       "date": "2026-12-01" if i % 3 == 0 else "", "pct": [62.4, 12.3, 1.1, 30.0][i % 4], "icon": ""}
                      for i in range(1, 17)]}
RA_ACH = {"source": "ra", "ra_id": 1234, "user": "Owner", "fetched_at": time.time() - 3 * 3600, "accounts": "",
          "items": [{"id": "1", "title": "First", "desc": "Start.", "earned": True, "date": "2026-11-30", "hard": False, "points": 5},
                    {"id": "2", "title": "Second", "desc": "Go on.", "earned": False, "date": "", "hard": False, "points": 10}]}


class Tabs(unittest.TestCase):
    def menu(self):
        m = menu_mod.Menu(menu_mod.rows("retroarch", [(1, time.time() - 600)], now=time.time()))
        m.ach = list(PORT_ACH["items"])
        return m

    def test_three_tabs_l1_r1_and_b_resumes_from_all(self):
        """Owner 2026-12-01: "I just want the first 2 tabs": Menu | Achievements, no This game; 2026-12-17: Controls (the button
        mapper) as the third, so L1 from Menu goes straight to it."""
        self.assertEqual(geom.TABS, ("Menu", "Achievements", "Controls"))
        self.assertFalse(hasattr(geom, "TAB_GAME"))
        m = self.menu()
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_ACH))           # Achievements: MENU, R1
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_CTL))
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_MENU))
        self.assertEqual(m.key(pad.L1), ("tab", geom.TAB_CTL))           # Controls: MENU, L1
        self.assertNotIn("game", m.view())
        for tab in range(3):
            m.tab = tab
            self.assertEqual(m.key(pad.B), "resume")

    def test_the_badge_grid(self):
        m = self.menu()
        m.tab = geom.TAB_ACH
        m.key(pad.RIGHT)
        m.key(pad.DOWN)
        self.assertEqual(m.asel, 1 + geom.COLS)
        m.key(pad.DOWN)
        self.assertEqual(m.asel, 13)
        m.key(pad.DOWN)                                                    # already on the last row: stays
        self.assertEqual(m.asel, 13)
        m.asel = 10
        m.key(pad.DOWN)                                                    # 16 badges: the last row is short
        self.assertEqual(m.asel, 15)
        m.key(pad.UP)
        self.assertEqual(m.asel, 9)
        self.assertEqual([kit.ach_top_row(a, 30) for a in (0, 6, 12, 18, 29)], [0, 0, 1, 2, 2])

    def test_glyphs_spell_the_changing_words(self):
        self.assertEqual(kit._tokens("Updated 3 h ago"), ["Updated ", "3", " h ago"])
        self.assertEqual(kit._tokens("9 / 16"), ["9", " / ", "1", "6"])
        self.assertEqual(kit._tokens("Earned 2026-12-01"), ["Earned "] + list("2026-12-01"))
        self.assertEqual(kit._tokens("12 min ago"), ["1", "2", " min ago"])
        self.assertEqual(kit._tokens("Locked"), ["Locked"])
        self.assertEqual(kit._tokens("Nope"), [])


class Pygame(unittest.TestCase):
    def setUp(self):
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.data, True)


class Header(Pygame):
    """Owner 2026-12-02, picks: logo A ("i dont like how big the cartshelf logo is ... it is like falling on top of the menu
    options": smaller, clear space under it, the game's name beside it) and the hints' words 17 px ("not the buttons")."""

    def test_the_logo_has_clear_space_and_the_title_sits_beside_it(self):
        from cartshelf import logo
        from cartshelf.ingame import draw
        pic = logo.draw(geom.LOGO_SCALE)
        seen = pic.get_bounding_rect()
        foot = geom.LOGO_XY[1] + seen.bottom
        self.assertLessEqual(foot + 20, geom.TABBAR[1])                     # clear space above the tabs (was 2 px)
        self.assertLessEqual(geom.LOGO_XY[0] + seen.right + 8, geom.TITLE_X)  # never under the name
        self.assertEqual(geom.TITLE_X + geom.TITLE_W + 24, 430)             # the name runs to the panel's margin
        self.assertEqual((draw.TITLE_X, draw.TITLE_W), (geom.TITLE_X, geom.TITLE_W))

    def test_the_hint_words_are_bigger_and_still_one_line(self):
        from cartshelf.art import text
        from cartshelf.ingame import look
        self.assertEqual(geom.HINT_WORDS, 17)
        self.assertGreater(text(geom.HINT_WORDS, "Select", (255, 255, 255)).get_height(),
                           text(15, "Select", (255, 255, 255)).get_height() - 1)
        for tab, pairs in look.HINTS.items():
            with self.subTest(tab=tab):
                s = look.hints(pairs)
                used = s.get_bounding_rect()
                self.assertLess(24 + used.right, 430 - 10)                    # one line, inside the panel
                self.assertEqual(s.get_height(), 26)                          # the keys' row as before

    def test_the_header_in_the_kit_is_the_same_as_the_pygame_one(self):
        from cartshelf.ingame import draw
        W, H, S = tw.W, tw.H, tw.STRIDE
        for title in ("Kirby & The Amazing Mirror", "The Legend of Zelda: A Link to the Past & Four Swords"):
            with self.subTest(title=title):
                kit.prepare(self.data, title, "", INFO_GAME)
                pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
                gkit = kit.load(kit.folder(self.data) / kit.GAME_KIT)
                page = bytes([200, 150, 100, 0]) * (W * H)
                info = {"stride": S, "xres": W, "yres": H}
                view = {**menu_mod.Menu(menu_mod.rows("port")).view(), "title": title}
                ours = kit.compose(kit.frame_base(page, info, pieces, gkit.get("header")), S, view, "port", pieces, meta)
                theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, S), view))
                spots = [y * S + x * 4 for y in range(100) for x in range(430)]     # the header band on the panel
                diff = sum(1 for i in spots if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                           + abs(ours[i + 2] - theirs[i + 2]) > 24)
                self.assertLess(diff, 430 * 100 // 300)


class Pages(Pygame):
    """The watcher's pasted pages (no pygame) against draw.compose's (pygame): nearly every pixel the same."""

    def differ(self, ours, theirs):
        return sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                   + abs(ours[i + 2] - theirs[i + 2]) > 24)

    def test_the_tabs_against_pygame(self):
        from cartshelf.ingame import draw
        W, H, S = tw.W, tw.H, tw.STRIDE
        kit.prepare(self.data, "Kirby & The Amazing Mirror", "", {**INFO_GAME, "ach": PORT_ACH})
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        gkit = kit.load(kit.folder(self.data) / kit.GAME_KIT)
        apieces = kit.draw_ach_pieces(PORT_ACH)
        page = bytes([200, 150, 100, 0]) * (W * H)
        info = {"stride": S, "xres": W, "yres": H}
        cases = [(geom.TAB_ACH, 7, PORT_ACH), (geom.TAB_MENU, 0, PORT_ACH)] + [
            (geom.TAB_ACH, 0, {"source": "ra", "items": [], "status": s}) for s in ("", "loading", "no_wifi", "no_key", "failed")]
        for tab, asel, ach in cases:
            with self.subTest(tab=tab, asel=asel, status=ach.get("status")):
                m = menu_mod.Menu(menu_mod.rows("port"))
                m.ach = list(ach["items"])
                m.tab, m.asel = tab, asel
                view = {**m.view(), "title": "Kirby & The Amazing Mirror", "ach": ach}
                ours = kit.compose(kit.frame_base(page, info, pieces, gkit.get("header")), S, view, "port", pieces, meta,
                                   ach=ach, apieces=apieces)
                theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, S), view))
                self.assertLess(self.differ(ours, theirs), W * H // 300)            # < 0.33 %: kerning, round ends

    def test_the_achievement_pieces_are_drawn_once_per_list(self):
        from cartshelf.ingame import draw
        src = self.data / "ach-now.json"
        src.write_text(json.dumps({"ach": PORT_ACH}))
        out = kit.ach_kit_path(self.data, PORT_ACH)
        import io
        said = io.StringIO()
        draw.main(["--achkit", str(src), str(out)], stdout=said)
        self.assertEqual(said.getvalue().strip(), "kit-ready")
        got, meta = kit.load_kit(out)
        self.assertEqual(meta["hash"], kit.ach_hash(PORT_ACH))
        self.assertEqual(len([n for n in got if n.startswith("a_badge_")]), 2 * 16)
        earned_flip = {**PORT_ACH, "items": [{**a, "earned": True} for a in PORT_ACH["items"]]}
        self.assertEqual(kit.ach_hash(earned_flip), kit.ach_hash(PORT_ACH))    # a newly earned badge needs no new drawing
        self.assertNotEqual(kit.ach_hash({**PORT_ACH, "note": "x"}), kit.ach_hash(PORT_ACH))


class Flow(tw.Base):
    """The whole loop with fakes: the tabs, the achievements' pieces, the RA refresh."""

    def setUp(self):
        super().setUp()
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)

    def prepare(self, ach):
        kit.prepare(self.data, "Kirby", "", {**INFO_GAME, "ach": ach})

    def spawn_now(self, args):
        """The drawing child, here at once: the pieces drawn in this process, a finished process."""
        from cartshelf.ingame import draw
        import io
        draw.main(args[3:], stdout=io.StringIO())
        return SimpleNamespace(poll=lambda: 0, terminate=lambda: None)

    def test_no_this_game_tab_nothing_for_cartshelf_to_apply(self):
        self.prepare(PORT_ACH)
        w = self.watcher(tw.FakePad([[(pad.L1, 1)], [(pad.L1, 1)], [(pad.A, 1)], [(pad.RIGHT, 1)], [(pad.B, 1)]]))
        self.assertEqual(w.open(time.time()), "resume")
        self.assertFalse((kit.folder(self.data) / extras.CHANGES).exists())
        self.assertFalse((self.data / "config.json").exists())                   # CartShelf's own files untouched
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)
        game = json.loads((kit.folder(self.data) / kit.GAME).read_text())
        self.assertFalse({"paragraph", "favorite", "while", "emulators"} & set(game))
        self.assertEqual(list(kit.load(kit.folder(self.data) / kit.GAME_KIT)), ["header"])     # no This game pieces

    def test_the_achievements_tab_draws_its_pieces_once(self):
        self.prepare(PORT_ACH)
        spawned = []

        def spawn(args):
            spawned.append(args)
            return self.spawn_now(args)
        with mock.patch.object(watcher.AchState, "__init__", self._state_init(spawn)):
            w = self.watcher(tw.FakePad([[(pad.R1, 1)], [], [(pad.RIGHT, 1)], [(pad.B, 1)]]))
            self.assertEqual(w.open(time.time()), "resume")
            self.assertEqual(len(spawned), 1)
            self.assertTrue(kit.ach_kit_path(self.data, PORT_ACH).exists())
            import shutil
            shutil.rmtree(self.proc, True)
            w2 = self.watcher(tw.FakePad([[(pad.R1, 1)], [(pad.B, 1)]]))
            w2.open(time.time())
            self.assertEqual(len(spawned), 1)                                       # the second time: from the drawn kit
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    @staticmethod
    def _state_init(spawn, get=None):
        real = watcher.AchState.__init__

        def init(self, w, ach, spawn_=None, get_=None):
            real(self, w, ach, spawn=spawn, get=get)
        return init


class Refresh(Flow):
    def setUp(self):
        super().setUp()
        self.accounts = self.data / "accounts.json"
        self.accounts.write_text(json.dumps({"ra_user": "Owner", "ra_key": "SECRETKEY123"}))
        self.net = self.tmp / "net"
        (self.net / "wlan0").mkdir(parents=True)
        (self.net / "wlan0" / "operstate").write_text("up\n")
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        body = {"Title": "Kirby", "Achievements": {
            "1": {"ID": 1, "Title": "First", "Description": "Start.", "Points": 5, "DisplayOrder": 1, "DateEarned": "2026-11-30 10:00:00"},
            "2": {"ID": 2, "Title": "Second", "Description": "Go on.", "Points": 10, "DisplayOrder": 2, "DateEarned": "2026-12-01 09:00:00"}}}
        return 200, json.dumps(body).encode()

    def run_tab(self, batches, ach=None):
        ach = dict(ach or RA_ACH, accounts=str(self.accounts))
        self.prepare(ach)
        with mock.patch.object(watcher.AchState, "__init__", self._state_init(self.spawn_now, self.get)):
            w = self.watcher(tw.FakePad(batches))
            w.net = str(self.net)
            return w, w.open(time.time())

    def test_a_badge_earned_meanwhile_lights_up_and_cartshelf_gets_the_list(self):
        with self.assertLogs("cartshelf", level="INFO") as logs:
            w, action = self.run_tab([[(pad.R1, 1)], [], [], [], [], [], [], [(pad.B, 1)]])
        self.assertEqual(action, "resume")
        self.assertEqual(len(self.calls), 1)                                          # one call, when the tab opened
        fresh = json.loads((kit.folder(self.data) / extras.FRESH).read_text())
        self.assertEqual([a["earned"][:10] for a in fresh["achievements"]], ["2026-11-30", "2026-12-01"])
        self.assertTrue(any("1 newly earned" in line for line in logs.output))
        self.assertFalse(any("SECRETKEY123" in line for line in logs.output))         # the key is never logged
        self.assertFalse(any("SECRETKEY123" in json.dumps(x) for x in (fresh,)))

    def test_no_refresh_without_wifi_or_memory_or_too_soon_or_not_ra(self):
        for why in ("no wifi", "low memory", "too soon", "port"):
            with self.subTest(why=why):
                self.calls.clear()
                (kit.folder(self.data) / "ach-refresh.json").unlink(missing_ok=True)
                (self.net / "wlan0" / "operstate").write_text("up\n")
                (self.tmp / "meminfo").write_text("MemAvailable:   340000 kB\n")
                if why == "no wifi":
                    (self.net / "wlan0" / "operstate").write_text("down\n")
                if why == "low memory":
                    (self.tmp / "meminfo").write_text("MemAvailable:   110000 kB\n")
                if why == "too soon":
                    (kit.folder(self.data) / "ach-refresh.json").write_text(json.dumps({"t": time.time()}))
                import shutil
                shutil.rmtree(self.proc, True)
                self.run_tab([[(pad.R1, 1)], [], [], [(pad.B, 1)]], PORT_ACH if why == "port" else None)
                self.assertEqual(self.calls, [])

    def test_never_while_the_game_plays(self):
        self.prepare(dict(RA_ACH, accounts=str(self.accounts)))
        w = self.watcher(tw.FakePad([]))
        w.net = str(self.net)
        end = time.monotonic() + 0.2
        w.run(until=lambda: time.monotonic() > end)
        self.assertEqual(self.calls, [])
        self.assertFalse((kit.folder(self.data) / "ach-refresh.json").exists())

    def test_menu_tab_alone_never_calls(self):
        w, _ = self.run_tab([[(pad.DOWN, 1)], [(pad.B, 1)]])
        self.assertEqual(self.calls, [])


EMPTY_RA = {"source": "ra", "ra_id": 668, "user": "Owner", "fetched_at": None, "items": []}


class EmptyCache(Refresh):
    """The owner's bug (fe55035, Pokemon Emerald / Mother 3): an RA game CartShelf has no list for yet, and an SP whose
    accounts.json has the key but no ra_user (the user is Knulli's). Opening the tab fetches it (the game is frozen then),
    "Loading..." meanwhile, then the grid; or one line saying why not. Every fetch is a line in ingame.log."""

    def setUp(self):
        super().setUp()
        self.accounts.write_text(json.dumps({"ra_key": "SECRETKEY123"}))           # as on the SP: no ra_user

    def state(self, ach=None):
        w = SimpleNamespace(data=self.data, net=str(self.net), meminfo=str(self.tmp / "meminfo"), py=sys.executable)
        return watcher.AchState(w, dict(ach or EMPTY_RA, accounts=str(self.accounts)), spawn=self.spawn_now, get=self.get)

    def settle(self, st):
        st.job[0].join(5)
        return st.poll()

    def test_loading_then_the_list(self):
        watcher._lazy()
        st = self.state()
        with self.assertLogs("cartshelf", level="INFO") as logs:
            st.opened()
            self.assertEqual(st.ach["status"], "loading")
            self.assertEqual(kit.ach_status(st.ach), "loading")
            self.assertTrue(self.settle(st))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual([a["title"] for a in st.ach["items"]], ["First", "Second"])
        self.assertEqual(st.ach["status"], "")
        self.assertEqual(st.fresh["user"], "Owner")                                    # CartShelf saves it when it is back
        self.assertTrue(any("game 668: fetching (none saved yet)" in line for line in logs.output))
        self.assertTrue(any("game 668: fetched 2" in line for line in logs.output))
        self.assertFalse(any("SECRETKEY123" in line for line in logs.output))

    def test_why_not_in_one_line(self):
        watcher._lazy()
        for why, status in (("no wifi", "no_wifi"), ("no key", "no_key"), ("no user", "no_key"), ("low memory", "memory"),
                            ("no answer", "failed")):
            with self.subTest(why=why):
                self.calls.clear()
                (self.net / "wlan0" / "operstate").write_text("down\n" if why == "no wifi" else "up\n")
                (self.tmp / "meminfo").write_text("MemAvailable:   110000 kB\n" if why == "low memory" else "MemAvailable:   340000 kB\n")
                self.accounts.write_text(json.dumps({} if why == "no key" else {"ra_key": "SECRETKEY123"}))
                st = self.state({**EMPTY_RA, "user": ""} if why == "no user" else None)
                if why == "no answer":
                    st.get = lambda url: (_ for _ in ()).throw(OSError("timed out"))
                with self.assertLogs("cartshelf", level="INFO") as logs:
                    st.opened()
                    if st.job is not None:
                        self.settle(st)
                self.assertEqual(st.ach["status"], status)
                self.assertIn(kit.ACH_WORDS[status], kit.ACH_WORDS.values())
                self.assertTrue(any("game 668:" in line for line in logs.output))
                self.assertEqual(st.ach["items"], [])

    def test_an_empty_list_is_never_held_back_by_the_pace(self):
        watcher._lazy()
        (kit.folder(self.data)).mkdir(parents=True, exist_ok=True)
        (kit.folder(self.data) / "ach-refresh.json").write_text(json.dumps({"t": time.time()}))
        st = self.state()
        st.opened()
        self.settle(st)
        self.assertEqual(len(self.calls), 1)

    def test_the_whole_opening(self):
        w, action = self.run_tab([[(pad.R1, 1)]] + [[] for _ in range(8)] + [[(pad.B, 1)]], ach=EMPTY_RA)
        self.assertEqual(action, "resume")
        self.assertEqual(len(self.calls), 1)
        fresh = json.loads((kit.folder(self.data) / extras.FRESH).read_text())
        self.assertEqual(len(fresh["achievements"]), 2)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_game_json_has_the_user_from_the_same_place_as_the_ra_pages(self):
        """game.json's user: ra_menus.web_user (accounts.json ra_user, else Knulli's user name), not accounts.json alone."""
        from cartshelf import ra_progress
        active = SimpleNamespace(ra_id=lambda key: 668)
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data),
                              device=SimpleNamespace(conf=SimpleNamespace(get=lambda k: "KnulliOwner")))
        game = SimpleNamespace(key="gba:Emerald.gba", system=SimpleNamespace(id="gba"))
        with mock.patch.object(ra_progress, "_active", active), \
                mock.patch("cartshelf.ra_menus.accounts_path", return_value=self.accounts), \
                mock.patch("cartshelf.ra_menus.knulli_user", return_value="KnulliOwner"):
            got = extras.achievements(app, game)
        self.assertEqual((got["user"], got["ra_id"], got["items"]), ("KnulliOwner", 668, []))


class BackInCartShelf(unittest.TestCase):
    """extras.apply_changes: once, in either mode, through CartShelf's own setters."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.data, True)
        self.game = SimpleNamespace(key="gba:Kirby.gba", title="Kirby", system=SimpleNamespace(id="gba"))
        self.fav = []
        self.app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, game_memory="exit", game_memory_games={}),
                                   library={"gba": [self.game]}, set_favorite=lambda g, v: self.fav.append((g.key, v)))

    def test_applied_once(self):
        d = kit.folder(self.data)
        d.mkdir(parents=True)
        (d / extras.CHANGES).write_text(json.dumps({"key": "gba:Kirby.gba", "favorite": True, "while": "stay",
                                                     "emulator": "libretro/gpsp"}))
        set_core = []
        page = SimpleNamespace(items=[SimpleNamespace(kind="choice", options=[("", "Default"), ("libretro/gpsp", "gpsp")],
                                                      set=lambda v: set_core.append(v))])
        with mock.patch("cartshelf.menus.game_emulator", return_value=page):
            self.assertEqual(extras.apply_changes(self.app), ["favorite", "while playing", "emulator"])
            self.assertEqual(extras.apply_changes(self.app), [])                     # once
        self.assertEqual(self.fav, [("gba:Kirby.gba", True)])
        self.assertEqual(self.app.cfg.game_memory_games, {"gba:Kirby.gba": "stay"})
        self.assertEqual(set_core, ["libretro/gpsp"])

    def test_a_fresher_ra_list_only_for_the_same_user(self):
        d = kit.folder(self.data)
        d.mkdir(parents=True)
        from cartshelf import ra_progress
        for rid, user, saved in ((1234, "owner", True), (5678, "Someone", False)):
            with self.subTest(user=user):
                fresh = {"user": "Owner", "ra_id": rid, "title": "Kirby", "achievements": [{"id": 1, "earned": "2026-12-01"}]}
                (d / extras.FRESH).write_text(json.dumps(fresh))
                with mock.patch.object(ra_progress, "load_credentials", return_value=(user, "k")), \
                        mock.patch("cartshelf.ra_menus.accounts_path", return_value=self.data / "accounts.json"):
                    extras.apply_changes(self.app)
                got = ra_progress.RAStore(self.data).load_game("Owner", rid)
                self.assertEqual(bool(got), saved)
                self.assertFalse((d / extras.FRESH).exists())

    def test_port_achievements_for_the_mini_view(self):
        from cartshelf import port_achievements as pa
        roms = self.data / "roms"
        folder = roms / "ports" / "buckshot"
        folder.mkdir(parents=True)
        data = pa.empty("Buckshot Roulette", 2835570)
        pa.set_list(data, [{"api": "ach1", "title": "70K", "desc": "Beat the game.", "hidden": False, "icon": "a.jpg"},
                           {"api": "ach2", "title": "Secret", "desc": "Hidden thing.", "hidden": True, "icon": ""}])
        pa.add_earned(data, {"ach1": 1000000000}, "steam")                    # a made-up time (2001)
        pa.set_rarity(data, {"ach1": 62.4, "ach2": 1.1}, "2026-12-01")
        pa.save(folder / pa.FILE, data)
        app = SimpleNamespace(cfg=SimpleNamespace(roms_dir=roms, data_dir=self.data))
        game = SimpleNamespace(key="ports:Buckshot Roulette.sh", path=roms / "ports" / "Buckshot Roulette.sh",
                               system=SimpleNamespace(id="ports"))
        got = extras.achievements(app, game)
        self.assertEqual(got["source"], "port")
        self.assertEqual([(a["id"], a["earned"], a["pct"]) for a in got["items"]], [("ach1", True, 62.4), ("ach2", False, 1.1)])
        self.assertEqual(got["items"][1]["desc"], "")                     # a hidden one stays hidden until earned
        self.assertEqual(got["note"], "1 from Steam")
        self.assertTrue(got["items"][0]["icon"].endswith(os.path.join("achievements", "a.jpg")))

    def port(self, roms, script):
        return SimpleNamespace(key=f"ports:{script}", path=roms / "ports" / script, system=SimpleNamespace(id="ports"))

    def test_a_portmaster_port_found_by_its_port_json(self):
        """Any port the Helper copied a list for (port_menus finds its folder through port.json), not only CartShelf's table."""
        from cartshelf import port_achievements as pa
        roms = self.data / "roms"
        folder = roms / "ports" / "paperspls"
        folder.mkdir(parents=True)
        (folder / "port.json").write_text(json.dumps({"items": ["Papers, Please.sh", "paperspls"]}))
        data = pa.empty("Papers, Please", 239030)
        pa.set_list(data, [{"api": "GLORY", "title": "Glory to Arstotzka", "desc": "Finish.", "hidden": False, "icon": ""}])
        pa.save(folder / pa.FILE, data)
        self.assertNotIn("Papers, Please.sh", pa.PORTS)
        app = SimpleNamespace(cfg=SimpleNamespace(roms_dir=roms, data_dir=self.data))
        got = extras.achievements(app, self.port(roms, "Papers, Please.sh"))
        self.assertEqual([a["title"] for a in got["items"]], ["Glory to Arstotzka"])

    def test_a_known_port_without_a_list_says_to_use_the_helper(self):
        """Owner 2026-12-02: "Not copied yet: use CartShelf Helper on your PC." instead of "No achievements for this game"."""
        from cartshelf import port_achievements as pa
        roms = self.data / "roms"
        (roms / "ports" / "buckshot").mkdir(parents=True)
        app = SimpleNamespace(cfg=SimpleNamespace(roms_dir=roms, data_dir=self.data))
        got = extras.achievements(app, self.port(roms, "Buckshot Roulette.sh"))
        self.assertEqual((got["source"], got["items"], got["status"]), ("port", [], "not_copied"))
        self.assertEqual(kit.ACH_WORDS[kit.ach_status(got)], "Not copied yet: use CartShelf Helper on your PC.")
        self.assertTrue(any("Buckshot" in s for s in pa.PORTS))
        folder = roms / "ports" / "mystery"                                 # a port nobody knows anything about: no tab text
        folder.mkdir(parents=True)
        self.assertIsNone(extras.achievements(app, self.port(roms, "Mystery Game.sh")))


if __name__ == "__main__":
    unittest.main()
