"""Film the shelf animations as strips of frames, to check them without a device.

    python tools/animation_strips.py OUT_DIR

Writes one PNG per animation (cart / disc / box insert and eject, shelf entry,
favorite hop, end-of-shelf wobble, discs rolling), each a row of frames.
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

FRAME_W, FRAME_H, COLS = 360, 240, 6


def step(app, seconds, fps=60):
    for _ in range(int(seconds * fps)):
        app.update(1 / fps, 0)


def film(app, seconds, frames):
    shots = []
    for k in range(frames):
        app.render()
        shots.append(pygame.transform.smoothscale(app.canvas, (FRAME_W, FRAME_H)))
        step(app, seconds / (frames - 1) if frames > 1 else 0)
    return shots


def save(shots, path, title):
    rows = (len(shots) + COLS - 1) // COLS
    sheet = pygame.Surface((FRAME_W * COLS, FRAME_H * rows + 26))
    sheet.fill((255, 255, 255))
    sheet.blit(pygame.font.Font(None, 26).render(title, True, (0, 0, 0)), (6, 4))
    for i, shot in enumerate(shots):
        sheet.blit(shot, ((i % COLS) * FRAME_W, 26 + (i // COLS) * FRAME_H))
        pygame.draw.rect(sheet, (255, 255, 255), ((i % COLS) * FRAME_W, 26 + (i // COLS) * FRAME_H,
                                                   FRAME_W, FRAME_H), 2)
    pygame.image.save(sheet, str(path))


def open_shelf(app, sid):
    app.mode = "home"
    app.fx.clear()
    app.enter_shelf([s.id for s in app.shelves].index(sid))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "anim_out")
    out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    data = out / "data"
    for name in ("state.json", "config.json"):
        (data / name).unlink(missing_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from make_dev_roms import ensure                 # a fresh clone has no dev_roms/ (gitignored)
    cfg = load_config(str(ensure()), str(data), dry_run=True, windowed=True, scale=1)
    app = App(cfg, headless=True)
    pygame.font.init()

    for sid, label in (("gba", "cart"), ("psx", "disc"), ("ports", "box")):
        open_shelf(app, sid)
        step(app, 1.0)
        dur = {"cart": 1.05, "disc": 1.35, "box": 0.85}[label]
        app.on_action("a")
        shots = film(app, dur * 0.98, 12)
        save(shots, out / f"{label}_insert.png", f"{label}: insert (A pressed), {dur}s")
        app.toast = None
        shots = film(app, {"cart": 0.75, "disc": 1.1, "box": 0.6}[label] * 0.98, 12)
        save(shots, out / f"{label}_eject.png", f"{label}: eject (back from the game)")
        app.toast = None

    for sid in ("nes", "psx"):
        open_shelf(app, sid)
        save(film(app, 0.8, 6), out / f"enter_{sid}.png", f"opening {sid}: shelf entry")

    open_shelf(app, "n64")
    step(app, 1.0)
    app.on_action("select")
    app.toast = None
    save(film(app, 0.5, 6), out / "favorite_hop.png", "favorite: hop and sparkles")
    app.on_action("left")
    save(film(app, 0.35, 6), out / "end_wobble.png", "pushing past the start of the shelf: wobble")

    open_shelf(app, "psx")
    step(app, 1.0)
    app.on_action("right")
    save(film(app, 0.4, 6), out / "disc_roll.png", "discs rolling to the next game")
    print(f"saved strips to {out}")


if __name__ == "__main__":
    main()
