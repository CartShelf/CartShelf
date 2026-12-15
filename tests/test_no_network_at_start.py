"""R1 (manager 2026-12-03): a start loads none of the network code. The picture sites' log-ins came from scraper.py, whose
imports (http.client -> the email package, urllib.request -> ssl, ...) were ~60 ms on the PC and most of the SP's 906 ms
"renderer" start-up step at a cold boot. Now accounts.py holds them, and self_update imports urllib only to fetch."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NETWORK = ("cartshelf.scraper", "urllib.request", "http.client", "email", "email.parser", "ssl")

# (no unittest.mock in there: it imports asyncio, which imports ssl. This PC is no device anyway: config.on_device is False)
START = """
import sys
already = set(sys.modules)
import tempfile, shutil
from pathlib import Path
from cartshelf import app as app_mod, config, self_update
assert not config.on_device()
tmp = Path(tempfile.mkdtemp())
(tmp / "roms" / "gb").mkdir(parents=True)
(tmp / "roms" / "gb" / "A.gb").write_bytes(b"x")
cfg = config.load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True)
a = app_mod.App(cfg, headless=False)
a.render()
print("accounts:", type(a.accounts).__module__)
self_update.after_start(a)            # (frame START_FRAMES of every start: often the eject after a game)
a.renderer.art.stop(10.0)
import pygame
pygame.quit()
shutil.rmtree(tmp, ignore_errors=True)
print("loaded:", sorted(m for m in NETWORK if m in sys.modules and m not in already))
"""


class NoNetworkCodeAtStart(unittest.TestCase):
    def test_a_start_and_its_first_frames_load_no_network_code(self):
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYGAME_HIDE_SUPPORT_PROMPT="1", CARTSHELF_DEV_NOLOG="1")
        code = f"NETWORK = {NETWORK!r}\n" + START
        r = subprocess.run([sys.executable, "-B", "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.strip().splitlines()
        self.assertIn("accounts: cartshelf.accounts", lines, r.stdout)    # the log-ins are still loaded at start
        self.assertEqual(lines[-1], "loaded: []", r.stdout + r.stderr)

    def test_scraper_accounts_is_the_same_class(self):
        from cartshelf import accounts, scraper
        self.assertIs(scraper.Accounts, accounts.Accounts)

    def test_accounts_imports_nothing_of_the_network(self):
        text = (ROOT / "cartshelf" / "accounts.py").read_text(encoding="utf-8")
        for name in ("urllib", "http", "ssl", "socket", "from .scraper", "import scraper"):
            self.assertNotIn(f"import {name}" if not name.startswith(("from", "import")) else name, text)


if __name__ == "__main__":
    unittest.main()
