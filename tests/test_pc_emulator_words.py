"""An emulator command's words: "..." keeps its spaces (ES-DE: --system "Game Boy"); without quotes as ever. And emulators.json written by hand, any shape."""
import tempfile
import unittest
from pathlib import Path

from cartshelf.pc import emulators as em


class Words(unittest.TestCase):
    def test_as_before_without_quotes(self):
        from cartshelf.pc.emulators import DEFAULT_SYSTEMS
        for cmds in DEFAULT_SYSTEMS.values():
            for _, c in cmds:
                self.assertEqual(em.words(c), c.split())
        for c in ("", "  ", "a", " a  b\tc\n", "%STARTDIR%=%EMUDIR% %EMULATOR_XEMU% -dvd_path %ROM%", "a\\b c\\", "-run=dc -image=%ROM%", "it's fine"):
            self.assertEqual(em.words(c), c.split(), c)

    def test_quotes(self):
        for c, want in (('--system "Game Boy" %ROM%', ["--system", "Game Boy", "%ROM%"]), ('-x="a b"c d', ["-x=a bc", "d"]), ('"a', ["a"]), ('a "" b', ["a", "", "b"]),
                        ('"%EMULATOR_MAME%" -rompath "%GAMEDIR%;D:\\x y"', ["%EMULATOR_MAME%", "-rompath", "%GAMEDIR%;D:\\x y"]), ('"C:\\dir\\" x', ["C:\\dir\\", "x"])):
            self.assertEqual(em.words(c), want, c)
        self.assertEqual(em.words('a ""'), ["a", ""])


class ByHand(unittest.TestCase):
    def test_any_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "emulators.json"
            for odd in ('{"systems": {"gc": {"commands": 7}}}', '{"systems": {"gc": {"commands": null}}}', '{"systems": {"gc": {"extensions": 5}}}', '{"systems": {"gc": {"commands": {"a": 1}}}}',
                        '{"systems": {"gc": {"extensions": {"a": 1}}}}'):
                path.write_text(odd, encoding="utf-8")
                got = em.load_user(path)
                self.assertEqual((got.systems, got.extensions.get("gc", ())), ({}, ()), odd)
            path.write_text('{"systems": {"gc": {"extensions": ".ISO"}}}', encoding="utf-8")
            self.assertEqual(em.load_user(path).extensions, {"gc": (".iso",)})
            for odd in ("7", "[]", "null", '{"emulators": 7}', '{"emulators": [1], "systems": "x", "games": 3}'):
                path.write_text(odd, encoding="utf-8")
                got = em.load_user(path)
                self.assertEqual((got.find, got.systems, got.games), ({}, {}, {}), odd)


if __name__ == "__main__":
    unittest.main()
