"""The in-game menu's rows and keys (cartshelf/ingame/menu.py) and RetroArch's states / commands (retroarch.py)."""
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame import menu, pad, retroarch  # noqa: E402


NOW = 10_000.0
SLOTS = [(1, NOW - 3 * 3600), (2, NOW - 12 * 60), (4, NOW - 30 * 60)]       # slot 2 is the newest by time


class Rows(unittest.TestCase):
    def test_rows_per_game_kind(self):
        """Owner: "do not show these options like load and save state for games that dont have states like ports": only a
        RetroArch game whose core can save states gets them; ports, standalone emulators and a no-states core get none."""
        sleep = ["sleep"] if menu.SLEEP else []
        self.assertEqual([r.key for r in menu.rows("retroarch", SLOTS, now=NOW)],
                         ["resume", "save", "load", "rewind", "brightness", "volume"] + sleep + ["ra_menu", "quit"])
        for kind, states in (("port", True), ("standalone", True), ("retroarch", False)):
            with self.subTest(kind=kind, states=states):
                ra = ["ra_menu"] if kind == "retroarch" else []      # RetroArch's own menu: any RetroArch game (owner 2026-12-18)
                self.assertEqual([r.key for r in menu.rows(kind, SLOTS, now=NOW, states=states)],
                                 ["resume", "brightness", "volume"] + sleep + ra + ["quit"])

    def test_sleep_only_when_shown(self):
        """The stopgap (2026-12-03): with SLEEP off no game kind offers Sleep (the power button still sleeps the SP)."""
        from unittest import mock
        with mock.patch.object(menu, "SLEEP", False):
            for kind in ("retroarch", "port", "standalone"):
                self.assertNotIn("sleep", [r.key for r in menu.rows(kind, SLOTS, now=NOW)])
        with mock.patch.object(menu, "SLEEP", True):
            for kind in ("retroarch", "port", "standalone"):
                keys = [r.key for r in menu.rows(kind, SLOTS, now=NOW)]
                self.assertEqual([k for k in keys if k != "ra_menu"][-2:], ["sleep", "quit"])
        load = next(r for r in menu.rows("retroarch", [], now=NOW) if r.key == "load")
        self.assertTrue(load.off)                                   # a game that can, with no state yet: "None yet", passed over
        self.assertEqual(load.right, "None yet")

    def test_slots_start_on_the_newest_and_new_slot_is_one_right(self):
        """Owner: "Newest slot" (Save starts there; "New slot" one press Right); Load starts on the slot loaded last, else the
        newest; each Load choice shows its own age."""
        rows = {r.key: r for r in menu.rows("retroarch", SLOTS, now=NOW)}
        save, load = rows["save"], rows["load"]
        self.assertEqual(save.value, 2)
        self.assertEqual([w for _, w in save.options], ["Slot 1", "Slot 2", "Slot 4", "New slot"])
        self.assertEqual(save.options[-1][0], 5)                    # the next number, as RetroArch's own MENU + Y makes
        self.assertEqual(load.value, 2)
        self.assertEqual([w for _, w in load.options], ["Slot 1  ·  3 h ago", "Slot 2  ·  12 min ago", "Slot 4  ·  30 min ago"])
        self.assertEqual({r.key: r for r in menu.rows("retroarch", SLOTS, now=NOW, last_loaded=4)}["load"].value, 4)
        none = {r.key: r for r in menu.rows("retroarch", [], now=NOW)}["save"]
        self.assertEqual((none.value, [w for _, w in none.options]), (1, ["New slot"]))
        m = menu.Menu(menu.rows("retroarch", SLOTS, now=NOW))
        m.sel = 1
        self.assertEqual(m.view()["rows"][1]["words"], "< Slot 2 >")         # chosen: the arrows (mock-up)
        self.assertEqual(m.key(pad.RIGHT), ("slot", "save", 4))
        self.assertEqual(m.key(pad.RIGHT), ("slot", "save", 5))
        self.assertEqual(m.view()["rows"][1]["words"], "< New slot >")
        self.assertIsNone(m.key(pad.RIGHT))                                   # the end
        self.assertEqual(m.key(pad.A), "save")
        self.assertEqual(m.value_of("save"), 5)
        m.sel = 2
        self.assertEqual(m.key(pad.LEFT), ("slot", "load", 1))
        self.assertEqual(m.view()["rows"][2]["words"], "< Slot 1  ·  3 h ago >")
        self.assertEqual(m.key(pad.A), "load")

    def test_moving_wraps_and_skips_what_means_nothing(self):
        m = menu.Menu(menu.rows("retroarch", [], now=NOW))
        m.key(pad.UP)
        self.assertEqual(m.row.key, "quit")                          # Up from Resume: Quit game (mock-up press counts)
        m.key(pad.DOWN)
        m.key(pad.DOWN)
        self.assertEqual(m.row.key, "save")
        m.key(pad.DOWN)
        self.assertEqual(m.row.key, "rewind")                        # Load state (None yet) passed over

    def test_rewind_and_retroarch_menu(self):
        """Owner's pick A (2026-12-18): Rewind = how far back (5 / 10 / 30 s), A goes back; while RetroArch runs without rewind, its
        "Off" row turns it on for the next start. RetroArch menu opens RetroArch's own settings."""
        m = menu.Menu(menu.rows("retroarch", SLOTS, now=NOW))
        m.sel = [r.key for r in m.rows].index("rewind")
        self.assertEqual(m.view()["rows"][m.sel]["words"], "< 10 seconds >")
        self.assertEqual(m.key(pad.RIGHT), ("slot", "rewind", 30))
        self.assertIsNone(m.key(pad.RIGHT))
        self.assertEqual(m.key(pad.A), "rewind")
        self.assertEqual(m.value_of("rewind"), 30)
        off = menu.Menu(menu.rows("retroarch", SLOTS, now=NOW, rewind=False))
        off.sel = [r.key for r in off.rows].index("rewind")
        self.assertEqual((off.row.right, off.row.help), ("Off", menu.HELP["rewind_off"]))
        self.assertIsNone(off.key(pad.RIGHT))
        self.assertEqual(off.key(pad.A), "rewind_on")
        self.assertNotIn("rewind", [r.key for r in menu.rows("retroarch", SLOTS, now=NOW, rewind=None)])   # PS1, N64 ...
        off.sel = [r.key for r in off.rows].index("ra_menu")
        self.assertEqual(off.key(pad.A), "ra_menu")
        for words in menu.HELP.values():                                     # two lines at most: 9 rows above the hints
            from cartshelf.ingame import kit  # noqa: F401
            self.assertLessEqual(len(words), 110, words)

    def test_actions_and_the_quit_asked_on_its_row(self):
        m = menu.Menu(menu.rows("retroarch", SLOTS, now=NOW))
        self.assertEqual(m.key(pad.A), "resume")
        self.assertEqual(m.key(pad.B), "resume")
        m.key(pad.DOWN)
        self.assertEqual(m.key(pad.A), "save")
        m.key(pad.DOWN)
        self.assertEqual(m.key(pad.A), "load")
        m.sel = len(m.rows) - 1
        self.assertIsNone(m.key(pad.A))                               # asks first, on the row itself
        self.assertEqual(m.row.right, menu.AGAIN)
        self.assertEqual(m.key(pad.A), "quit")
        m2 = menu.Menu(menu.rows("port"))
        m2.sel = len(m2.rows) - 1
        m2.key(pad.A)
        m2.key(pad.UP)                                                # moving away takes the question back
        self.assertEqual(m2.rows[-1].right, "Back to CartShelf")
        m2.key(pad.DOWN)
        self.assertIsNone(m2.key(pad.A))
        self.assertEqual(m2.key(pad.A), "quit")

    def test_sliders(self):
        m = menu.Menu(menu.rows("port", brightness=5, volume=50))
        m.key(pad.DOWN)
        self.assertEqual(m.key(pad.LEFT), ("set", "brightness", 1))       # 1 % is the last step down, after 5 %
        self.assertIsNone(m.key(pad.LEFT))
        self.assertEqual(m.key(pad.RIGHT), ("set", "brightness", 5))
        m.key(pad.DOWN)
        self.assertEqual(m.key(pad.RIGHT), ("set", "volume", 55))
        self.assertIsNone(m.key(pad.A))                                    # A on a slider does nothing
        self.assertEqual([menu.light_step(v, -1) for v in (100, 52, 10, 6, 5, 1)], [95, 50, 5, 5, 1, 1])
        self.assertEqual([menu.light_step(v, 1) for v in (1, 4, 5, 98, 100)], [5, 5, 10, 100, 100])
        self.assertEqual([menu.sound_step(v, -1) for v in (0, 3, 5, 52)], [0, 0, 0, 50])
        self.assertEqual([menu.sound_step(v, 1) for v in (0, 3, 98, 100)], [5, 5, 100, 100])

    def test_the_view_is_plain_data(self):
        import json
        v = menu.Menu(menu.rows("retroarch", SLOTS, now=NOW)).view()
        self.assertEqual(json.loads(json.dumps(v))["rows"][2]["words"], "Slot 2  ·  12 min ago")


