"""port_files.py: a port that lacks the user's game files says so and shows how to add them; it stops by itself once they are there."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import drop_sort, port_files as pf, port_store as ps  # noqa: E402

ISO = "mygame/gamefiles/*.iso"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.data, self.roms = self.tmp / "data", self.tmp / "roms"
        self.ports = self.roms / "ports"
        (self.ports / "mygame").mkdir(parents=True)
        self.data.mkdir()
        (self.ports / "My Game.sh").write_text('GAMEDIR="/$directory/ports/mygame"\n')
        self.game = NS(system=NS(id="ports"), path=self.ports / "My Game.sh", title="My Game", key="ports:My Game.sh")
        ps._changed()
        self.started = []
        self.app = NS(cfg=NS(data_dir=self.data, roms_dir=self.roms), game=self.game, menu=None, shelves=[], kiosk=NS(locked=False),
                      start_anyway=self.started.append, play_from_recents=self.started.append, redraw=NS(force=lambda why: None),
                      device=NS(live=False, ip_address=lambda: "192.0.2.9"), drop=NS(waiting=None))

    def tearDown(self):
        t = getattr(getattr(self.app.menu, "files", None), "thread", None)
        if t is not None:
            t.join(5)
        shutil.rmtree(self.tmp, ignore_errors=True)
        ps._changed()

    def describe(self, **kw):
        d = {"game_files": [ISO], "what": "My Game (USA) disc image (.iso)"}
        (self.ports / "mygame" / pf.FILE).write_text(json.dumps({**d, **kw}))

    def add(self, name="GAME.ISO"):
        f = self.ports / "mygame" / "gamefiles" / name
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"x")
        return f

    def press(self, key, later=1.0):
        self.app.menu.files.opened -= later
        return pf.press(self.app, self.app.menu, key)


class WhenTest(Base):
    def test_a_port_nobody_described_just_starts(self):
        self.assertFalse(pf.before_start(self.app, self.game))
        self.assertIsNone(self.app.menu)

    def test_other_systems_are_never_asked(self):
        self.describe()
        self.assertFalse(pf.before_start(self.app, NS(system=NS(id="gba"), path=self.game.path, title="x")))

    def test_shows_until_the_files_are_there_then_never(self):
        self.describe()
        self.assertTrue(pf.before_start(self.app, self.game))
        self.assertTrue(pf.before_start(self.app, self.game))            # every time, not once
        f = self.add()                                                   # .ISO fits *.iso
        self.assertFalse(pf.before_start(self.app, self.game))
        f.unlink()                                                       # taken away again: it says so again
        self.assertTrue(pf.before_start(self.app, self.game))

    def test_bad_or_unreadable_descriptions_never_stop_a_port(self):
        for text in ("not json", "[]", '{"game_files": "x"}', '{"game_files": []}', '{"game_files": ["../../etc/*"]}'):
            (self.ports / "mygame" / pf.FILE).write_text(text)
            self.assertFalse(pf.before_start(self.app, self.game), text)

    def test_a_folder_that_cannot_be_read_counts_as_filled(self):
        self.describe()
        with mock.patch.object(pf.os, "scandir", side_effect=PermissionError):
            self.assertEqual(pf.missing([ISO], self.roms), ())

    def test_either_or_and_all_needed(self):
        self.add("a.gcm")
        self.assertEqual(pf.missing(["mygame/gamefiles/*.iso|mygame/gamefiles/*.gcm"], self.roms), ())
        self.assertEqual(pf.missing(["mygame/gamefiles/*.gcm", ISO], self.roms), (ISO,))
        self.assertEqual(pf.missing(["mygame/**/*.gcm"], self.roms), ())

    def test_still_being_copied(self):
        self.describe()
        f = self.add()
        with mock.patch.object(drop_sort, "open_by_samba", return_value={str(f)}):
            self.assertTrue(pf.before_start(self.app, self.game))
        self.assertFalse(pf.before_start(self.app, self.game))

    def test_the_store_and_what_it_said_at_the_install(self):
        entry = {"sh": "My Game.sh", "title": "My Game", "game_files": [ISO], "what": "", "instructions": ["Copy it."]}
        with mock.patch.object(ps, "for_game", return_value=entry):
            self.assertTrue(pf.before_start(self.app, self.game))
        (self.data / "port_store").mkdir()
        ps._keep_need(self.data, entry)                                  # no key, no list any more
        self.assertEqual(pf.need_of(self.app, self.game).files, (ISO,))
        self.assertTrue(pf.before_start(self.app, self.game))


class PageTest(Base):
    def setUp(self):
        super().setUp()
        self.describe()
        pf.before_start(self.app, self.game)
        self.st = self.app.menu.files
        self.st.thread.join(5)

    def test_a_press_meant_for_the_shelf_does_nothing(self):
        self.st.share = "off"
        with mock.patch.object(pf, "_share_on") as on:
            self.assertEqual(self.press("a", 0), "")
            on.assert_not_called()
            self.press("a")
            on.assert_called_once()

    def test_y_starts_it_anyway(self):
        self.press("y")
        self.assertEqual(self.started, [self.game])
        self.assertIsNone(self.app.menu)

    def test_a_does_not_start_without_the_files(self):
        self.st.share = "on"
        self.press("a")
        self.assertEqual(self.started, [])

    def test_the_page_notices_the_file_and_a_plays(self):
        self.add()
        pf.tick(self.app)
        self.assertTrue(self.st.ready)
        self.press("a")
        self.assertEqual(self.started, [self.game])

    def test_just_installed_finds_its_game_after_the_rescan(self):
        self.st.game = None
        self.app.shelves = [NS(id="ports", games=[self.game])]
        pf.tick(self.app)
        self.assertIs(self.st.game, self.game)

    def test_a_locked_kiosk_never_opens_file_sharing(self):
        from cartshelf import samba_switch
        self.app.kiosk.locked = True
        with mock.patch.object(samba_switch, "here", return_value=True):
            pf._facts(self.app, self.st)
            self.st.thread.join(5)
        self.assertEqual(self.st.share, "none")

    def test_words_of_every_state_are_said(self):
        for share in ("?", "none", "wifi", "off", "on"):
            self.st.share, self.st.address, self.st.login = share, "\\\\192.0.2.9\\Drop games here", "root / linux"
            self.assertTrue(pf.steps_of(self.st))


class DropTest(Base):
    """A file dropped in "Drop games here" while a port waits for it."""

    def setUp(self):
        super().setUp()
        self.base = self.roms.parent / drop_sort.FOLDER
        self.base.mkdir()
        self.need = pf.Need("My Game", "My Game.sh", (ISO,), "")

    def drop(self, name):
        f = self.base / name
        f.write_bytes(b"\0" * 64)
        os.utime(f, (time.time() - 600,) * 2)

    def look(self, waiting, state=None):
        return drop_sort.look(self.base, self.roms, {} if state is None else state, time.time(), held=set(), waiting=waiting)

    def test_goes_to_the_port_and_only_the_first(self):
        self.drop("a.iso")
        self.drop("b.iso")
        res = self.look((self.need, time.time() + 60))
        self.assertEqual(res.ports, ["My Game"])
        self.assertTrue((self.ports / "mygame/gamefiles/a.iso").is_file())
        self.assertTrue((self.base / "b.iso").is_file())                 # nothing is missing any more: sorted as always

    def test_not_without_a_page_or_after_its_time(self):
        self.drop("a.iso")
        for waiting in (None, (self.need, time.time() - 1)):
            self.assertEqual(self.look(waiting).ports, [])
            self.assertTrue((self.base / "a.iso").is_file())

    def test_a_file_left_there_before_is_not_taken(self):
        self.drop("a.iso")
        state = {}
        self.look(None, state)
        self.assertEqual(self.look((self.need, time.time() + 60), state).ports, [])

    def test_another_kind_of_file_is_not_taken(self):
        self.drop("a.gba")
        self.assertEqual(self.look((self.need, time.time() + 60)).ports, [])

    def test_only_a_whole_game_in_one_known_folder(self):
        self.assertTrue(pf.one_file(ISO))
        for p in ("mygame/data/*.dat", "mygame/*/x.iso", "*.iso", "mygame/data/*"):
            self.assertFalse(pf.one_file(p), p)

    def test_a_port_that_unpacked_its_disc_needs_it_no_more(self):
        both = "mygame/disc/*.iso|mygame/data/.done"
        self.assertEqual(pf.missing([both], self.roms), (both,))
        self.assertEqual(pf.drops(both), [("mygame/disc", "*.iso")])
        (self.ports / "mygame/data").mkdir()
        (self.ports / "mygame/data/.done").write_text("")
        self.assertEqual(pf.missing([both], self.roms), ())


if __name__ == "__main__":
    unittest.main()
