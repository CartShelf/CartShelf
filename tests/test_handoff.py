"""Close CartShelf while playing (owner, 2026-11-29, option #2; cartshelf/handoff.py): the gates, the files the start loop runs, the
way back (where the user was, the play time without sleep, a failed game), remote launches, and everything else as before."""
import json
import os
import shlex
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import handoff, launcher, rom_setup  # noqa: E402

ON = {"CARTSHELF_HANDOFF": "1"}


class Gates(unittest.TestCase):
    def cfg(self, **kw):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        return SimpleNamespace(data_dir=Path(d), game_memory="exit", dry_run=False, demo=False, profile="rg34xx-sp", **kw)

    def test_every_gate(self):
        cfg = self.cfg()
        self.assertEqual(handoff.mode(cfg, ON), "exit")
        self.assertEqual(handoff.mode(cfg, {}), "stay")                                     # an old start script
        self.assertEqual(handoff.mode(cfg, {"CARTSHELF_HANDOFF": "0"}), "stay")             # the loop's fallback start
        for key, value in (("game_memory", "stay"), ("dry_run", True), ("profile", "desktop-dev"), ("profile", "pc"),
                           ("profile", "android")):
            with self.subTest(key=key, value=value):
                other = self.cfg()
                setattr(other, key, value)
                self.assertEqual(handoff.mode(other, ON), "stay")
        (cfg.data_dir / handoff.OFF).write_text("")
        self.assertEqual(handoff.mode(cfg, ON), "stay")                                     # CartShelf didn't come back once

    def test_background_jobs_keep_it_open(self):
        app = SimpleNamespace(job=None, scanning=None, _quiet=None, _bg=None)
        self.assertIsNone(handoff.busy(app))
        for attrs, why in (({"_quiet": {"done": False}}, "background rescan"), ({"scanning": object()}, "rescan"),
                           ({"_bg": {"finished": False, "label": "Connecting to Wi-Fi"}}, "Connecting to Wi-Fi"),
                           ({"job": SimpleNamespace(is_alive=lambda: True)}, "art download")):
            with self.subTest(why=why):
                self.assertEqual(handoff.busy(SimpleNamespace(**{**vars(app), **attrs})), why)
        stop = threading.Event()
        t = threading.Thread(target=stop.wait, name="device-job", daemon=True)
        t.start()
        self.addCleanup(stop.set)
        self.assertEqual(handoff.busy(app), "device-job")

    def test_played_leaves_sleep_and_other_boots_out(self):
        record = {"place": {"awake": 100.0, "boot": "B1"}, "result": {"code": 0, "start": 4000.0, "end": 5000.0}}
        secs, end = handoff.played(record, now_mono=400.0, now_up=5003.0, boot="B1")
        self.assertAlmostEqual(secs, 297.0)                      # monotonic: launch -> game end; the 3 s restart left out
        self.assertEqual(handoff.played(record, now_mono=400.0, now_up=5003.0, boot="B2"), (None, None))
        self.assertEqual(handoff.played({"place": record["place"], "result": {}}, 400.0, 5003.0, "B1"), (None, None))

    def test_the_script_is_the_exact_command_with_the_games_environment(self):
        cmd = ["emulatorlauncher", "-system", "ports", "-rom", "/userdata/roms/ports/It's Fine (PC).sh", "-p1index", "0"]
        text = handoff._script(cmd)
        self.assertTrue(text.startswith("#!/bin/bash\n"))
        self.assertIn("exec " + " ".join(shlex.quote(a) for a in cmd) + "\n", text)
        for key in launcher.DEVICE_ENV:
            self.assertIn(f"export {key}=", text)
        self.assertIn('[ "$HOME" = / ]', text)                    # HOME=/ counts as missing (launcher.game_env)
        self.assertNotIn("\r", text)

    def test_the_row(self):
        app = SimpleNamespace(cfg=SimpleNamespace(game_memory="exit", data_dir=Path(tempfile.mkdtemp())))
        item = handoff.setting_item(app)
        self.assertEqual(item.label, "While playing")
        self.assertEqual([o[1] for o in item.options], ["Close CartShelf", "Stay open"])
        self.assertEqual(item.help, handoff.SETTING_HELP["exit"])
        item.set("stay")
        self.assertEqual(app.cfg.game_memory, "stay")
        self.assertEqual(item.help, handoff.SETTING_HELP["stay"])
        self.assertEqual(json.loads((app.cfg.data_dir / "config.json").read_text())["game_memory"], "stay")


