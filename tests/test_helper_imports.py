"""The Scrape Helper imports only what its build has (2026-11-25: no built helper ever had Pillow, so "Art for every label
shape" could never run there, while every test passed with the dev Python's Pillow).

Every scrapehelper module, and every cartshelf module it can reach, is read (not run); each import of a package from
outside Python's own library must be in BUILD_HAS: what tools/make_scrape_helper.py freezes from its build venv. When
the build venv is on this PC, BUILD_HAS is also checked against it."""
import ast
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_HAS = {"pygame"}                        # the venv's packages the helper may use (PyInstaller's own aren't for it)
OURS = {"scrapehelper", "cartshelf", "romtools", "scrapehelper_dev"}   # scrapehelper_dev: the private build's generated module; romtools: the Games tab (in the build since 2026-12-02)
VENV = ROOT / "dist" / "demo-build" / "venv-3.11.9" / "Scripts" / "python.exe"
# CartShelf's Android package only ever runs on Android (its imports of jnius / android are reached through functions the
# helper never calls); everything else the helper can reach is checked
ELSEWHERE = ("cartshelf.android",)


def module_file(name: str) -> Path | None:
    parts = name.split(".")
    for p in (ROOT.joinpath(*parts).with_suffix(".py"), ROOT.joinpath(*parts) / "__init__.py"):
        if p.is_file():
            return p
    return None


def imports(path: Path, package: str) -> set:
    """Every module named by an import in the file, anywhere in it (also inside functions), as full dotted names."""
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[:len(base) - node.level + 1]
                stem = ".".join(base + ([node.module] if node.module else []))
            else:
                stem = node.module or ""
            out.add(stem)
            out |= {f"{stem}.{a.name}" for a in node.names}         # "from . import sgdb" is a module
    return out


def reach() -> tuple:
    """(our modules the helper reaches, outside top-level names they import)."""
    todo = [f"scrapehelper.{p.stem}" for p in (ROOT / "scrapehelper").glob("*.py")]
    seen, outside = set(), set()
    while todo:
        name = todo.pop()
        if name in seen or name.startswith(ELSEWHERE):
            continue
        seen.add(name)
        path = module_file(name)
        if path is None:
            continue
        package = name if path.name == "__init__.py" else name.rsplit(".", 1)[0]
        for mod in imports(path, package):
            top = mod.split(".")[0]
            if top in OURS:
                if module_file(mod) is not None:
                    todo.append(mod)
            elif top and top not in sys.stdlib_module_names:
                outside.add(top)
    return seen, outside


class HelperImportTests(unittest.TestCase):
    def test_only_what_the_build_has(self):
        seen, outside = reach()
        self.assertIn("scrapehelper.shapeart", seen)
        self.assertIn("cartshelf.scraper", seen)
        self.assertEqual(outside - BUILD_HAS, set(),
                         "the built ScrapeHelper.exe hasn't got these: use pygame / the standard library, or add them to "
                         "the build (and CREDITS.md)")

    def test_the_build_venv_really_has_them(self):
        if not VENV.is_file():
            self.skipTest("no build venv on this PC")
        code = "import importlib.util, sys; print(' '.join(n for n in sys.argv[1:] if importlib.util.find_spec(n) is None))"
        missing = subprocess.run([str(VENV), "-c", code, *sorted(BUILD_HAS)], capture_output=True, text=True,
                                 timeout=60).stdout.split()
        self.assertEqual(missing, [])

    def test_the_guard_sees_a_new_package(self):
        tree = "def f():\n    from PIL import Image\n"
        found = set()
        for node in ast.walk(ast.parse(tree)):
            if isinstance(node, ast.ImportFrom):
                found.add(node.module.split(".")[0])
        self.assertEqual(found - BUILD_HAS - set(sys.stdlib_module_names), {"PIL"})


if __name__ == "__main__":
    unittest.main()