class States(unittest.TestCase):
    def setUp(self):
        self.saves = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.saves, True)
        (self.saves / "gba").mkdir()

    def touch(self, name, t):
        p = self.saves / "gba" / name
        p.write_bytes(b"x")
        os.utime(p, (t, t))

    def test_the_newest_state_is_the_one_load_state_loads(self):
        stem = "Kirby & The Amazing Mirror (USA)"
        self.touch(f"{stem}.state.auto", 5000)          # RetroArch's own on quit: not a manual state
        self.touch(f"{stem}.state1", 1000)
        self.touch(f"{stem}.state3", 3000)
        self.touch(f"{stem}.state3.png", 9000)
        self.touch(f"{stem}.state", 2000)
        self.touch("Other.state9", 9999)
        got = retroarch.newest_state("gba", f"/userdata/roms/gba/{stem}.gba", saves=str(self.saves))
        self.assertEqual(got, (f"{stem}.state3", 3000))
        self.assertIsNone(retroarch.newest_state("gba", "/x/None.gba", saves=str(self.saves)))
        self.assertIsNone(retroarch.newest_state("snes", "/x/a.sfc", saves=str(self.saves)))

    def test_the_slots_on_the_card(self):
        stem = "Kirby & The Amazing Mirror (USA)"
        for name, t in ((f"{stem}.state", 100), (f"{stem}.state4", 400), (f"{stem}.state4.png", 999), (f"{stem}.state.auto", 999),
                        (f"{stem}.state12", 1200), ("Other.state3", 5)):
            self.touch(name, t)
        self.assertEqual(retroarch.slots("gba", f"/r/{stem}.gba", saves=str(self.saves)), [(0, 100), (4, 400), (12, 1200)])
        self.assertEqual(retroarch.slots("snes", "/r/x.sfc", saves=str(self.saves)), [])

    def test_slot_commands(self):
        """RetroArch 1.22.2: LOAD_STATE_SLOT n exists, SAVE_STATE_SLOT doesn't. A save steps down past every slot (it stops at
        -1), then up: to slot - 1 with savestate_auto_index (SAVE_STATE moves one up first), to the slot itself without."""
        self.assertEqual(retroarch.load_from(2), ["LOAD_STATE_SLOT 2"])
        down = ["STATE_SLOT_MINUS"] * (5 + 1 + retroarch.DOWN_EXTRA)
        self.assertEqual(retroarch.save_to(4, top=5), down + ["STATE_SLOT_PLUS"] * 4 + ["SAVE_STATE"])
        self.assertEqual(retroarch.save_to(4, top=5, auto_index=False), down + ["STATE_SLOT_PLUS"] * 5 + ["SAVE_STATE"])
        self.assertEqual(retroarch.save_to(1)[-2:], ["STATE_SLOT_PLUS", "SAVE_STATE"])

    def test_paced_steps_land_on_the_slot_whatever_retroarch_was_on(self):
        """The fake takes commands as RetroArch 1.22.2 really does (one press a frame, counted on a new press: tests/
        fake_retroarch.py). Paced, every save lands on its slot: from any slot RetroArch was on, with auto-index on or off,
        at 60 / 30 / 27 frames a second, wherever the frames fall."""
        from tests.fake_retroarch import RealisticRA
        for auto in (True, False):
            for fps in (60, 30, 27):
                for start in (-1, 0, 2, 5, 8):
                    for slot, top in ((1, 5), (3, 5), (6, 5), (0, 2)):
                        if start > max(top, slot) + retroarch.DOWN_EXTRA:
                            continue                       # (beyond the steps down: the known limit, DOWN_EXTRA)
                        for phase in (0.0, 0.3, 0.7):
                            with self.subTest(auto=auto, fps=fps, start=start, slot=slot, phase=phase):
                                ra = RealisticRA(slot=start, auto_index=auto, frame=1 / fps, phase=phase / fps)
                                self.assertTrue(retroarch.send_paced(ra, retroarch.save_to(slot, top, auto_index=auto)))
                                ra.wait(0.2)
                                self.assertEqual(ra.saved, [slot])

    def test_the_old_way_misses_the_slot_and_the_fake_shows_it(self):
        """G3c (2026-12-04): sent 2 ms apart, the steps merge into one press each: Save of slot 1 from slot 2 wrote slot 3 or 4."""
        from tests.fake_retroarch import RealisticRA
        ra = RealisticRA(slot=2)
        self.assertTrue(retroarch.send_paced(ra, retroarch.save_to(1, top=0), step=0.002))
        ra.wait(0.2)
        self.assertIn(ra.saved, ([3], [4]))

    def test_auto_index_from_retroarch_s_config(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        (d / "a.cfg").write_text('video_driver = "gl"\nsavestate_auto_index = "true"\n')
        (d / "b.cfg").write_text("savestate_auto_index = false\n")
        self.assertTrue(retroarch.auto_index([str(d / "a.cfg")]))
        self.assertFalse(retroarch.auto_index([str(d / "a.cfg"), str(d / "b.cfg")]))     # (an appended one wins)
        self.assertTrue(retroarch.auto_index([str(d / "none.cfg")]))                     # (unknown: Knulli's default)
        self.assertFalse(retroarch.auto_index([], default=False))
        argv = ["/usr/bin/retroarch", "-L", "core.so", "--config", "/c/main.cfg", "--appendconfig", "/c/x.cfg|/c/y.cfg"]
        self.assertEqual(retroarch.config_paths(argv), ["/c/main.cfg", "/c/x.cfg", "/c/y.cfg"])
        from unittest import mock
        with mock.patch.object(retroarch, "CONFIGS", (str(d / "a.cfg"), str(d / "none.cfg"))):
            self.assertEqual(retroarch.config_paths(["/usr/bin/retroarch", "-L", "c.so"]), [str(d / "a.cfg")])

    def test_which_state_file_changed(self):
        from tests.fake_retroarch import RealisticRA
        stem = "Kirby"
        self.touch(f"{stem}.state1", 100)
        self.touch(f"{stem}.state1.png", 100)
        self.touch(f"{stem}.state.auto", 100)
        before = retroarch.state_files("gba", f"/r/{stem}.gba", saves=str(self.saves))
        self.assertEqual(list(before), [1])
        ra = RealisticRA()
        self.assertEqual(retroarch.written_slots(ra, "gba", f"/r/{stem}.gba", before, saves=str(self.saves), limit=1.0), [])
        self.assertAlmostEqual(ra.t, 1.0, places=6)                     # (looked for 1 s on RetroArch's clock, then gave up)
        self.touch(f"{stem}.state", 500)
        self.touch(f"{stem}.state1", 600)
        self.assertEqual(retroarch.written_slots(ra, "gba", f"/r/{stem}.gba", before, saves=str(self.saves)), [0, 1])

    def test_which_cores_can_save_states(self):
        info = self.saves / "info"
        info.mkdir()
        (info / "mgba_libretro.info").write_text('display_name = "mGBA"\nsavestate = "true"\n')
        (info / "nostates_libretro.info").write_text('display_name = "X"\nsavestate = "false"\n')
        (info / "feats_libretro.info").write_text('savestate_features = "deterministic"\n')
        (info / "nofeats_libretro.info").write_text('savestate_features = "null"\n')
        dirs = (str(info),)
        for core, can in (("mgba", True), ("nostates", False), ("feats", True), ("nofeats", False), ("missing", True)):
            with self.subTest(core=core):
                self.assertEqual(retroarch.core_has_states(f"/usr/lib/libretro/{core}_libretro.so", dirs), can)

    def test_age_words(self):
        self.assertEqual([retroarch.age_words(None), retroarch.age_words(100, 130), retroarch.age_words(0, 12 * 60 + 5),
                          retroarch.age_words(0, 3 * 3600 + 9), retroarch.age_words(0, 86400 + 1), retroarch.age_words(0, 5 * 86400)],
                         ["None yet", "Just now", "12 min ago", "3 h ago", "1 day ago", "5 days ago"])

    def test_commands_over_udp(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))
        port, got = srv.getsockname()[1], []
        self.addCleanup(srv.close)

        def answer():
            for _ in range(2):
                data, addr = srv.recvfrom(4096)
                got.append(data.decode())
                if data.startswith(b"GET_STATUS"):
                    srv.sendto(b"GET_STATUS PLAYING game_boy_advance,Kirby,crc32=1", addr)
        th = threading.Thread(target=answer, daemon=True)
        th.start()
        self.assertEqual(retroarch.command("SAVE_STATE", port=port), "")
        self.assertIn("PLAYING", retroarch.command("GET_STATUS", answer=True, port=port))
        th.join(2)
        self.assertEqual(got, ["SAVE_STATE", "GET_STATUS"])
        t = time.monotonic()
        self.assertIsNone(retroarch.command("GET_STATE_SLOT", answer=True, timeout=0.2, port=port))   # never answers on 1.22.2
        self.assertLess(time.monotonic() - t, 1.5)


if __name__ == "__main__":
    unittest.main()
