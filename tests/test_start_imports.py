"""What every start imports (owner 2026-12-02, "exiting a game and returning to cartshelf still feels slow"; SP importtime: urllib.request
91 ms of importing CartShelf, pulled in only by the RetroAchievements modules). The web modules load when a request is made, not at
start; the requests themselves work as before."""
import io
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

HEAVY = ("urllib.request", "http.client", "email.parser")


class StartImports(unittest.TestCase):
    def test_the_app_starts_without_the_web_modules(self):
        code = ("import sys, os; sys.modules['pkg_resources'] = None; os.environ['SDL_VIDEODRIVER'] = 'dummy'; "
                "import cartshelf.app, cartshelf.ra_menus, cartshelf.ra_progress, cartshelf.ra_badges; "
                f"print('loaded', [m for m in {HEAVY!r} if m in sys.modules])")
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        self.assertIn("loaded []", out.stdout)

    def test_the_requests_still_work(self):
        from cartshelf import ra_badges, ra_progress

        class Resp(io.BytesIO):
            status = 200
            headers = {"Content-Type": "application/json"}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False
        with mock.patch("urllib.request.urlopen", return_value=Resp(b'{"a": 1}')) as url:
            status, body, headers = ra_progress.http_get("https://example.invalid/API?y=key")
        self.assertEqual((status, body, headers), (200, b'{"a": 1}', {"Content-Type": "application/json"}))
        self.assertEqual(url.call_args[0][0].get_header("Accept"), "application/json")
        with mock.patch("urllib.request.urlopen", return_value=Resp(b"png")):
            self.assertEqual(ra_badges.http_get("https://example.invalid/Badge/1.png"), (200, b"png"))
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")):
            with self.assertRaises(ra_progress.RAError) as caught:
                ra_progress.http_get("https://example.invalid/API?y=key")
            self.assertNotIn("key", str(caught.exception))                  # no address in the text
            self.assertEqual(ra_badges.http_get("https://example.invalid/Badge/1.png"), (0, b""))


if __name__ == "__main__":
    unittest.main()
