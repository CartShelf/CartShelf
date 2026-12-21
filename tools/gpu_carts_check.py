"""Turned carts on the GPU (cartshelf/gpu_carts.py) against the CPU turn (tilt3d.py): pictures + timings (2026-12-20).

    python tools/gpu_carts_check.py OUT_DIR [--shelf gba] [--cpu]

Needs a real SDL renderer, so not the dummy driver: on Linux run it under Xvfb (xvfb-run -s "-screen 0 800x600x24"),
on Windows as it is. Opens a 720x480 SCALED window, enters the shelf, then:
  shots     rest, three moments of a one-step move, rest again (OUT_DIR/gpu-*.png or cpu-*.png with --cpu)
  timing    25 presses (a step every 8 frames) + a held run (every 4): draw (update+render) and show (present) ms
On the SP the same numbers come from perf.log; this is for comparing the two paths on one machine.
"""
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))] if v else 0.0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0] if args else "gpu-check")
    out.mkdir(parents=True, exist_ok=True)
    shelf_id = sys.argv[sys.argv.index("--shelf") + 1] if "--shelf" in sys.argv else "gba"
    cpu = "--cpu" in sys.argv
    os.environ["CARTSHELF_GPU_CARTS"] = "0" if cpu else "1"
    import pygame
    from cartshelf.app import App
    from cartshelf.config import load_config
    from cartshelf import gpu_carts
    from make_dev_roms import ensure
    data = out / "data"
    for name in ("state.json", "batocera.conf", "config.json"):
        (data / name).unlink(missing_ok=True)
    cfg = load_config(str(ensure()), str(data), dry_run=True, windowed=True, scale=1)
    app = App(cfg, headless=True)
    # the handheld's screen: 720 x 480 through SDL's renderer (what App._open_display does with gpu_carts on)
    app.window = pygame.display.set_mode((cfg.width, cfg.height), pygame.SCALED)
    app.canvas = app.window
    app._gpu = None
    ok = gpu_carts.GPU.attach(cfg)
    print(f"pygame {pygame.version.ver} SDL {pygame.get_sdl_version()} driver {pygame.display.get_driver()} "
          f"gpu carts: {gpu_carts.GPU.why} ({gpu_carts.GPU.driver})")
    if not cpu and not ok:
        return 2
    ids = [s.id for s in app.shelves]
    app.mode = "home"
    app.enter_shelf(ids.index(shelf_id))
    app.set_index(1)
    t = [0.0]

    def frame(dt=1 / 60):
        app.renderer.art.begin_frame()
        t0 = time.perf_counter()
        app.update(dt, t[0])
        app.render()
        t1 = time.perf_counter()
        app.present()
        t2 = time.perf_counter()
        t[0] += dt
        return (t1 - t0) * 1000, (t2 - t1) * 1000

    def shot(name):
        if cpu:
            app.update(0, t[0])
            app.render()
            pic = app.canvas.copy()
            app.present()
        else:
            gpu_carts.SHOT[0] = True
            app.update(0, t[0])
            app.render()
            app.present()
            pic = gpu_carts.SHOT[1] if gpu_carts.SHOT[0] is None and gpu_carts.SHOT[1] is not None else app.canvas.copy()
            gpu_carts.SHOT[1] = None
            gpu_carts.SHOT[0] = None
        pygame.image.save(pic, str(out / f"{'cpu' if cpu else 'gpu'}-{name}.png"))

    for _ in range(60):
        frame()
    app.on_action("select")                  # a favourite: its star sticker rides on the turned cart (decal)
    app.set_index(app.index + 1)
    app.on_action("select")
    app.set_index(app.index - 1)
    for _ in range(240):                     # everything made, the shelf at rest
        frame()
        time.sleep(0.002)
    app.toast = None
    shot("1-rest")
    app.set_index(app.index + 1)
    for n, name in ((3, "2-moving-early"), (6, "3-moving-mid"), (10, "4-moving-late")):
        while app.index is not None and n > 0:
            frame()
            n -= 1
        shot(name)
    for _ in range(120):
        frame()
    shot("5-rest-again")

    def run(label, frames, every):
        draw, show = [], []
        for n in range(frames):
            if n % every == 0:
                app.set_index(app.index + (1 if (n // every) % 6 < 3 else -1))
            d, s = frame()
            draw.append(d)
            show.append(s)
            time.sleep(0.004)
        tot = [a + b for a, b in zip(draw, show)]
        print(f"{label:9} draw avg {sum(draw)/len(draw):5.2f} 95th {pct(draw, .95):5.2f} | show avg {sum(show)/len(show):5.2f} "
              f"95th {pct(show, .95):5.2f} | total avg {sum(tot)/len(tot):5.2f} 95th {pct(tot, .95):5.2f} worst {max(tot):6.2f}")

    for _ in range(60):
        frame()
    g0 = dict(gpu_carts.GPU.stats)
    run("presses", 25 * 8, 8)
    run("held", 120, 4)
    g = gpu_carts.GPU.stats
    print(f"gpu frames {g['frames'] - g0['frames']}, uploads {g['uploads'] - g0['uploads']}, vsync {gpu_carts.GPU.vs_pref}:{gpu_carts.GPU._vs_now}")
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
