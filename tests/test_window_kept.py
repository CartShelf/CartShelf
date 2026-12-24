"""The display's window object stays alive as long as SDL's window points at it (display_mode._window_object)."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = """
import gc, pygame
from cartshelf import display_mode
pygame.init()
for size in ((40, 30), (60, 50)):
    pygame.display.set_mode(size)
    pygame.event.get()
    display_mode._window_object()            # nobody holds what it returns, as in gpu_carts.attach
    display_mode.place()
    gc.collect()
    junk = [object() for _ in range(2000)]
    pygame.display.set_mode((size[0] + 20, size[1]), pygame.RESIZABLE)
    seen = [e.window for e in pygame.event.get() if getattr(e, "window", None) is not None]
    assert seen, "no window event came"
    assert all(w is display_mode._KEPT[0] for w in seen), seen
    pygame.display.quit()
    pygame.display.init()
print("fine")
"""


class WindowKept(unittest.TestCase):
    def test_a_window_event_names_the_kept_object(self):
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYTHONPATH=str(ROOT))
        out = subprocess.run([sys.executable, "-c", CODE], env=env, cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-1500:])
        self.assertIn("fine", out.stdout)


if __name__ == "__main__":
    unittest.main()
