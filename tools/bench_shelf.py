"""Profile scrolling a shelf on the PC, like the device diagnostics do (2026-11-21).

    python tools/bench_shelf.py [SHELF] [DATA_COPY] [--top N] [--profile]

SHELF defaults to pico8. DATA_COPY defaults to the folder tools/profile_startup.py uses
(%TEMP%/retroshelf-profile, a copy of dev_data with the label cache); run that once first.  [RENAME-STEP2]
Three runs, as in cartshelf/diagnostics.py:
  scrolling   one cart right every 8 frames, 120 frames (bench_shelf)
  holding     one cart right every 4 frames (auto-repeat), 90 frames
  stepping    one press, then 40 frames while it settles, x6
Each prints avg / 95th / worst ms of drawing (update + render) and the cart builds and smooth
resizes per frame. The PC is ~8-12x faster than the RG SP's H700: compare runs with each other.
"""
import cProfile
import io
import os
import pstats
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def pct(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, int(len(v) * p))] if v else 0.0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--") and not a.isdigit()]
    top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 25
    shelf_id = args[0] if args else "pico8"
    data = Path(args[1]) if len(args) > 1 else Path(tempfile.gettempdir()) / "retroshelf-profile"  # RENAME-STEP2
    if not data.exists():
        sys.exit(f"{data} missing: run tools/profile_startup.py first")
    import pygame
    from cartshelf import art
    from cartshelf.app import App
    from cartshelf.config import load_config
    cfg = load_config(None, str(data), dry_run=True, windowed=True, scale=1)
    app = App(cfg, headless=True)
    ids = [s.id for s in app.shelves]
    if shelf_id not in ids:
        sys.exit(f"no shelf {shelf_id}: {ids}")
    # let the background preparation finish (the device has done it long ago)
    end = time.time() + 60
    while time.time() < end and getattr(app.renderer.art, "_prep_games", None):
        time.sleep(0.5)
    time.sleep(1.0)
    app.mode = "home"
    app.enter_shelf(ids.index(shelf_id))
    app.set_index(0)
    for _ in range(30):
        app.update(1 / 60, 0)
        app.render()

    def run(label, frames, move):
        times, built, smooth = [], [], []
        for n in range(frames):
            move(n)
            app.renderer.art.begin_frame()   # what App.step does: per-frame counters
            t0 = time.perf_counter()
            app.update(1 / 60, 0)
            app.render()
            times.append((time.perf_counter() - t0) * 1000)
            time.sleep(0.012)                # real time passes, as on the device: background loading keeps up
            built.append(app.renderer.art.built_last)
            smooth.append(art.STATS["resize"])
        avg = sum(times) / len(times)
        busy = sum(1 for r in smooth if r)
        if "--worst" in sys.argv:
            n = max(range(len(times)), key=times.__getitem__)
            print(f"   worst frame #{n}: {times[n]:.2f} ms, builds {built[n]}, smooth {smooth[n]}, "
                  f"prefetch {getattr(app.renderer, 'prefetch_ms', 0):.1f} ms")
        print(f"{label:10} avg {avg:5.2f} ms  95th {pct(times, 0.95):5.2f}  worst {max(times):6.2f}"
              f"  | builds {sum(built)}  smooth resizes {sum(smooth)} (in {busy} of {frames} frames,"
              f" most in one frame {max(smooth)})")
        return times

    def scrolling(n):
        if n % 8 == 0:
            app.set_index(app.index + 1)

    def holding(n):
        if n % 4 == 0:
            app.set_index(app.index + 1)

    def stepping(n):
        if n % 40 == 0:
            app.set_index(app.index + 1)

    pr = cProfile.Profile() if "--profile" in sys.argv else None
    if pr:
        pr.enable()
    run("scrolling", 120, scrolling)
    run("holding", 90, holding)
    run("stepping", 240, stepping)
    if pr:
        pr.disable()
        for order in ("tottime", "cumulative"):
            s = io.StringIO()
            pstats.Stats(pr, stream=s).sort_stats(order).print_stats(top)
            print(s.getvalue())
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
