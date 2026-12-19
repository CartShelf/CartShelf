"""The in-game menu's Controls tab (the button mapper, owner's pick A5 2026-12-17): its keys, the settings file, CartShelf saving
the tab's change after the game, and the watcher's pasted page against the pygame one."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cartshelf.ingame import controls, geom, kit, menu as menu_mod, pad  # noqa: E402


def ctl_menu(**ctl):
    m = menu_mod.Menu(menu_mod.rows("retroarch"), tab=geom.TAB_CTL,
                      ctl={"own": False, "map": {}, "scope": "game", "key": "gba:Kirby.gba", "system": "gba", **ctl})
    return m


class Keys(unittest.TestCase):
    def test_a_then_the_new_button(self):
        m = ctl_menu()
        self.assertEqual(m.csel, "A")
        self.assertEqual(m.key(pad.A), ("capture", "A"))
        self.assertEqual(m.view()["ctl"]["help"], "press_A")
        self.assertEqual(m.key(pad.B), ("ctl", m.ctl))                    # B is caught, not Resume
        self.assertEqual(m.ctl["map"], {"A": "B"})
        self.assertEqual(m.view()["ctl"]["help"], "none_A")               # nothing does A now: said, not stopped (owner)
        self.assertEqual(m.key(pad.B), "resume")                          # (no longer waiting)

    def test_the_same_button_again_is_back_to_normal(self):
        m = ctl_menu(map={"A": "B"})
        m.key(pad.A)
        m.key(pad.A)
        self.assertEqual(m.ctl["map"], {})

    def test_every_button_can_be_a(self):
        m = ctl_menu()
        for b in ("B", "X", "Y"):
            m.csel = b
            m.key(pad.A)
            m.key(pad.A)
        self.assertEqual(m.ctl["map"], {"B": "A", "X": "A", "Y": "A"})
        self.assertEqual(menu_mod.missing(m.ctl["map"]), ["B", "X", "Y"])

    def test_shoulders_are_caught_while_waiting_but_change_tabs_otherwise(self):
        m = ctl_menu()
        m.key(pad.A)
        self.assertEqual(m.key(pad.R1), ("ctl", m.ctl))
        self.assertEqual(m.tab, geom.TAB_CTL)
        self.assertEqual(m.key(pad.R1), ("tab", geom.TAB_MENU))

    def test_walk_scope_and_reset(self):
        m = ctl_menu(map={"X": "Y"})
        m.csel = "L1"
        m.key(pad.UP)
        self.assertEqual(m.csel, "scope")
        self.assertEqual(m.key(pad.RIGHT), ("ctl", m.ctl))
        self.assertEqual(m.ctl["scope"], "system")
        m.key(pad.UP)
        self.assertEqual(m.csel, "reset")
        self.assertEqual(m.key(pad.A), ("ctl", m.ctl))
        self.assertEqual(m.ctl["map"], {})
        m.key(pad.UP)
        self.assertEqual(m.csel, "START")
        m.key(pad.LEFT)
        self.assertEqual(m.csel, "SELECT")

    def test_l2_and_r2_can_be_changed(self):
        m = ctl_menu()
        m.csel = "L2"
        self.assertEqual(m.key(pad.A), ("capture", "L2"))
        act = m.key(pad.R1)
        self.assertEqual(act[1]["map"], {"L2": "R1"})
        from cartshelf.ingame import remap
        self.assertEqual(remap.codes({"L2": "R2"}), {pad.L2: pad.R2})

    def test_melee_keeps_its_own(self):
        m = ctl_menu(own=True)
        self.assertIsNone(m.key(pad.A))
        self.assertEqual(m.view()["ctl"]["help"], "own")
        self.assertTrue(controls.own_controls("ports", "/userdata/roms/ports/Melee.sh"))
        self.assertFalse(controls.own_controls("ports", "/userdata/roms/ports/Super Mario Galaxy (GalaxyQuest).sh"))
        self.assertTrue(controls.is_galaxy("ports", "/userdata/roms/ports/Super Mario Galaxy (GalaxyQuest).sh"))


class Store(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)

    def test_game_wins_over_system(self):
        store = {"games": {"g1": {"A": "B"}}, "systems": {"gba": {"X": "Y"}}}
        self.assertEqual(controls.resolve(store, "g1", "gba"), ({"A": "B"}, "game"))
        self.assertEqual(controls.resolve(store, "g2", "gba"), ({"X": "Y"}, "system"))
        self.assertEqual(controls.resolve(store, "g3", "nes"), ({}, "game"))

    def test_changes_saved_by_cartshelf_once(self):
        d = kit.folder(self.data)
        d.mkdir(parents=True)
        controls.write_changes(str(d), {"key": "g1", "system": "gba", "scope": "system", "map": {"A": "B", "Q": "A"}})
        self.assertTrue(controls.apply_changes(self.data))
        self.assertFalse(controls.apply_changes(self.data))
        saved = json.loads((self.data / controls.FILE).read_text())
        self.assertEqual(saved, {"games": {}, "systems": {"gba": {"A": "B"}}})
        g = controls.for_game(self.data, "g1", "gba", "Game Boy Advance", "/r/gba/Kirby.gba")
        self.assertEqual((g["map"], g["scope"]), ({"A": "B"}, "system"))
        self.assertEqual(controls.for_game(self.data, "m", "ports", "Ports", "/r/ports/Melee.sh"), {"own": True})

    def test_back_to_this_game_only(self):
        store = controls.apply({"games": {}, "systems": {"gba": {"A": "B"}}}, "g1", "gba", "game", {"A": "X"})
        self.assertEqual(store, {"games": {"g1": {"A": "X"}}, "systems": {"gba": {"A": "B"}}})
        store = controls.apply(store, "g1", "gba", "game", {})
        self.assertEqual(store["games"], {})


class Pages(unittest.TestCase):
    def setUp(self):
        import pygame
        pygame.init()
        pygame.display.set_mode((1, 1))
        from cartshelf import art, menu_look
        art.reset_fonts()
        menu_look.clear()
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)

    def test_the_controls_tab_against_pygame(self):
        import test_ingame_watcher as tw
        from cartshelf.ingame import draw
        W, H, S = tw.W, tw.H, tw.STRIDE
        kit.prepare(self.data, "Kirby & The Amazing Mirror", "", {"key": "gba:Kirby.gba"})
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        gkit = kit.load(kit.folder(self.data) / kit.GAME_KIT)
        ctl = kit.load_kit(kit.folder(self.data) / kit.CTL_KIT)
        self.assertTrue(ctl[0])
        page = bytes([200, 150, 100, 0]) * (W * H)
        info = {"stride": S, "xres": W, "yres": H}
        for case in ({}, {"map": {"A": "B", "START": "LEFT"}}, {"own": True}, {"capture": True}, {"sel": "scope"},
                     {"sel": "reset", "scope": "system"}, {"galaxy": True, "sel": "hold:aim_dpad"},
                     {"galaxy": True, "sel": "speed", "speed": 9}, {"speed": 4, "sel": "speed"},
                     {"galaxy": True, "sel": "hold:aim_face", "capture": True},
                     {"pikmin": True, "sel": "hold:dpad_dpad"}):
            with self.subTest(case=case):
                more = {k: v for k, v in case.items() if k in ("map", "own", "scope")}
                if "speed" in case:
                    more.update(speed=case["speed"], speed_default=6)
                m = galaxy_menu(**more) if case.get("galaxy") else pikmin_menu() if case.get("pikmin") else ctl_menu(**more)
                m.capture = case.get("capture", False)
                m.csel = case.get("sel", "A")
                view = {**m.view(), "title": "Kirby & The Amazing Mirror"}
                ours = kit.compose(kit.frame_base(page, info, pieces, gkit.get("header")), S, view, "retroarch", pieces, meta, ctl=ctl)
                theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, S), view))
                diff = sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                           + abs(ours[i + 2] - theirs[i + 2]) > 24)
                self.assertLess(diff, W * H // 300)


def galaxy_menu(**more):
    return ctl_menu(hold_game="galaxy", holds=dict(controls.HOLD_DEFAULTS["galaxy"]), port_file="",
                    hold_rows=[list(r) for r in controls.HOLD_ROWS["galaxy"]], **more)


def _private_mode(data_dir, accepted=True):
    """A saved store key (and the store's answer when accepted): private mode on (private_mode.enabled)."""
    from cartshelf import port_store
    assert port_store.save_key(data_dir, "someone/private-ports:" + "a" * 40)
    if accepted:
        (port_store.folder(data_dir) / "ok").write_text("1\n")
        port_store._changed()


def pikmin_menu(**more):
    return ctl_menu(hold_game="pikmin", holds=dict(controls.HOLD_DEFAULTS["pikmin"]), port_file="",
                    hold_rows=[list(r) for r in controls.HOLD_ROWS["pikmin"]], **more)


class Extras(unittest.TestCase):
    """The page under the drawing (G3 / G4): hold rows, pointer speed."""

    def test_down_from_the_drawing_reaches_the_holds_then_speed_then_reset(self):
        m = galaxy_menu(speed=6, speed_default=6)
        m.csel = "START"
        seen = []
        for _ in range(5):
            m.key(pad.DOWN)
            seen.append(m.csel)
        self.assertEqual(seen, ["hold:aim_face", "hold:aim_dpad", "hold:camera_dpad", "hold:collect_star_bits", "speed"])
        m.key(pad.DOWN)
        self.assertEqual(m.csel, "reset")
        self.assertEqual(m.view()["ctl"]["page"], "extra")
        m.key(pad.UP)
        self.assertEqual(m.csel, "speed")
        m.csel = "hold:aim_face"
        m.key(pad.UP)
        self.assertEqual(m.csel, "START")
        self.assertEqual(m.view()["ctl"]["page"], "main")

    def test_without_extras_reset_follows_the_drawing(self):
        m = ctl_menu()
        m.csel = "START"
        m.key(pad.DOWN)
        self.assertEqual(m.csel, "reset")
        self.assertEqual(m.view()["ctl"]["page"], "main")

    def test_a_hold_takes_only_shoulder_buttons_and_swaps(self):
        m = galaxy_menu()
        m.csel = "hold:aim_face"
        self.assertEqual(m.key(pad.A), ("capture", "hold:aim_face"))
        self.assertIsNone(m.key(pad.A))                  # not a shoulder button: still waiting
        act = m.key(pad.L2)
        self.assertEqual(act[1]["holds"], {"aim_face": "L2", "aim_dpad": "R2", "camera_dpad": "R1",
                                           "collect_star_bits": "NONE"})
        self.assertEqual(controls.hold_state(m.view()["ctl"], "aim_face"), ("L2", "rs"))

    def test_collect_star_bits_takes_r1_r2_or_none(self):
        m = galaxy_menu()
        m.csel = "hold:collect_star_bits"
        m.key(pad.A)
        self.assertIsNone(m.key(pad.L1))                 # not offered for this one
        self.assertEqual(m.view()["ctl"]["help"], "press_hold_none")
        holds = m.key(pad.R2)[1]["holds"]               # R2 was Aim standing still's: it can't hold "None", so a free button
        self.assertEqual(holds["collect_star_bits"], "R2")
        self.assertEqual(holds["aim_dpad"], "L1")
        m.key(pad.A)
        self.assertEqual(m.key(pad.R2)[1]["holds"]["collect_star_bits"], "NONE")     # its button again: none

    def test_speed_steps_and_stops_at_the_ends(self):
        m = galaxy_menu(speed=14, speed_default=6)
        m.csel = "speed"
        self.assertEqual(m.key(pad.RIGHT)[1]["speed"], 15)
        self.assertIsNone(m.key(pad.RIGHT))
        m.csel = "reset"
        act = m.key(pad.A)
        self.assertEqual((act[1]["speed"], act[1]["holds"]), (6, controls.HOLD_DEFAULTS["galaxy"]))
        self.assertIsNone(m.key(pad.A))                  # already as it was

    def test_port_file_is_what_the_port_sees(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = d / controls.PORT_FILE
        ctl = {"port_file": str(f), "holds": {"aim_face": "L1", "aim_dpad": "R2", "camera_dpad": "L2",
                                              "collect_star_bits": "NONE"}, "map": {"L1": "R1"},
               "speed": 130, "speed_kind": "galaxy"}
        self.assertTrue(controls.write_port_file(ctl))
        self.assertEqual(json.loads(f.read_text()), {"version": 1, "map": {"aim_face": "r1", "aim_dpad": "r2",
                                                                            "camera_dpad": "l2", "collect_star_bits": "none"},
                                                     "pointer_speed": 130})
        self.assertTrue(controls.write_port_file({"port_file": str(f), "holds": {}}))
        self.assertEqual(json.loads(f.read_text()), {"version": 1, "map": {}})     # "map" always there

    def test_hold_rows_only_when_the_port_reads_the_file(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        script = d / "Super Mario Galaxy (GalaxyQuest).sh"
        (d / controls.GALAXY_DIR).mkdir()
        self.assertIsNone(controls.hold_game("ports", str(script)))          # 154 / 155: no support file
        (d / controls.GALAXY_DIR / controls.SUPPORT_FILE).write_text(json.dumps(
            {"holds": ["aim_face", "aim_dpad", "camera_dpad"], "pointer_speed": {"min": 50, "max": 200, "step": 10,
                                                                                 "default": 100}}))
        self.assertEqual(controls.hold_game("ports", str(script)), "galaxy")
        got = controls.for_game(d, "ports:g", "ports", "Ports", str(script))
        self.assertEqual(got["holds"], {"aim_face": "R1", "aim_dpad": "R2", "camera_dpad": "L2"})   # only what it knows
        self.assertEqual((got["speed"], got["speed_kind"], got["speed_range"]), (100, "galaxy", [50, 200, 10, "%"]))
        ch = {**got, "speed": 150}
        controls.write_changes(str(d), ch)
        import cartshelf.ingame.kit as k
        (k.folder(d)).mkdir(parents=True, exist_ok=True)
        os.replace(d / controls.CHANGES, k.folder(d) / controls.CHANGES)
        self.assertTrue(controls.apply_changes(d))
        self.assertEqual(controls.for_game(d, "ports:g", "ports", "Ports", str(script))["speed"], 150)

    def test_pikmin_rows_only_in_private_mode(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "pikmin2").mkdir()
        (d / "pikmin2" / controls.SUPPORT_FILE).write_text(json.dumps({"version": 1, "holds": ["cstick_face", "dpad_dpad"]}))
        got = controls.for_game(d, "ports:Pikmin2.sh", "ports", "Ports", str(d / "Pikmin2.sh"))
        self.assertNotIn("hold_game", got)                    # no store key: a port like any other
        _private_mode(d, accepted=False)
        self.assertNotIn("hold_game", controls.for_game(d, "ports:Pikmin2.sh", "ports", "Ports", str(d / "Pikmin2.sh")))
        _private_mode(d)
        got = controls.for_game(d, "ports:Pikmin2.sh", "ports", "Ports", str(d / "Pikmin2.sh"))
        self.assertEqual(got["hold_game"], "pikmin")

    def test_galaxy_rows_need_no_private_mode(self):
        from cartshelf import private_mode
        self.assertTrue(private_mode.hold_rows_allowed("galaxy", None))
        self.assertFalse(private_mode.hold_rows_allowed("pikmin", None))

    def test_pikmin_rows_only_with_the_marker_and_no_slider(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        _private_mode(d)
        for script, folder in (("Pikmin.sh", "pikmin1"), ("Pikmin2.sh", "pikmin2")):
            with self.subTest(script=script):
                (d / folder).mkdir()
                self.assertIsNone(controls.hold_game("ports", str(d / script)))          # 17i / v9k: no marker, no rows
                (d / folder / controls.SUPPORT_FILE).write_text(json.dumps(
                    {"version": 1, "file": "cartshelf-controls.json", "holds": ["cstick_face", "dpad_dpad"]}))
                got = controls.for_game(d, "ports:" + script, "ports", "Ports", str(d / script))
                self.assertEqual(got["hold_game"], "pikmin")
                self.assertEqual(got["holds"], {"cstick_face": "L2", "dpad_dpad": "SELECT"})
                self.assertNotIn("speed", got)
                self.assertEqual(got["port_file"], str(d / folder / controls.PORT_FILE))
                self.assertTrue(controls.write_port_file({**got, "map": {"SELECT": "START"},
                                                          "holds": {"cstick_face": "SELECT", "dpad_dpad": "NONE"}}))
                self.assertEqual(json.loads((d / folder / controls.PORT_FILE).read_text()),
                                 {"version": 1, "map": {"cstick_face": "start", "dpad_dpad": "none"}})
        self.assertIsNone(controls.hold_port("ports", "/r/Pikmin Tools.sh"))

    def test_pikmin_hold_takes_select_and_says_the_button_loses_its_job(self):
        m = ctl_menu(hold_game="pikmin", holds={"cstick_face": "L2", "dpad_dpad": "SELECT"}, port_file="",
                     hold_rows=[list(r) for r in controls.HOLD_ROWS["pikmin"]])
        m.csel = "START"
        m.key(pad.DOWN)
        self.assertEqual(m.csel, "hold:cstick_face")
        self.assertEqual(m.view()["ctl"]["help"], "hold_loses")
        m.key(pad.A)
        self.assertEqual(m.view()["ctl"]["help"], "press_hold_pikmin")
        holds = m.key(pad.SELECT)[1]["holds"]
        self.assertEqual(holds, {"cstick_face": "SELECT", "dpad_dpad": "L2"})       # taken: the two swap
        m.key(pad.A)
        self.assertEqual(m.key(pad.SELECT)[1]["holds"]["cstick_face"], "NONE")     # its button again: none
        from cartshelf.ingame import look
        self.assertTrue(look.ctl_help_words("press_hold_pikmin").startswith("Press L1, R1, L2, R2 or SELECT"))

    def test_gptk_pointer_speed_found_changed_and_put_back(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        (d / "caseidol").mkdir()
        g = d / "caseidol" / "caseidol.gptk"
        g.write_text("back = esc\ndpad_mouse_step = 6\nmouse_scale = 512\n")
        script = d / "The Case of the Golden Idol.sh"
        script.write_text('GAMEDIR="/$directory/ports/caseidol"\n$GPTOKEYB "x" -c "$GAMEDIR/caseidol.gptk" &\n')
        self.assertEqual(controls.gptk_of(str(script)), str(g))
        got = controls.for_game(d, "ports:c", "ports", "Ports", str(script))
        self.assertEqual((got["speed"], got["speed_default"]), (6, 6))
        self.assertTrue(controls.set_gptk_speed(str(g), 11))
        self.assertIn("dpad_mouse_step = 11", g.read_text())
        self.assertIn("dpad_mouse_step = 6", Path(str(g) + controls.ORIG).read_text())
        got = controls.for_game(d, "ports:c", "ports", "Ports", str(script))
        self.assertEqual((got["speed"], got["speed_default"]), (11, 6))
        controls.set_gptk_speed(str(g), None)
        self.assertIn("dpad_mouse_step = 6", g.read_text())
        script.write_text('GAMEDIR="/$directory/ports/x"\n')
        self.assertEqual(controls.gptk_of(str(script)), "")

    def test_gptokeyb2_and_four_line_pointers(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        unciv = d / "unciv.gptk"
        unciv.write_text("[config]\ndeadzone_scale = 7\n\n[controls]\ndpad = mouse_movement\na = mouse_left\n")
        self.assertEqual(controls.gptk_speed(str(unciv)), 5)                  # gptokeyb's default
        controls.set_gptk_speed(str(unciv), 9)
        text = unciv.read_text()
        self.assertIn("[config]\ndpad_mouse_step = 9\ndeadzone_scale = 7", text)
        self.assertEqual(controls.gptk_speed(str(unciv)), 9)
        controls.set_gptk_speed(str(unciv), None)
        self.assertNotIn("dpad_mouse_step", unciv.read_text())
        blackout = d / "blackout.gptk"
        blackout.write_text("up = mouse_movement_up\ndown = mouse_movement_down\nleft = mouse_movement_left\n"
                            "right = mouse_movement_right\nback = esc\n")
        self.assertEqual(controls.gptk_speed(str(blackout)), 5)
        controls.set_gptk_speed(str(blackout), 7)
        self.assertTrue(blackout.read_text().endswith("back = esc\ndpad_mouse_step = 7\n"))
        plain = d / "isaac.gptk"
        plain.write_text("left_analog_up = up\nmouse_scale = 8000\n")
        self.assertIsNone(controls.gptk_speed(str(plain)))


class Wiring(unittest.TestCase):
    """The watcher and CartShelf around the tab: no layer without a mapping, the tab's change kept for CartShelf, the layer told."""

    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.data, True)
        kit.folder(self.data).mkdir(parents=True, exist_ok=True)

    def game(self, ctl):
        (kit.folder(self.data) / kit.GAME).write_text(json.dumps({"controls": ctl}), encoding="utf-8")

    def test_menu_cancels_a_button_pick(self):
        """Owner 12-19: B and the D-pad are real choices while a pick waits (how A became Up and Y became B on SP 1), so MENU
        (never remapped) cancels it, and the help line says so."""
        m = ctl_menu(map={}, key="ports:HK.sh", system="ports")
        m.csel = "A"
        m.key(pad.A)
        self.assertTrue(m.capture)
        self.assertIn("MENU cancels", m.view()["ctl"]["help"] and __import__("cartshelf.ingame.look", fromlist=["x"]).ctl_help_words(m.view()["ctl"]["help"]))
        self.assertTrue(m.ctl_cancel())
        self.assertFalse(m.capture)
        self.assertEqual(m.ctl["map"], {})
        self.assertFalse(m.ctl_cancel())                     # nothing waiting: MENU does nothing here
        from cartshelf.ingame import taps, watcher
        r = taps.TapRule()                                   # the watcher marks the cancelling press: no tap, the menu stays open
        r.feed(0.0, taps.MENU, 1)
        r.other = True
        r.feed(0.1, taps.MENU, 0)
        self.assertFalse(r.due(1.0))
        self.assertIn("rule.other = True", Path(watcher.__file__).read_text(encoding="utf-8"))
        m.key(pad.A)
        self.assertEqual(m.key(pad.B)[1]["map"], {"A": "B"})  # B is still a normal pick

    def test_reopening_the_menu_shows_the_change_and_keeps_it(self):
        """Owner 12-18/12-19 (Hollow Knight, SP 1): Reset / a new button worked, but the next opening showed the start-of-game
        orange rings again, closing it put them back on the layer, and the next change saved them again with it."""
        from cartshelf.ingame import watcher
        watcher._lazy()

        class FakeLayer:
            got = None

            def set_mapping(self, mp):
                self.got = mp
        w = watcher.Watcher(str(self.data), pad=object(), layer=FakeLayer())
        start = {"own": False, "map": {"A": "UP", "Y": "B"}, "scope": "game", "key": "ports:HK.sh", "system": "ports"}
        w.ctl_changed({**start, "map": {}})                  # Reset to default
        m = ctl_menu(**start)
        m.ctl = w.ctl_for_menu(start)                        # the next opening
        self.assertEqual(m.ctl["map"], {})
        w.layer_after(m)                                     # closed without a change: still the defaults on the layer
        self.assertEqual(w.layer.got, {})
        w.ctl_changed({**m.ctl, "map": {"R1": "A"}})         # then one new button
        self.assertEqual(w.ctl_for_menu(start)["map"], {"R1": "A"})
        self.assertTrue(controls.apply_changes(self.data))   # saved without the old rings
        self.assertEqual(controls.resolve(controls.load(self.data), "ports:HK.sh", "ports")[0], {"R1": "A"})
        self.assertEqual(w.ctl_for_menu({**start, "key": "ports:Other.sh"})["map"], {"A": "UP", "Y": "B"})   # another game: its own

    def test_no_layer_without_a_mapping_or_for_own_controls(self):
        from cartshelf.ingame import watcher
        for ctl in (None, {"own": False, "map": {}}, {"own": True, "map": {"A": "B"}}):
            with self.subTest(ctl=ctl):
                self.game(ctl)
                self.assertIsNone(watcher.start_layer(str(self.data)))

    def test_the_layer_runs_as_its_own_process(self):
        from cartshelf.ingame import remap, watcher
        self.game({"own": False, "map": {"A": "B"}})
        got = {}

        class Proc:
            pid = 4242

            def poll(self):
                return None

        def spawn(argv, **kw):
            got["argv"], got["kw"] = argv, kw
            (kit.folder(self.data) / remap.READY).write_text("/dev/input/event2")
            return Proc()
        layer = watcher.start_layer(str(self.data), spawn=spawn)
        self.assertEqual(layer.copy_path, "/dev/input/event2")
        self.assertIn("cartshelf.ingame.remap", got["argv"])
        self.assertTrue(got["kw"]["start_new_session"])               # (outlives the watcher)
        self.assertEqual(remap.read_map(str(self.data)), {"A": "B"})

    def test_a_layer_that_never_comes_up_leaves_the_real_pad(self):
        from cartshelf.ingame import watcher

        class Dead:
            pid = 4243

            def poll(self):
                return 1
        from unittest import mock
        self.game({"own": False, "map": {"A": "B"}})
        with mock.patch("cartshelf.ingame.remap.restore_missing") as fix:     # (never the real /dev here)
            self.assertIsNone(watcher.start_layer(str(self.data), spawn=lambda argv, **kw: Dead(), wait_s=0.2))
        fix.assert_called_once()

    def test_cartshelf_waits_only_when_there_is_a_mapping(self):
        from cartshelf.ingame import setting
        t = [0.0]

        def sleep(s):
            t[0] += s
        self.game({"own": False, "map": {}})
        self.assertFalse(setting.wait_layer(self.data, None, sleep=sleep, clock=lambda: t[0]))
        self.assertEqual(t[0], 0.0)
        self.game({"own": False, "map": {"A": "B"}})
        self.assertFalse(setting.wait_layer(self.data, None, wait_s=0.1, sleep=sleep, clock=lambda: t[0]))
        self.assertGreaterEqual(t[0], 0.1)
        (kit.folder(self.data) / setting.LAYER_READY).write_text("1")
        self.assertTrue(setting.wait_layer(self.data, None, sleep=sleep, clock=lambda: t[0]))

    def test_tab_change_saved_by_cartshelf_and_given_to_the_layer(self):
        from cartshelf.ingame import watcher
        watcher._lazy()

        class FakeLayer:
            got = None

            def set_mapping(self, mp):
                self.got = mp
        w = watcher.Watcher(str(self.data), pad=object(), layer=FakeLayer())
        ctl = {"own": False, "map": {"A": "B"}, "scope": "system", "key": "gba:K.gba", "system": "gba"}
        w.ctl_changed(ctl)
        m = ctl_menu(map={"A": "B"})
        w.layer_after(m)
        self.assertEqual(w.layer.got, {"A": "B"})
        self.assertTrue(controls.apply_changes(self.data))
        store = controls.load(self.data)
        self.assertEqual(controls.resolve(store, "gba:K.gba", "gba"), ({"A": "B"}, "system"))
        self.assertFalse(controls.apply_changes(self.data))      # once


if __name__ == "__main__":
    unittest.main()
