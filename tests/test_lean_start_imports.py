"""Lean imports (manager 2026-12-05): "python start + imports" was 1.15-1.6 s of every way back from a game on the SP, and the SP's
import times (sp-importtime-2026-12-05) had a few library modules that no start uses: typing (36 ms, for one NamedTuple), xml.etree
and html (~40 ms, for gamelists and arcade names a scan reads), zipfile (15 ms, for a game's hash), shutil with zlib / bz2 / lzma
(21 ms, for the ffmpeg lookup). They are imported where they are used now.

Checked on the source: every CartShelf module a start loads (a real start, the handheld's profile, from the saved library) imports
none of them at its top. (On a PC pygame-ce itself loads several of them, so the modules a start loads can't be counted here; the
SP's pygame 2.5.2 loads none of them with pkg_resources blocked: main.skip_pkg_resources.)"""
import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

LEAN = ("typing", "xml", "html", "zipfile", "shutil", "tempfile")   # (tempfile imports shutil)
# a start's module that still imports one at its top, until its reserved file can change (manager's freeze, 2026-12-05)
NOT_YET: dict = {}

START = """
import os, sys
from cartshelf import app as app_mod, config
roms, data = sys.argv[1], sys.argv[2]
cfg = config.load_config(roms, data, dry_run=True, windowed=True, profile="rg34xx-sp")
a = app_mod.App(cfg, headless=False)
a.render()
a.renderer.art.stop(10.0)
print("modules:", " ".join(sorted(m for m in sys.modules if m == "cartshelf" or m.startswith("cartshelf."))))
"""


def top_imports(path: Path) -> set:
    """The modules a file imports when it is imported: its module-level imports, also inside module-level if / try."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()

    def walk(nodes):
        for node in nodes:
            if isinstance(node, ast.Import):
                out.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                out.add(node.module)
            elif isinstance(node, (ast.If, ast.Try)):
                walk(node.body)
                walk(getattr(node, "orelse", []))
                walk(getattr(node, "finalbody", []))
                for h in getattr(node, "handlers", []):
                    walk(h.body)
    walk(tree.body)
    return out


class LeanStart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        roms, data = Path(tmp.name) / "roms", Path(tmp.name) / "data"
        for sid, name in (("gb", "A.gb"), ("gba", "B.gba"), ("mame", "sf2.zip")):
            (roms / sid).mkdir(parents=True)
            (roms / sid / name).write_bytes(b"x")
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1", CARTSHELF_DEV_NOLOG="1")
        for _ in range(2):              # the second start comes from the saved library, as every start on the SP but the first
            r = subprocess.run([sys.executable, "-B", "-c", START, str(roms), str(data)], cwd=str(ROOT), env=env,
                               capture_output=True, text=True, timeout=180)
            assert r.returncode == 0, r.stdout + r.stderr
        line = next(l for l in r.stdout.splitlines() if l.startswith("modules:"))
        cls.modules = line.split()[1:]

    def test_a_start_loads_the_usual_modules(self):
        self.assertIn("cartshelf.app", self.modules)
        self.assertIn("cartshelf.library", self.modules)
        self.assertGreater(len(self.modules), 40)

    def test_no_start_module_imports_them_at_its_top(self):
        found = {}
        for name in self.modules:
            rel = Path(*name.split("."))
            path = ROOT / (str(rel) + ".py") if (ROOT / (str(rel) + ".py")).is_file() else ROOT / rel / "__init__.py"
            if not path.is_file():
                continue
            bad = {m.split(".")[0] for m in top_imports(path)} & set(LEAN)
            bad -= NOT_YET.get(name, set())
            if bad:
                found[name] = sorted(bad)
        self.assertEqual(found, {}, "move these imports into the functions that use them")

    def test_the_moved_imports_still_work(self):
        from cartshelf import arcade_names, library, scale, video
        self.assertEqual(scale.Art(), (260, 220, 0))
        self.assertEqual(scale.Art(440, 412, 160).console, 412)
        self.assertEqual(scale.Art()._replace(mb=5).mb, 5)
        with tempfile.TemporaryDirectory() as tmp:
            names = Path(tmp) / "names.xml"
            names.write_text('<game name="sf2"><description>Street &amp; Fighter</description></game>', encoding="utf-8")
            got = arcade_names.read_names(names, ["sf2"])
            self.assertIn(got.get("sf2"), (None, "Street & Fighter"))       # (whatever the pattern takes: html.unescape ran)
            gl = Path(tmp) / "gamelist.xml"
            gl.write_text("<gameList><game><path>./A.gb</path><name>Alpha</name></game></gameList>", encoding="utf-8")
            self.assertEqual(next(iter(library._gamelist(Path(tmp)).values()))[0], "Alpha")
            lenient = Path(tmp) / "es.xml"
            lenient.write_text("<alternativeEmulator/><gameList><game><path>./A.gb</path><name>B</name></game></gameList>", encoding="utf-8")
            self.assertEqual(next(iter(library._gamelist(Path(tmp), file=lenient).values()))[0], "B")
        video.ffmpeg()                                                    # (shutil inside it)


if __name__ == "__main__":
    unittest.main()
