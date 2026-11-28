"""selftest.closed_off: a build's self-test on a developer's PC sees nothing of that PC (manager, 2026-11-25). Nothing of this PC is read here either."""
import os
import unittest
from unittest import mock

from cartshelf import pc, rom_setup, selftest
from cartshelf.pc import emulator_places, emulators, epic_covers, icons, steam_trailers


class Closed(unittest.TestCase):
    def test_off_unless_asked(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(selftest.CLOSED, None)
            self.assertEqual(selftest.closed_off(), [])
        for v in ("0", "", "yes"):
            with mock.patch.dict(os.environ, {selftest.CLOSED: v}):
                self.assertEqual(selftest.closed_off(), [], v)

    def test_everything_of_this_pc_is_shut_and_comes_back(self):
        before = {n: getattr(o, n) for o, n in ((pc, "sources"), (pc, "installed_launchers"), (pc, "esde_install"), (rom_setup, "candidates"), (emulators, "_registry"),
                                                (emulators, "DEFAULT_FIND"), (steam_trailers, "ENABLED"), (icons, "refresh"))}
        with mock.patch.dict(os.environ, {selftest.CLOSED: "1", emulator_places.ENV: "1", epic_covers.NET_ENV: "1"}):
            done = selftest.closed_off()
            try:
                self.assertEqual((pc.sources(), pc.installed_launchers(), pc.esde_install(), rom_setup.candidates(), emulators._registry("HKEY_CURRENT_USER\\x", "")),
                                 ([], set(), None, [], None))
                self.assertEqual({k: v for k, v in emulators.DEFAULT_FIND.items() if v}, {})
                self.assertEqual(steam_trailers.ENABLED, [False])
                self.assertFalse(emulator_places.allowed())
                self.assertNotIn(epic_covers.NET_ENV, os.environ)
                self.assertIsNone(icons.refresh("x"))
            finally:
                for owner, name, value in reversed(done):
                    if owner is os.environ:
                        os.environ[name] = value
                    else:
                        setattr(owner, name, value)
            self.assertEqual((os.environ.get(emulator_places.ENV), os.environ.get(epic_covers.NET_ENV)), ("1", "1"))
        self.assertEqual(before, {n: getattr(o, n) for o, n in ((pc, "sources"), (pc, "installed_launchers"), (pc, "esde_install"), (rom_setup, "candidates"),
                                                                (emulators, "_registry"), (emulators, "DEFAULT_FIND"), (steam_trailers, "ENABLED"), (icons, "refresh"))})

    def test_run_uses_it_and_puts_it_back(self):
        text = open(selftest.__file__, encoding="utf-8").read()
        self.assertIn('shut = closed_off() if (profile or "") in ("", "pc") else []', text)
        self.assertIn("for owner, name, value in reversed(shut):", text)


if __name__ == "__main__":
    unittest.main()
