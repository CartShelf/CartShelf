"""Render screenshots without a window, by driving the app with button presses.

    python tools/preview.py OUT_DIR
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

SCRIPT = [
    ("shot", "01_systems"),
    ("press", "right"), ("press", "right"),
    ("shot", "02_systems_scrolled"),
    ("press", "a"), ("shot", "03_shelf"),
    ("press", "right"), ("press", "select"), ("settle", 2.5), ("shot", "04_favorite"),
    ("press", "r"), ("shot", "05_shelf_2"),
    ("press", "r"), ("shot", "06_shelf_3"),
    ("press", "r"), ("shot", "07_shelf_4"),
    ("press", "r"), ("shot", "08_shelf_5"),
    ("press", "r"), ("shot", "09_shelf_6"),
    ("press", "r"), ("shot", "10_shelf_7"),
    ("press", "r"), ("shot", "11_shelf_8"),
    ("press", "r"), ("shot", "12_shelf_9"),
    ("press", "r"), ("shot", "13_shelf_10"),
    ("press", "a"), ("shot", "14_dry_run_launch"),
    ("press", "start"), ("shot", "15_menu"),
    ("press", "b"), ("press", "b"), ("shot", "16_back_home"),
    # START menu pages. Layout "A" (2026-11-21): 0 This game, 1 Look, 2 Games & Library, 3 Game Settings,
    # 4 Display & Sound, 5 Controls & Wi-Fi, 6 Accounts, 7 System; right = next tile (wraps).
    # Shot names kept from the old layout.
    ("press", "start"), ("shot", "17_main_menu"),
    ("press", "right"), ("press", "right"), ("press", "right"), ("press", "a"), ("shot", "18_game_settings"),
    ("row", ("Shader", "Window", "Night light")), ("press", "right"), ("press", "right"),     # by name: a new row above must not move it
    ("shot", "19_shader_changed"),
    ("row", ("Per-system settings", "Interface sounds", "Brightness")), ("press", "a"),
    ("shot", "20_pick_system"),
    ("press", "a"), ("press", "a"), ("shot", "21_system_settings"),
    ("press", "b"), ("press", "b"), ("press", "b"), ("press", "b"), ("press", "right"), ("press", "a"),
    ("press", "right"), ("press", "down"), ("press", "left"), ("shot", "22_display_sound"),
    ("press", "b"), ("press", "right"), ("press", "a"), ("shot", "23_network"),
    ("press", "b"), ("press", "right"), ("press", "a"), ("press", "a"), ("shot", "24_achievements"),
    ("press", "b"), ("press", "b"), ("press", "left"), ("press", "left"), ("press", "left"), ("press", "left"),
    ("press", "a"), ("shot", "25_cart_art"),
    ("press", "b"), ("press", "right"), ("press", "right"), ("press", "right"), ("press", "right"),
    ("press", "a"), ("press", "down"), ("press", "a"), ("press", "a"), ("shot", "26_keyboard"),
    ("press", "select"), ("press", "b"), ("press", "b"), ("press", "left"), ("press", "left"), ("press", "left"),
    ("press", "left"), ("press", "left"), ("press", "a"), ("shot", "27_interface"),
    ("press", "b"), ("press", "left"), ("press", "left"), ("press", "a"), ("press", "a"), ("shot", "28_system_info"),
    ("press", "b"), ("shot", "29_quit"),
]


def settle(app, seconds=1.0):
    t = 0.0
    while t < seconds:
        app.update(1 / 60, time.monotonic() + t)
        t += 1 / 60


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "preview")
    out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    data = out / "data"
    for name in ("state.json", "batocera.conf", "config.json"):
        (data / name).unlink(missing_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from make_dev_roms import ensure                 # a fresh clone has no dev_roms/ (gitignored)
    cfg = load_config(str(ensure()), str(data), dry_run=True, windowed=True, scale=1)
    app = App(cfg, headless=True)
    for kind, arg in SCRIPT:
        if kind == "press":
            app.on_action(arg)
            settle(app, 0.6)
        elif kind == "settle":
            settle(app, float(arg))
        elif kind == "row":   # down to the first of these rows the page has (each step a press, as before)
            labels = [i.label for i in app.menu.items] if app.menu is not None else []
            want = next((labels.index(w) for w in arg if w in labels), None)
            if want is None:
                raise SystemExit(f"preview: none of {arg} on {getattr(app.menu, 'title', None)}: {labels}")
            for _ in range(len(labels)):
                if app.menu.sel == want:
                    break
                app.on_action("down")
                settle(app, 0.6)
        else:
            if not arg.startswith(("04_", "14_")):  # keep toasts only where they are the point
                app.toast = None
            app.render()
            pygame.image.save(app.canvas, str(out / f"{arg}.png"))
    print(f"saved {len(list(out.glob('*.png')))} screenshots to {out}")


if __name__ == "__main__":
    main()