class PerGame(unittest.TestCase):
    """START > This game > While playing (owner 2026-12-01): a game's own choice over the global one, saved in config.json."""

    def cfg(self, value="exit", own=None):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, True))
        return SimpleNamespace(data_dir=d, game_memory=value, game_memory_games=dict(own or {}), dry_run=False, demo=False,
                               profile="rg34xx-sp")

    def test_the_games_choice_wins_over_the_global_one(self):
        sts2, other = SimpleNamespace(key="ports:Slay the Spire 2.sh"), SimpleNamespace(key="gba:Amber.gba")
        cfg = self.cfg("stay", {sts2.key: "exit"})                 # the owner's example: Stay open, but StS2 closes CartShelf
        self.assertEqual(handoff.mode(cfg, ON, game=sts2), "exit")
        self.assertEqual(handoff.mode(cfg, ON, game=other), "stay")    # Default: the global one
        self.assertEqual(handoff.mode(cfg, ON), "stay")
        cfg = self.cfg("exit", {sts2.key: "stay"})
        self.assertEqual(handoff.mode(cfg, ON, game=sts2), "stay")
        self.assertEqual(handoff.mode(cfg, ON, game=other), "exit")
        self.assertEqual(handoff.mode(cfg, {}, game=SimpleNamespace(key=sts2.key)), "stay")   # every other gate still counts
        off = self.cfg("stay", {sts2.key: "exit"})
        (off.data_dir / handoff.OFF).write_text("")
        self.assertEqual(handoff.mode(off, ON, game=sts2), "stay")

    def test_damaged_or_old_entries_mean_default(self):
        game = SimpleNamespace(key="gba:Amber.gba")
        for own in ({game.key: "maybe"}, {game.key: None}, {game.key: 1}):
            with self.subTest(own=own):
                cfg = self.cfg("stay", own)
                self.assertEqual(handoff.game_choice(cfg, game), "")
                self.assertEqual(handoff.mode(cfg, ON, game=game), "stay")
        cfg = self.cfg("exit")
        cfg.game_memory_games = ["not", "a", "dict"]
        self.assertEqual(handoff.chosen(cfg, game), "exit")
        cfg.game_memory = "nonsense"
        self.assertEqual(handoff.chosen(cfg, game), "exit")       # an unknown global value: the default

    def test_set_saves_per_game_and_default_removes_it(self):
        cfg = self.cfg("exit", {"gba:Old.gba": "stay"})
        game = SimpleNamespace(key="ports:Slay the Spire 2.sh")
        handoff.set_game(cfg, game, "stay")
        saved = json.loads((cfg.data_dir / "config.json").read_text())[handoff.GAMES]
        self.assertEqual(saved, {"gba:Old.gba": "stay", game.key: "stay"})       # the other game's choice kept
        self.assertEqual(cfg.game_memory_games, saved)
        handoff.set_game(cfg, game, "")
        self.assertEqual(json.loads((cfg.data_dir / "config.json").read_text())[handoff.GAMES], {"gba:Old.gba": "stay"})

    def test_it_comes_back_after_a_restart(self):
        from cartshelf.config import load_config
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, True))
        (tmp / "roms").mkdir()
        cfg = load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True, profile="rg34xx-sp")
        game = SimpleNamespace(key="gba:Amber.gba")
        handoff.set_game(cfg, game, "stay")
        again = load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True, profile="rg34xx-sp")
        self.assertEqual(handoff.game_choice(again, game), "stay")

    def test_the_row(self):
        game = SimpleNamespace(key="ports:Slay the Spire 2.sh")
        app = SimpleNamespace(cfg=self.cfg("stay"))
        item = handoff.game_item(app, game)
        self.assertEqual(item.label, "While playing")
        self.assertEqual(item.options, [("", "Default: Stay open"), ("exit", "Close CartShelf"), ("stay", "Stay open")])
        self.assertIn("now: Stay open", item.help)
        item.load()
        self.assertEqual(item.value, "")
        item.change("exit")
        self.assertEqual(handoff.game_choice(app.cfg, game), "exit")
        self.assertEqual(handoff.mode(app.cfg, ON, game=game), "exit")
        app.cfg.game_memory = "exit"                             # the global one changes: Default says so next time
        self.assertEqual(handoff.game_item(app, game).options[0], ("", "Default: Close CartShelf"))


