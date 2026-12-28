"""tools/dev/push_check.py."""
import contextlib
import hashlib
import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

DEV = Path(__file__).resolve().parent.parent / "tools" / "dev"


def load(name):
    spec = importlib.util.spec_from_file_location(f"dev_{name}", DEV / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


push_check = load("push_check")

OWNER = ("MagicHorse-ui", "59569725+MagicHorse-ui@users.noreply.github.com")
DRAW = '''import os, sys
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame
CARTS = None
def draw():
    s = pygame.Surface((4, 4), pygame.SRCALPHA)
    s.fill((10, 20, 30, 255))
    return s
if __name__ == "__main__":
    pygame.image.save(draw(), str(CARTS / "x.png"))
'''


class PushCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = root / "cartshelf"
        self.repo.mkdir()
        (root / "steamgrid").mkdir()
        self.key = "abcdef0123456789abcdef0123456789"
        (root / "steamgrid" / ".sgdb_key").write_text(self.key)
        self.git("init", "-q", "-b", "main")
        self.commit({"README.md": "hi\n"})
        self.base = self.git("rev-parse", "HEAD").strip()
        self.saved = push_check.REPO, push_check.KEY_FILE
        push_check.REPO, push_check.KEY_FILE = self.repo, root / "steamgrid" / ".sgdb_key"

    def tearDown(self):
        push_check.REPO, push_check.KEY_FILE = self.saved
        self.tmp.cleanup()

    def git(self, *args, who=OWNER):
        env = dict(os.environ, GIT_AUTHOR_NAME=who[0], GIT_AUTHOR_EMAIL=who[1],
                   GIT_COMMITTER_NAME=who[0], GIT_COMMITTER_EMAIL=who[1])
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True,
                              check=True, env=env).stdout

    def commit(self, files, who=OWNER):
        for name, data in files.items():
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data)
        self.git("add", *files)
        self.git("commit", "-q", "-m", "x", who=who)

    def run_check(self, art=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = push_check.main([f"{self.base}..HEAD", "-v"] + ([] if art else ["--no-art"]))
        return code, out.getvalue()

    def test_clean_commit_passes(self):
        self.commit({"cartshelf/a.py": "x = 1\n"})
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("PASS"))
        self.assertIn("A cartshelf/a.py", out)

    def test_wrong_author_fails(self):
        self.commit({"a.py": "x = 1\n"}, who=("CartShelf owner", "cartshelf@users.noreply.github.com"))
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("author is CartShelf owner", out)

    def test_key_value_fails_and_is_never_printed(self):
        self.commit({"a.py": f'KEY = "{self.key}"\n'})
        self.commit({"a.py": "KEY = None\n"})          # removed again: still in history
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("SteamGridDB key value", out)
        self.assertNotIn(self.key, out)

    def test_forbidden_files_media_and_token_shapes(self):
        self.commit({"accounts.json": "{}", "scrapehelper_dev.py": "", "labels/gba/x.png": b"\x89PNG",
                     "demo.zip": b"PK", "b.py": 'token = "ghp_' + "a" * 36 + '"\n'})
        code, out = self.run_check()
        self.assertEqual(code, 1)
        for want in ("forbidden file: accounts.json", "forbidden file: scrapehelper_dev.py",
                     "media folder: labels/gba/x.png", "media/archive/ROM file: demo.zip", "GitHub token"):
            self.assertIn(want, out)

    def test_public_flags_personal_paths(self):
        self.commit({"a.py": 'P = "C:/' + 'Users/alex/x"\n'})   # split so this file itself passes --public
        self.assertEqual(self.run_check()[0], 0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = push_check.main([f"{self.base}..HEAD", "--public", "--no-art"])
        self.assertEqual(code, 1)
        self.assertIn("Windows user path", out.getvalue())

    def test_public_refuses_the_working_notes(self):
        for path in ("project-notes/notes/a.md", "project-notes/START-HERE.md", "START-HERE.md"):
            base = self.git("rev-parse", "HEAD").strip()
            self.commit({path: "clean\n"})
            for public, want in ((True, 1), (False, 0)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = push_check.main([f"{base}..HEAD", "--no-art"] + (["--public"] if public else []))
                self.assertEqual(code, want, (path, out.getvalue()))
                self.assertEqual(f"public_exclude.txt): {path}" in out.getvalue(), public, path)

    def test_public_hits_placeholders_example_ips_and_dll_imports(self):
        hits = push_check.public_hits
        examples = {"192.168.1.50"}
        self.assertEqual(hits('exe=r"C:\\' + 'Users\\x\\AppData\\x.exe"', examples), [])       # one-letter placeholder
        self.assertEqual(hits("C:/" + "Users/alex/x", examples), ["Windows user path"])
        self.assertEqual(hits("use the PC's IP like 192.168.1.50", examples), [])            # listed example
        self.assertEqual(hits("host " + ".".join(["10", "0", "0", "9"]), examples), ["LAN IP"])
        self.assertEqual(hits("external 'DwmSetWindowAttribute@dwmapi.dll stdcall'", examples), [])
        self.assertEqual(hits("mail " + "someone" + "@" + "mail.test", examples), ["e-mail address"])
        self.assertIn("192.168.1.50", push_check.read_example_ips())        # the repo's reviewed list

    def test_public_allows_only_the_public_art_folders(self):
        # one build since 2026-11-22 ("CartShelf" wording only): consoles_drawn is public, _public is retired
        allowed = ["assets/carts/gb.png", "assets/consoles_drawn/nes.png", "assets/demo_labels/a--disc.png", "docs/screenshots/shelf.png"]
        refused = ["assets/consoles_drawn_public/nes.png", "assets/consoles/badge.png", "assets/scenes/splash.png",
                   "assets/consoles_drawn_old/x.png", "assets/demo_labels_old/x.png", "readme-art/x.jpg"]
        self.commit({p: b"\x89PNG" for p in allowed + refused})
        self.assertEqual(self.run_check()[0], 0)                     # private repo: images are fine
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = push_check.main([f"{self.base}..HEAD", "--public", "--no-art"])
        text = out.getvalue()
        self.assertEqual(code, 1)
        for p in refused:
            self.assertIn(f"docs/tour): {p}", text)
        for p in allowed:
            self.assertNotIn(f"): {p}", text)

    def test_gifs_only_in_the_docs_tour_and_screenshot_folders(self):
        allowed = ["docs/tour/browse.gif", "docs/screenshots/a.GIF"]
        refused = ["assets/carts/x.gif", "docs/tour/sub/x.gif", "docs/x.gif", "videos/x.gif"]
        self.commit({p: b"GIF89a" for p in allowed + refused})
        for public in (False, True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = push_check.main([f"{self.base}..HEAD", "--no-art"] + (["--public"] if public else []))
            text = out.getvalue()
            self.assertEqual(code, 1)
            for p in allowed:
                self.assertNotIn(p, text.replace("files:", ""))
            for p in ("assets/carts/x.gif", "docs/tour/sub/x.gif", "docs/x.gif"):
                self.assertIn(f"media/archive/ROM file: {p}", text)
        self.commit({"docs/tour/ok.gif": b"GIF89a" + b"\0" * 1_500_000,          # tour GIFs: up to 2 MB
                     "docs/tour/big.gif": b"GIF89a" + b"\0" * 2_100_000,
                     "docs/notes.txt": "x" * 1_100_000})                         # the rest: 1 MB
        code, out = self.run_check()
        fail_lines = [l for l in out.splitlines() if "FAIL " in l]
        self.assertFalse([l for l in fail_lines if "docs/tour/ok.gif" in l], fail_lines)
        self.assertIn("big file (2.1 MB): docs/tour/big.gif", out)
        self.assertIn("big file (1.1 MB): docs/notes.txt", out)

    def test_png_compared_with_its_draw_script(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        img = pygame.Surface((4, 4), pygame.SRCALPHA)
        img.fill((10, 20, 30, 255))
        (self.repo / "assets" / "carts").mkdir(parents=True)
        pygame.image.save(img, str(self.repo / "assets" / "carts" / "x.png"))
        (self.repo / "tools").mkdir()
        (self.repo / "tools" / "draw_x.py").write_text(DRAW)
        self.commit({"assets/carts/x.png": (self.repo / "assets/carts/x.png").read_bytes(),
                     "tools/draw_x.py": DRAW, "assets/carts/y.png": b""})
        code, out = self.run_check(art=True)
        self.assertIn("assets/carts/x.png: regenerated identically by tools/draw_x.py", out)
        self.assertIn("assets/carts/y.png: no draw script", out)
        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            push_check.main([f"{self.base}..HEAD"])
        self.assertIn("1 PNG(s) regenerated identically", quiet.getvalue())
        self.assertNotIn("files:", quiet.getvalue())
        img.fill((11, 20, 30, 255))
        pygame.image.save(img, str(self.repo / "assets" / "carts" / "x.png"))
        self.assertIn("x.png: DIFFERS", self.run_check(art=True)[1])

    def test_draw_script_outputs_outside_assets_carts(self):
        """A save into another assets folder (draw_arcade's CONSOLES) and the DRAWN_BY table (demo labels drawn
        by label(game, shape)) are checked too, not noted as 'no draw script'."""
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        cab = ('import pygame\nfrom pathlib import Path\nROOT = Path(__file__).resolve().parent.parent\n'
               'CONSOLES = ROOT / "assets" / "consoles_drawn"\n'
               'def cabinet():\n    s = pygame.Surface((4, 4), pygame.SRCALPHA)\n    s.fill((1, 2, 3, 255))\n    return s\n'
               'def main():\n    pygame.image.save(cabinet(), str(CONSOLES / "arcade.png"))\n')
        labels = ('import pygame\nCALLS = []\n'
                  'def label(game, shape):\n    s = pygame.Surface((4, 4), pygame.SRCALPHA)\n'
                  '    s.fill((5, 6, 7, 255) if (game, shape) == ("duskridge", "tall") else (9, 9, 9, 255))\n    return s\n')

        def png(rgba):
            img = pygame.Surface((4, 4), pygame.SRCALPHA)
            img.fill(rgba)
            f = Path(self.tmp.name) / "p.png"
            pygame.image.save(img, str(f))
            return f.read_bytes()
        files = {"tools/draw_arcade.py": cab, "tools/draw_demo_labels90.py": labels,
                 "assets/consoles_drawn/arcade.png": png((1, 2, 3, 255)),
                 "assets/demo_labels/duskridge--tall.png": png((5, 6, 7, 255)),
                 "assets/demo_labels/voltfist--wide.png": png((5, 6, 7, 255)),     # label() draws (9, 9, 9) for it
                 "assets/demo_labels/notes.png": png((5, 6, 7, 255))}              # not <game>--<shape>.png
        self.commit(files)
        self.assertEqual(push_check.draw_scripts()["assets/consoles_drawn/arcade.png"][1:], ("cabinet", ()))
        out = self.run_check(art=True)[1]
        self.assertIn("assets/consoles_drawn/arcade.png: regenerated identically by tools/draw_arcade.py", out)
        self.assertIn("assets/demo_labels/duskridge--tall.png: regenerated identically by tools/draw_demo_labels90.py",
                      out)
        self.assertIn("assets/demo_labels/voltfist--wide.png: DIFFERS from tools/draw_demo_labels90.py", out)
        self.assertIn("assets/demo_labels/notes.png: no draw script", out)
        self.assertNotIn("assets/carts/arcade.png", out)

    @unittest.skip("needs the Android files, not in this repository")
    def test_tv_banner_outside_the_art_folders(self):
        """android/tv/res/drawable/tv_banner.png (DRAWN_BY: android/tv/draw_banner.py draw()) is compared too, and
        --public lets it out only while it is exactly what the script draws (else FAIL); other images there: FAIL."""
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        banner = ('import pygame\n'
                  'def draw():\n    s = pygame.Surface((4, 4), pygame.SRCALPHA)\n    s.fill((3, 3, 3, 255))\n    return s\n')

        def png(rgba):
            img = pygame.Surface((4, 4), pygame.SRCALPHA)
            img.fill(rgba)
            f = Path(self.tmp.name) / "p.png"
            pygame.image.save(img, str(f))
            return f.read_bytes()
        self.commit({"android/tv/draw_banner.py": banner, "android/tv/res/drawable/tv_banner.png": png((3, 3, 3, 255))})

        def public():
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = push_check.main([f"{self.base}..HEAD", "--public", "-v"])
            return code, out.getvalue()
        out = self.run_check(art=True)[1]
        self.assertIn("android/tv/res/drawable/tv_banner.png: regenerated identically by android/tv/draw_banner.py", out)
        code, out = public()
        self.assertEqual(code, 0, out)
        self.assertNotIn("image outside the public art folders", out)
        self.commit({"android/tv/res/drawable/tv_banner.png": png((200, 0, 0, 255)),      # old wording, say
                     "android/tv/res/drawable/other.png": png((3, 3, 3, 255))})
        code, out = self.run_check(art=True)
        self.assertEqual(code, 0)
        self.assertIn("  NOTE android/tv/res/drawable/tv_banner.png: DIFFERS from android/tv/draw_banner.py", out)
        code, out = public()
        self.assertEqual(code, 1)
        self.assertIn("  FAIL android/tv/res/drawable/tv_banner.png: DIFFERS from android/tv/draw_banner.py", out)
        self.assertIn("image outside the public art folders (assets/carts, assets/consoles_drawn, assets/demo_labels, "
                      "docs/screenshots, docs/tour): android/tv/res/drawable/other.png", out)
        self.assertNotIn("image outside the public art folders (assets/carts, assets/consoles_drawn, "
                         "assets/demo_labels, docs/screenshots, docs/tour): android/tv/res/drawable/tv_banner.png", out)


    def test_ahead_fetches_and_lists_each_commit(self):
        origin = Path(self.tmp.name) / "origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
        self.git("remote", "add", "origin", str(origin))
        self.git("push", "-q", "origin", "main")
        self.commit({"a.py": "x = 1\n"})
        self.commit({"b.py": "y = 2\n"}, who=("someone", "else@example.com"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            push_check.main(["--ahead", "--no-art"])
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "2 commit(s) ahead of origin/main")
        self.assertRegex(lines[1], r"^  [0-9a-f]{7,} ok  x$")
        self.assertRegex(lines[2], r"^  [0-9a-f]{7,} BAD x$")
        self.assertTrue(lines[3].startswith("FAIL: origin/main..HEAD, 2 commit(s)"))

    def test_console_icons_are_checked_against_their_console_spec(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        import sys
        pygame.init()
        good = (10, 20, 30, 255)
        for folder in ("consoles_drawn", "consoles_drawn_public"):
            img = pygame.Surface((4, 4), pygame.SRCALPHA)
            img.fill(good)
            (self.repo / "assets" / folder).mkdir(parents=True)
            pygame.image.save(img, str(self.repo / "assets" / folder / "megadrive.png"))
        # stand-in for tools/shellstudio/consoles.py; push_check must call it plainly (wording on = "CartShelf")
        consoles = ('import pygame\n'
                    'CONSOLE_IDS = {"megadrive": "md"}\n'
                    'CALLS = []\n'
                    'def render_console(sid, max_w=680, max_h=440, mode="on"):\n'
                    '    CALLS.append((sid, max_w, max_h, mode))\n'
                    '    s = pygame.Surface((4, 4), pygame.SRCALPHA)\n    s.fill((10, 20, 30, 255))\n    return s\n')
        files = {f"assets/{f}/megadrive.png": (self.repo / f"assets/{f}/megadrive.png").read_bytes()
                 for f in ("consoles_drawn", "consoles_drawn_public")}
        files.update({"tools/shellstudio/__init__.py": "", "tools/shellstudio/consoles.py": consoles,
                      "assets/console_shells/md.json": "{}", "assets/consoles_drawn/nes.png": b""})
        self.commit(files)
        for name in ("shellstudio", "shellstudio.consoles"):
            sys.modules.pop(name, None)
        try:
            out = self.run_check(art=True)[1]
            self.assertIn("assets/consoles_drawn/megadrive.png: regenerated identically: code-drawn "
                          "(shellstudio spec assets/console_shells/md.json)", out)
            self.assertEqual(sys.modules["shellstudio.consoles"].CALLS[-1], ("megadrive", 680, 440, "on"))
            # the retired public folder is no longer spec-made art, and an icon without a spec stays flagged
            self.assertIn("assets/consoles_drawn_public/megadrive.png: no draw script", out)
            self.assertIn("assets/consoles_drawn/nes.png: no draw script", out)
            # an icon that isn't what its spec draws now (e.g. old real-name wording): NOTE, but FAIL with --public
            img = pygame.Surface((4, 4), pygame.SRCALPHA)
            img.fill((200, 0, 0, 255))
            pygame.image.save(img, str(self.repo / "assets/consoles_drawn/megadrive.png"))
            code, out = self.run_check(art=True)
            self.assertEqual(code, 0)
            self.assertIn("  NOTE assets/consoles_drawn/megadrive.png: DIFFERS from shellstudio "
                          "assets/console_shells/md.json", out)
            self.assertIn("re-export with python tools/shellstudio consoles --only megadrive", out)
            public = io.StringIO()
            with contextlib.redirect_stdout(public):
                code = push_check.main([f"{self.base}..HEAD", "--public", "--no-art"])   # --no-art ignored
            self.assertEqual(code, 1)
            self.assertIn("  FAIL assets/consoles_drawn/megadrive.png: DIFFERS from shellstudio", public.getvalue())
        finally:
            for name in ("shellstudio", "shellstudio.consoles"):
                sys.modules.pop(name, None)
            sys.path[:] = [p for p in sys.path if not p.startswith(self.tmp.name)]

    def test_shellstudio_spec_wins_over_a_draw_script(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        import pygame
        pygame.init()
        img = pygame.Surface((4, 4), pygame.SRCALPHA)
        img.fill((10, 20, 30, 255))
        carts = self.repo / "assets" / "carts"
        carts.mkdir(parents=True)
        pygame.image.save(img, str(carts / "x.png"))
        render = ('import json, pygame\n'
                  'def load(p):\n    return json.load(open(p))\n'
                  'def render(spec):\n    s = pygame.Surface((4, 4), pygame.SRCALPHA)\n'
                  '    s.fill(tuple(spec["rgba"]))\n    return s\n')
        other = DRAW.replace("(10, 20, 30, 255)", "(99, 99, 99, 255)")   # a stale draw script for x.png
        self.commit({"assets/carts/x.png": (carts / "x.png").read_bytes(), "tools/draw_x.py": other,
                     "tools/shellstudio/__init__.py": "", "tools/shellstudio/render.py": render,
                     "assets/shells/x.json": '{"media": "x", "rgba": [10, 20, 30, 255]}'})
        import sys
        sys.modules.pop("shellstudio", None)
        sys.modules.pop("shellstudio.render", None)
        try:
            out = self.run_check(art=True)[1]
            self.assertIn("x.png: regenerated identically: code-drawn (shellstudio spec assets/shells/x.json)", out)
            (self.repo / "assets/shells/x.json").write_text('{"media": "x", "rgba": [200, 20, 30, 255]}')
            self.assertIn("x.png: DIFFERS from shellstudio assets/shells/x.json", self.run_check(art=True)[1])
        finally:
            sys.modules.pop("shellstudio", None)
            sys.modules.pop("shellstudio.render", None)
            sys.path[:] = [p for p in sys.path if not p.startswith(self.tmp.name)]


if __name__ == "__main__":
    unittest.main()
