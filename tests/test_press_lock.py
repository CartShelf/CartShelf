"""Press-code lock (press_lock.py, owner 2026-12-08, mock pick A): off by default, 4 to 6 presses, locks at a new boot and after
sleep, 5 wrong = 30 s wait, and two ways back without the code (the unlock file, config.json)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import press_lock as P

CODE = ["up", "up", "b", "a"]


def made(tmp, code=CODE, enabled=True):
    lock = P.PressLock(enabled=enabled, code=P.make_code(code) if code else None, data_dir=tmp)
    return lock


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(P, "boot_id", return_value="boot-1")
        p.start()
        self.addCleanup(p.stop)


class Basics(Base):
    def test_off_by_default(self):
        lock = P.from_config({"data_dir": self.tmp})
        lock.start(slept=0.0)
        self.assertFalse(lock.enabled)
        self.assertFalse(lock.locked)

    def test_on_without_a_usable_code_is_off(self):
        for bad in (None, {}, {"n": 2, "salt": "s", "hash": "h"}, "up-up"):
            lock = P.PressLock(enabled=True, code=bad, data_dir=self.tmp)
            lock.start(slept=0.0)
            self.assertFalse(lock.locked, bad)

    def test_code_is_not_stored_in_plain(self):
        stored = P.make_code(CODE)
        self.assertNotIn("up", json.dumps(stored))
        self.assertEqual(stored["n"], 4)


class Unlocking(Base):
    def test_new_boot_locks_and_right_code_opens(self):
        lock = made(self.tmp)
        lock.start(slept=0.0)
        self.assertTrue(lock.locked)
        self.assertEqual([lock.press(b, 0) for b in CODE], ["more", "more", "more", "open"])
        self.assertFalse(lock.locked)

    def test_wrong_code_then_wait(self):
        lock = made(self.tmp)
        lock.start(slept=0.0)
        for i in range(P.TRIES):
            res = [lock.press(b, 1.0) for b in ["a", "a", "a", "a"]]
            self.assertEqual(res[-1], "wrong")
        self.assertIn("Wait 30", lock.message)
        self.assertEqual(lock.press("up", 10.0), "wait")
        self.assertEqual(lock.typed, [])
        self.assertEqual([lock.press(b, 40.0) for b in CODE][-1], "open")

    def test_start_select_menu_are_not_code_presses(self):
        lock = made(self.tmp)
        lock.start(slept=0.0)
        for b in ("start", "select", "menu", "hold"):
            self.assertEqual(lock.press(b, 0), "")
        self.assertEqual(lock.typed, [])


class WhenItLocks(Base):
    def test_restart_in_the_same_boot_stays_open(self):
        lock = made(self.tmp)
        lock.start(slept=0.0)
        with mock.patch.object(P, "slept_total", return_value=2.0):
            for b in CODE:
                lock.press(b, 0)
        again = made(self.tmp)
        again.code = lock.code
        again.start(slept=3.0, boot="boot-1")         # Close CartShelf while playing: back in the same boot
        self.assertFalse(again.locked)
        later = made(self.tmp)
        later.code = lock.code
        later.start(slept=600.0, boot="boot-1")       # it slept while CartShelf was closed
        self.assertTrue(later.locked)
        other = made(self.tmp)
        other.code = lock.code
        other.start(slept=3.0, boot="boot-2")         # a reboot
        self.assertTrue(other.locked)

    def test_sleep_locks(self):
        lock = made(self.tmp)
        lock.start(slept=0.0)
        with mock.patch.object(P, "slept_total", return_value=0.0):
            for b in CODE:
                lock.press(b, 0)
        self.assertFalse(lock.tick(10.0, slept=1.0))     # a blink: not a sleep
        self.assertFalse(lock.tick(10.5, slept=99.0))    # read once a second only
        self.assertTrue(lock.tick(11.5, slept=99.0))
        self.assertTrue(lock.locked)

    def test_off_never_locks(self):
        lock = made(self.tmp, enabled=False)
        lock.start(slept=0.0)
        self.assertFalse(lock.tick(5.0, slept=999.0))
        lock.lock()
        self.assertFalse(lock.locked)


class WayBack(Base):
    def test_unlock_file_turns_it_off(self):
        class Cfg:
            roms_dir = self.tmp / "roms"
            data_dir = self.tmp / "system"
        Cfg.data_dir.mkdir()
        (self.tmp / P.UNLOCK_FILE).write_text("")
        lock = made(self.tmp)
        self.assertTrue(lock.recover(Cfg))
        self.assertFalse(lock.enabled)
        self.assertFalse((self.tmp / P.UNLOCK_FILE).exists())
        self.assertIn("turned off", lock.notice)
        lock.start(slept=0.0)
        self.assertFalse(lock.locked)
        self.assertFalse(made(self.tmp).recover(Cfg))     # gone: used once


class Choosing(Base):
    def test_typed_twice_saves(self):
        lock = made(self.tmp, code=None, enabled=False)
        e = P.CodeEntry(lock)
        for b in ("up", "b"):
            e.press(b)
        self.assertFalse(e.confirm())
        self.assertIn("at least 4", e.message)
        for b in ("x", "y"):
            e.press(b)
        self.assertFalse(e.confirm())
        self.assertTrue(e.again)
        for b in ("up", "b", "x", "y", "a", "a", "a"):     # 7th press ignored (6 at most)
            e.press(b)
        self.assertEqual(len(e.typed), 6)
        self.assertFalse(e.confirm())                     # didn't match: from the start
        self.assertFalse(e.again)
        for _ in range(2):
            for b in ("up", "b", "x", "y"):
                e.press(b)
            done = e.confirm()
        self.assertTrue(done and e.saved)
        self.assertTrue(lock.enabled)
        self.assertFalse(lock.locked)
        self.assertEqual(lock.to_config()["press_lock"], True)

    def test_select_clears_then_cancels(self):
        lock = made(self.tmp, code=None, enabled=False)
        e = P.CodeEntry(lock)
        e.press("a")
        e.clear()
        self.assertEqual(e.typed, [])
        self.assertFalse(e.done)
        e.clear()
        self.assertTrue(e.done)
        self.assertFalse(e.saved)
        self.assertFalse(lock.enabled)


class InTheApp(unittest.TestCase):
    """The handheld's menus: System > Advanced > Security; turning it on asks for the code; the lock screen takes every press."""

    def setUp(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "roms").mkdir()
        (self.tmp / "data").mkdir()
        self.App, self.load = App, load_config

    def make(self):
        a = self.App(self.load(str(self.tmp / "roms"), str(self.tmp / "data"), dry_run=True, windowed=True,
                               profile="desktop-dev"), headless=True)
        a.cfg.animations = False
        return a

    def test_turn_on_from_security_page_and_lock(self):
        from cartshelf import menus
        a = self.make()
        self.assertFalse(a.cfg.press_lock)                 # off by default
        self.assertFalse(a.lock_shown)
        adv = menus.advanced(a)
        self.assertLessEqual(len(adv.items), 8)
        sec = next(i for i in adv.items if i.label == P.PAGE).action()
        labels = [i.label for i in sec.items]
        self.assertEqual(labels, [P.TOGGLE, "Kiosk mode"])
        a.menu = sec.load()
        sec.items[0].change(True)
        self.assertIsNotNone(a.code_entry)
        self.assertFalse(a.press_lock.enabled)            # not on until the code is typed twice
        for _ in range(2):
            for b in CODE:
                a.on_action(b)
            a.on_action("start")
        self.assertIsNone(a.code_entry)
        self.assertTrue(a.press_lock.enabled)
        self.assertEqual([i.label for i in a.menu.items], [P.TOGGLE, "Change press code", "Lock now", "Kiosk mode"])
        self.assertTrue(self.make().cfg.press_lock)       # saved
        a.render()
        a.press_lock.lock()
        a.render()
        a.on_action("start")                              # nothing opens behind the lock
        self.assertTrue(a.lock_shown)
        for b in CODE:
            a.on_action(b)
        self.assertFalse(a.lock_shown)


if __name__ == "__main__":
    unittest.main()