class Launches(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for sid, names in (("gba", ("Amber.gba", "Comet.gba", "Moss.gba")), ("snes", ("Harbor.sfc",))):
            (self.base / "roms" / sid).mkdir(parents=True)
            for n in names:
                (self.base / "roms" / sid / n).write_bytes(b"x")
        for p in (mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch("time.strftime", lambda f, *a: "12:34")):
            p.start()
            self.addCleanup(p.stop)

    def make(self, env, profile="rg34xx-sp"):
        from cartshelf.app import App
        from cartshelf.config import load_config
        with mock.patch.dict(os.environ, env):
            app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=False, windowed=True, scale=1,
                                  profile=profile), headless=True)
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        app.cfg.animations = False
        return app

    def at(self, app, sid="gba", i=1):
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.set_index(i)
        app.cam = float(i)
        app.update(1 / 60, 0)
        app.render()

    def launch(self, app, cmd=("emulatorlauncher", "-system", "gba", "-rom", "x.gba", "-p1index", "0")):
        ran = []
        with mock.patch.dict(os.environ, ON), mock.patch.object(launcher, "plan", return_value=list(cmd)), \
                mock.patch.object(launcher, "run", lambda c: (ran.append(c), (True, ""))[1]):
            app.launch(app.game)
        return ran

    def test_a_launch_hands_the_game_over_and_ends(self):
        app = self.make(ON)
        self.at(app)
        game, home = app.game, app.shelves[app.home_i].id
        ran = self.launch(app)
        self.assertEqual(ran, [])                                              # not run here
        self.assertEqual((app.exit_code, app.running), (handoff.EXIT, False))
        self.assertIsNotNone(app.loading)                                      # the loading picture until it ends
        h = self.base / "data" / "handoff"
        place = json.loads((h / "place.json").read_text())
        self.assertEqual((place["game"], place["mode"], place["shelf"], place["home"]), (game.key, "shelf", "gba", home))
        self.assertIn("-p1index", (h / "run.sh").read_text())
        self.assertNotIn("-p1index", (h / "plain.sh").read_text())
        magic, w, ht, stamp = handoff.FRAME_HEAD.unpack_from((h / handoff.FRAME).read_bytes())
        self.assertEqual((magic, (w, ht), stamp), (handoff.FRAME_MAGIC, app.canvas.get_size(), place["wall"]))
        self.assertIn("mem", place)                                            # MemAvailable as CartShelf closed (None off Linux)
        self.assertFalse((h / "remote").exists())
        self.assertIn(game.key, app.state.recents)                             # what a launch saves, saved

    def test_a_launch_asks_for_this_games_choice(self):
        app = self.make(ON)
        self.at(app)
        handoff.set_game(app.cfg, app.game, "stay")              # this game: Stay open, the global one Close CartShelf
        ran = self.launch(app)
        self.assertEqual(len(ran), 1)                            # inside CartShelf
        self.assertEqual((app.exit_code, app.running), (0, True))
        self.assertFalse((self.base / "data" / "handoff" / "run.sh").exists())
        other = self.make(ON)
        self.at(other)
        other.cfg.game_memory = "stay"
        handoff.set_game(other.cfg, other.game, "exit")          # the other way round: handed over
        self.assertEqual(self.launch(other), [])
        self.assertEqual((other.exit_code, other.running), (handoff.EXIT, False))

    def test_it_stays_open_without_the_loop_with_a_job_or_set_to_stay(self):
        for why in ("no loop", "job", "stay", "pc"):
            with self.subTest(why=why):
                app = self.make({} if why == "no loop" else ON, profile="desktop-dev" if why == "pc" else "rg34xx-sp")
                self.at(app)
                if why == "job":
                    app._quiet = {"done": False}
                if why == "stay":
                    app.cfg.game_memory = "stay"
                with mock.patch.dict(os.environ, {} if why == "no loop" else ON):
                    ran = []
                    with mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                            mock.patch.object(launcher, "run", lambda c: (ran.append(c), (True, ""))[1]):
                        app.launch(app.game)
                self.assertEqual(len(ran), 1)                                  # inside CartShelf, as before (option #1)
                self.assertEqual(app.exit_code, 0)
                self.assertTrue(app.running)

    def test_a_remote_launch_says_started_and_leaves_exited_to_the_loop(self):
        app = self.make(ON)
        self.at(app)
        app.remote_dir = self.base / "tmp"
        app.remote_dir.mkdir()
        (app.remote_dir / "cartshelf_launch").write_text(str(app.game.path))
        with mock.patch.dict(os.environ, ON), mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                mock.patch.object(launcher, "run", side_effect=AssertionError("ran inside")):
            app.check_remote_launch(10.0)
        self.assertEqual((app.remote_dir / "cartshelf_launch.result").read_text(), f"started {app.game.path}\n")
        self.assertTrue((self.base / "data" / "handoff" / "remote").exists())

    def back(self, code=0, end=5000.0, extra=""):
        """Hand a game over, then start CartShelf again as the loop does after it. self.frame / self.place: what the handoff left."""
        first = self.make(ON)
        self.at(first, "gba", 2)
        key = first.game.key
        self.launch(first)
        first.renderer.art.stop(10.0)
        h = self.base / "data" / "handoff"
        (h / "result").write_text(f"code={code} start={end - 300} end={end}{extra}\n")
        (h / "run.sh").unlink()
        place = json.loads((h / "place.json").read_text())
        self.frame, self.place = (h / handoff.FRAME).read_bytes(), place
        with mock.patch.object(handoff, "uptime", return_value=end + 2.0), mock.patch.object(handoff, "boot_id", return_value=place["boot"]), \
                mock.patch("cartshelf.awake.now", return_value=place["awake"] + 302.0):
            app = self.make({**ON, "CARTSHELF_AFTER_GAME": "1"})
        return app, key

    def test_back_where_the_user_was_with_the_play_time(self):
        app, key = self.back()
        self.assertEqual((app.mode, app.shelf.id, app.game.key), ("shelf", "gba", key))
        self.assertAlmostEqual(app.state.play_secs(key), 300.0, delta=1.0)    # launch -> game end, not the restart
        self.assertIsNone(app._quiet)                                          # no rescan on the way back
        self.assertIsNone(app.loading)
        h = self.base / "data" / "handoff"
        self.assertFalse((h / "place.json").exists() or (h / "result").exists())
        self.assertFalse((h / handoff.SHOWN).exists())
        app.update(1 / 60, 0)
        app.render()
        self.assertTrue((h / handoff.SHOWN).exists())                          # the start loop stops waiting (cartshelf-loop.sh)

    def test_a_failed_game_shows_why(self):
        app, key = self.back(code=1)
        self.assertEqual(app.loading["error"], "Emulator exited with code 1")
        self.assertEqual(app.state.play_secs(key), 0)

    def test_a_game_closed_with_menu_start_comes_back_quietly_as_a_normal_quit(self):
        """Owner 2026-11-30: "Quiet, no message" ("why do we need a message?")."""
        normal, key0 = self.back(code=0)
        quiet = (normal.loading, normal.toast, normal.fx.get("eject", normal.t, key0) is not None)
        normal.renderer.art.stop(10.0)
        with self.assertLogs("cartshelf.handoff", "INFO") as logs:
            app, key = self.back(code=143, extra=" forced=1")             # (Knulli's MENU + START double press: TERM)
        self.assertIsNone(app.loading)                                     # no "Emulator exited with code 143"
        self.assertIsNone(app.toast)                                       # no message at all
        self.assertEqual((app.loading, app.toast, app.fx.get("eject", app.t, key) is not None), quiet)   # as a normal quit
        self.assertAlmostEqual(app.state.play_secs(key), 300.0 + 300.0, delta=2.0)   # (counted, on top of the first return's)
        self.assertIn("exit code 143 (closed with MENU + START)", "\n".join(logs.output))   # the log still says it
        from cartshelf import launcher as launcher_mod
        self.assertEqual(launcher_mod.LAST_EXIT[0], 143)
        self.assertFalse(hasattr(handoff, "FORCED_NOTE"))

    def test_a_normal_start_ignores_an_old_record(self):
        self.back()
        app = self.make(ON)                                                    # no CARTSHELF_AFTER_GAME: a power-on
        self.assertIsNone(app._after)
        app.update(1 / 60, 0)
        app.render()
        self.assertFalse((self.base / "data" / "handoff" / handoff.SHOWN).exists())   # nobody waits for it

    def test_the_loop_hears_of_the_first_frame_even_without_the_games_record(self):
        """A missing or damaged place.json: CartShelf starts as at a power-on, and the loop (cartshelf-loop.sh) must not end it."""
        app = self.make({**ON, "CARTSHELF_AFTER_GAME": "1"})
        self.assertIsNone(app._after)
        h = self.base / "data" / "handoff"
        self.assertFalse((h / handoff.SHOWN).exists())
        app.update(1 / 60, 0)
        app.render()
        self.assertTrue((h / handoff.SHOWN).exists())

    def test_the_first_frame_reaches_the_loop_through_ram_even_when_the_card_cant_be_written(self):
        """Manager 2026-12-03 (d): card full or read-only: the loop's file in /tmp is still written, so it doesn't end CartShelf."""
        ram = self.base / "tmp" / "cartshelf_first_frame"
        ram.parent.mkdir()
        app = self.make({**ON, "CARTSHELF_AFTER_GAME": "1", "CARTSHELF_FIRST_FRAME": str(ram)})
        self.assertEqual(app._loop_waits, str(ram))
        h = self.base / "data" / "handoff"
        h.parent.mkdir(parents=True, exist_ok=True)
        if h.is_dir():
            shutil.rmtree(h)
        h.write_text("a file where the handoff folder should be: nothing can be written there")
        with self.assertLogs("cartshelf.handoff", "WARNING"):
            app.update(1 / 60, 0)
            app.render()
        self.assertTrue(ram.exists())
        self.assertFalse(handoff.shown(app.cfg, ""))                           # (neither place: the loop would end it; never here)

    def test_a_game_inside_cartshelf_before_the_first_frame_tells_the_loop_first(self):
        """Manager 2026-12-03 (b): the loop's wait never runs through a game. A remote launch is read in update(), which comes before
        the first render: a game set to stay inside CartShelf then runs before any frame."""
        app = self.make({**ON, "CARTSHELF_AFTER_GAME": "1"})
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.set_index(1)
        handoff.set_game(app.cfg, app.game, "stay")
        h = self.base / "data" / "handoff"
        seen = []
        with mock.patch.dict(os.environ, ON), mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                mock.patch.object(launcher, "run", lambda c: (seen.append((h / handoff.SHOWN).exists()), (True, ""))[1]):
            app.launch(app.game)
        self.assertEqual(seen, [True])                                         # told before the game ran
        self.assertEqual(app._renders, 0)
        (h / handoff.SHOWN).unlink()
        app.update(1 / 60, 0)
        app.render()
        self.assertFalse((h / handoff.SHOWN).exists())                         # once only

    def test_no_loop_no_file(self):
        self.assertIsNone(handoff.loop_waits({}))
        self.assertEqual(handoff.loop_waits({"CARTSHELF_AFTER_GAME": "1"}), "")    # an older loop: the card file only
        self.assertEqual(handoff.loop_waits({"CARTSHELF_AFTER_GAME": "1", "CARTSHELF_FIRST_FRAME": "/tmp/x"}), "/tmp/x")

    def test_the_picture_it_left_comes_first(self):
        app = self.make(ON)
        self.at(app)
        shot = pygame.image.tobytes(app.canvas, "RGB")                         # the screen the player left
        self.launch(app)
        path = self.base / "data" / "handoff" / handoff.FRAME
        frame = path.read_bytes()
        place = json.loads((path.parent / "place.json").read_text())
        magic, w, ht, stamp = handoff.FRAME_HEAD.unpack_from(frame)
        self.assertEqual((magic, (w, ht), stamp), (handoff.FRAME_MAGIC, app.canvas.get_size(), place["wall"]))
        self.assertEqual(frame[handoff.FRAME_HEAD.size:], shot)                # the library, not the loading picture drawn after it
        record = {"place": place, "result": {}}
        app.canvas.fill((0, 0, 0))
        self.assertTrue(handoff.show_frame(app, record))
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), shot)
        self.assertIsInstance(app._held, handoff.Hold)                         # it stays up until the live shelf is drawn
        self.assertFalse(path.exists())                                        # used once: gone
        self.assertFalse(handoff.show_frame(app, record))                      # missing: the usual start-up screen

    def test_a_bad_old_or_wrong_size_picture_is_never_shown(self):
        app = self.make(ON)
        self.at(app)
        self.launch(app)
        path = self.base / "data" / "handoff" / handoff.FRAME
        good = path.read_bytes()
        place = json.loads((path.parent / "place.json").read_text())
        other = pygame.Surface((852, 480))                                     # the PC build's canvas: another size than the SP's
        bad = {"damaged": b"short", "empty": b"",
               "old format": struct.pack("<II", *app.canvas.get_size()) + good[handoff.FRAME_HEAD.size:],
               "another handoff": handoff._frame_bytes(app.canvas, place["wall"] - 60.0),
               "wrong size": handoff._frame_bytes(other, place["wall"]),
               "cut short": good[:-1]}
        for why, data in bad.items():
            with self.subTest(why=why):
                path.write_bytes(data)
                app._held = None
                self.assertFalse(handoff.show_frame(app, {"place": place, "result": {}}))
                self.assertIsNone(app._held)
                self.assertFalse(path.exists())                                # a bad one goes too
        path.write_bytes(good)
        self.assertFalse(handoff.show_frame(app, {"place": {}, "result": {}}))     # no stamp to check it against
        self.assertFalse(handoff.show_frame(app, None))                        # never raises

    def test_any_canvas_size_round_trips(self):
        for size in ((720, 480), (852, 480), (1280, 720)):                    # SP, PC, PC at 1.5x
            with self.subTest(size=size):
                d = Path(tempfile.mkdtemp())
                self.addCleanup(__import__("shutil").rmtree, d, True)
                surf = pygame.Surface(size)
                surf.fill((40, 90, 160))
                (d / handoff.FRAME).write_bytes(handoff._frame_bytes(surf, 123.5))
                pic = handoff._read_frame(d / handoff.FRAME, size, 123.5)
                self.assertEqual(pygame.image.tobytes(pic, "RGB"), pygame.image.tobytes(surf, "RGB"))
                self.assertIsNone(handoff._read_frame(d / handoff.FRAME, (720, 480) if size != (720, 480) else (852, 480), 123.5))

    def test_a_dimmed_screen_is_drawn_again_for_the_picture(self):
        from cartshelf import screensaver
        app = self.make(ON)
        self.at(app)
        lit = pygame.image.tobytes(app.canvas, "RGB")
        app.canvas.fill((0, 0, 0))                                             # the idle dim over it (a remote launch, nobody there)
        app.saver.state = screensaver.DIM
        self.launch(app)
        body = (self.base / "data" / "handoff" / handoff.FRAME).read_bytes()[handoff.FRAME_HEAD.size:]
        self.assertNotEqual(body, bytes(len(body)))                            # not the dark screen
        mean = lambda b: sum(b[::97]) / len(b[::97])                          # noqa: E731
        self.assertAlmostEqual(mean(body), mean(lit), delta=max(4.0, mean(lit) * 0.1))

    def held_back(self):
        """Back after a game, with the picture it left up (as App.__init__ shows it on the handheld)."""
        app, key = self.back()
        h = self.base / "data" / "handoff"
        (h / handoff.FRAME).write_bytes(self.frame)
        with mock.patch.object(handoff, "uptime", return_value=5001.5), self.assertLogs("cartshelf.handoff", "INFO") as logs:
            self.assertTrue(handoff.show_frame(app, {"place": self.place, "result": {"code": 0, "end": 5000.0}}))
        self.assertIn("the last picture shown 1500 ms after the game ended", "\n".join(logs.output))
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), self.frame[handoff.FRAME_HEAD.size:])
        mark = pygame.Surface(app.canvas.get_size())
        mark.fill((255, 0, 255))
        app._held.pic = mark                                                   # (told apart from the live shelf in the checks)
        return app, key

    def draw_once(self, app):
        """One frame as App.step draws it; the colour at a corner (the held picture is magenta)."""
        app.renderer.art.begin_frame()
        app.update(1 / 60, 0)
        app.render()
        return app.canvas.get_at((5, 5))[:3]

    def test_the_picture_stays_until_the_shelf_is_drawn_then_fades(self):
        app, key = self.held_back()
        app.cfg.animations = True
        art = app.renderer.art
        before = art.standins
        with mock.patch.object(art, "_ready", return_value=False):             # the carts' art still loading: stand-ins
            for _ in range(4):
                self.assertEqual(self.draw_once(app), (255, 0, 255))                # the half-drawn shelf is never seen
        self.assertGreater(art.standins, before)
        self.assertIsNone(app._held.fade_at)
        self.assertIsNotNone(app._held.first)                                  # HOLD_MAX counts from the first live frame
        app._held.first = __import__("time").monotonic()                       # (a slow test PC never reaches HOLD_MAX here)
        with self.assertLogs("cartshelf.handoff", "INFO") as logs:
            for n in range(60):                                                 # one cart built a frame, then READY_FRAMES clean ones
                self.assertEqual(self.draw_once(app), (255, 0, 255))            # (the frame that lets go starts the fade fully opaque)
                if app._held.fade_at is not None:
                    break
        self.assertGreaterEqual(n + 1, handoff.READY_FRAMES)
        self.assertIn("the live shelf replaced the last picture", "\n".join(logs.output))
        self.assertIn("ready)", "\n".join(logs.output))
        self.assertIsNotNone(app._held.fade_at)
        self.assertTrue(app._small_motion)                                      # the fade at full speed
        app._held.fade_at -= handoff.FADE / 2
        self.assertNotEqual(self.draw_once(app), (255, 0, 255))                     # halfway: both
        app._held.fade_at -= handoff.FADE
        self.assertNotEqual(self.draw_once(app), (255, 0, 255))
        self.assertIsNone(app._held)                                            # done: the live shelf alone
        self.assertNotEqual(self.draw_once(app), (255, 0, 255))

    def test_the_eject_and_time_chip_wait_for_the_picture(self):
        from cartshelf import time_chip
        app, key = self.held_back()
        app.cfg.animations = True
        app.fx.clear()
        record = {"place": {**self.place, "wall": self.place["wall"]}, "result": {"code": 0.0, "start": 4700.0, "end": 5000.0}}
        with mock.patch.object(handoff, "played", return_value=(300.0, None)):
            handoff.pick_up(app, record)
        self.assertEqual(app.game.key, key)
        self.assertIsNone(app.fx.get("eject", app.t, key))                     # not under the picture
        self.assertEqual(app._held.eject[0], key)
        app.time_chip = time_chip.Chip(time_chip.SECONDS, 0.0, start=1.0, key=key)
        handoff.let_go(app, "ready")
        self.assertIsNotNone(app.fx.get("eject", app.t, key))                  # from the seated cart, as the picture shows it
        self.assertIsNone(app.time_chip.start)                                  # starts once the cart is out

    def test_a_cart_whose_art_never_comes_lets_go_in_time(self):
        app, key = self.held_back()
        with mock.patch.object(app.renderer.art, "_ready", return_value=False):
            self.assertEqual(self.draw_once(app), (255, 0, 255))
            app._held.shown -= 10 * handoff.HOLD_MAX                           # a long start-up before the first frame: not counted
            self.assertEqual(self.draw_once(app), (255, 0, 255))
            app._held.first -= handoff.HOLD_MAX
            with self.assertLogs("cartshelf.handoff", "INFO") as logs:
                self.draw_once(app)
        self.assertIn("timed out", "\n".join(logs.output))
        self.assertIsNone(app._held)                                            # animations off: no fade

    def test_a_press_shows_the_live_shelf_at_once(self):
        app, key = self.held_back()
        with mock.patch.object(app.renderer.art, "_ready", return_value=False):
            self.assertEqual(self.draw_once(app), (255, 0, 255))
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0))
            app.pad_quiet = 0.0
            with self.assertLogs("cartshelf.handoff", "INFO") as logs:
                app.step()
        self.assertIn("a press", "\n".join(logs.output))
        self.assertIsNone(app._held)

    def test_no_picture_is_today_s_start(self):
        app, key = self.back()
        self.assertIsNone(app._held)                                            # (headless: never shown)
        live = self.draw_once(app)
        self.assertNotEqual(live, (255, 0, 255))
        self.assertFalse((self.base / "data" / "handoff" / handoff.FRAME).exists())    # pick_up removed what was left

    def test_the_game_memory_line(self):
        with self.assertLogs("cartshelf.handoff", "INFO") as logs:
            app, key = self.back(extra=" avail=204800")
        self.assertIn("mem", self.place)                                       # MemAvailable when CartShelf closed (None off Linux)
        out = "\n".join(logs.output)
        if self.place["mem"] is None:                                           # (this PC: no /proc/meminfo)
            self.assertNotIn("game memory", out)
        else:
            self.assertIn(f"game memory: {self.place['mem']:.0f} MB -> 200 MB available for the game", out)
        with self.assertLogs("cartshelf.handoff", "INFO") as logs:
            handoff.memory({"mem": 312.4}, {"avail": 204800.0})
            handoff.memory({"mem": None}, {"avail": 204800.0})                 # unknown: nothing
            handoff.memory({"mem": 312.4}, {})                                  # an old loop: nothing
            log_marker = __import__("logging").getLogger("cartshelf.handoff")
            log_marker.info("end")
        self.assertEqual([o.split(":", 2)[2] for o in logs.output],
                         ["game memory: 312 MB -> 200 MB available for the game (CartShelf closed while it ran)", "end"])

    def test_memavailable_is_read_from_meminfo(self):
        from cartshelf import game_memory
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        (d / "meminfo").write_text("MemTotal:  1000000 kB\nMemFree:  50000 kB\nMemAvailable:  204800 kB\n")
        self.assertEqual(game_memory.available_mb(str(d / "meminfo")), 200.0)
        (d / "bad").write_text("MemAvailable: lots\n")
        self.assertIsNone(game_memory.available_mb(str(d / "bad")))
        self.assertIsNone(game_memory.available_mb(str(d / "missing")))

    def test_run_returns_the_code_and_main_passes_it_on(self):
        src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        self.assertIn("code[0] = App(cfg).run() or 0", src)
        self.assertIn("return code[0]", src)


if __name__ == "__main__":
    unittest.main()
