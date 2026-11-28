"""Summarise a CartShelf perf.log (cartshelf/perf.py) in a few lines.

    python tools/dev/perf_summary.py perf.log [--boot N|all] [--since HH:MM] [--until HH:MM] [--top N] [-v]

--boot: which "--- CartShelf started" run to read: -1 = the last (default), -2 the one before,
1 the first, "all" = every run
(the 8 worst runs, a line each, and the 2 worst in full; -v = every run in full). --since / --until filter the 30 s windows by their time stamp.
Prints, per run: windows, moving frames (weighted avg, worst 95th, worst frame), slow frames
(perf.py counts them all but lists only the 8 worst per window), press->screen (weighted avg,
worst), cpu range; then slow frames grouped by place + motion (e.g. "shelf gba, moving":
count listed, worst, median, what they built; the 4 worst places, all with -v); the stalls the
watchdog caught, grouped by the innermost CartShelf frame it saw (e.g. "device.py:210 wifi_connect",
always shown: they name the cause); and, with -v or --top N, the slowest lines. Read-only.
"""
import argparse
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

START = re.compile(r"^--- (?:CartShelf|RetroShelf) started (\S+ \S+)")  # OLD-NAME: files from before the rename (2026-11-28) say RetroShelf
WINDOW = re.compile(r"^(\d\d:\d\d:\d\d) (\d+) moving frames: avg ([\d.]+) ms, 95th ([\d.]+), worst ([\d.]+)"
                    r" \| slow \(>\d+ ms\) (\d+) \| press->screen avg (\d+) ms, worst (\d+) ms \(n=(\d+)\)"
                    r"(?: \| idle frames (\d+))?(?: \| cpu now (\d+) MHz)?")
SLOW = re.compile(r"^\s+slow (\d+) ms: (.*)$")
FRAME = re.compile(r"^\s+at (\S+):(\d+) (\S+)\s*$")     # watchdog: where the main thread was, innermost first
OWN = {p.name for p in (Path(__file__).resolve().parents[2] / "cartshelf").glob("*.py")} | {"main.py"}


def own_frame(stack):
    """Where CartShelf's own code was stuck: its two innermost frames, innermost first
    ('device.py:129 run <- device.py:210 wifi_connect': a generic helper alone would merge different causes),
    and the library call it was waiting in ('subprocess.py run')."""
    if not stack:
        return None, None
    own = [i for i, (f, _, _) in enumerate(stack) if f in OWN]
    if not own:
        f, line, fn = stack[0]
        return f"{f}:{line} {fn}", None
    at = " <- ".join(f"{stack[i][0]}:{stack[i][1]} {stack[i][2]}" for i in own[:2])
    i = own[0]
    via = f"{stack[i - 1][0]} {stack[i - 1][2]}" if i else None
    return at, via


def parse(text):
    """[{"started": str|None, "windows": [dict]}] in file order."""
    runs = [{"started": None, "windows": []}]
    for line in text.splitlines():
        if m := START.match(line):
            runs.append({"started": m.group(1), "windows": []})
        elif m := WINDOW.match(line):
            t, n, avg, p95, worst, slow, lat, latw, latn, idle, mhz = m.groups()
            runs[-1]["windows"].append(dict(time=t, n=int(n), avg=float(avg), p95=float(p95),
                                            worst=float(worst), slow=int(slow), lat=int(lat),
                                            lat_worst=int(latw), lat_n=int(latn), idle=int(idle or 0),
                                            mhz=int(mhz) if mhz else None, slows=[], stacks={}))
        elif (m := SLOW.match(line)) and runs[-1]["windows"]:
            runs[-1]["windows"][-1]["slows"].append((int(m.group(1)), m.group(2)))
        elif (m := FRAME.match(line)) and runs[-1]["windows"] and runs[-1]["windows"][-1]["slows"]:
            w = runs[-1]["windows"][-1]
            w["stacks"].setdefault(len(w["slows"]) - 1, []).append((m.group(1), int(m.group(2)), m.group(3)))
    return [r for r in runs if r["started"] or r["windows"]]


def place(what):
    """'shelf gba, moving, carts drawn 1 (built 1), ...' -> ('shelf gba, moving', 'built 1 ...')."""
    parts = [p.strip() for p in what.split(",")]
    key = ", ".join(parts[:2])
    extra = []
    for p in parts[2:]:
        if (m := re.match(r"carts drawn \d+ \(built (\d+)\)", p)) and m.group(1) != "0":
            extra.append(f"built {m.group(1)}")
        elif (m := re.match(r"(prefetch|new texts|smooth resizes) (\d+)", p)) and m.group(2) != "0":
            extra.append(p)
        elif (m := re.match(r"labels loaded here (\d+)", p)) and m.group(1) != "0":
            extra.append(p)
    return key, extra


def summarise(run, since=None, until=None, top=5, groups=None):
    ws = [w for w in run["windows"] if (not since or w["time"] >= since) and (not until or w["time"] <= until)]
    out = [f"run started {run['started'] or '(before the first start line)'}: {len(ws)} window(s)"
           + (f" {ws[0]['time']}-{ws[-1]['time']}" if ws else "")]
    if not ws:
        return out
    frames = sum(w["n"] for w in ws)
    avg = sum(w["avg"] * w["n"] for w in ws) / frames if frames else 0
    presses = sum(w["lat_n"] for w in ws)
    lat = sum(w["lat"] * w["lat_n"] for w in ws) / presses if presses else 0
    out.append(f"  moving frames {frames}: avg {avg:.1f} ms, worst 95th {max(w['p95'] for w in ws):.1f}"
               f", worst {max(w['worst'] for w in ws):.1f}")
    listed = sum(len(w["slows"]) for w in ws)
    out.append(f"  slow (>33 ms): {sum(w['slow'] for w in ws)} counted, {listed} listed"
               f" | press->screen avg {lat:.0f} ms, worst {max(w['lat_worst'] for w in ws)} ms (n={presses})")
    mhz = [w["mhz"] for w in ws if w["mhz"]]
    if mhz:
        out.append(f"  cpu at window ends: {min(mhz)}-{max(mhz)} MHz")
    places = defaultdict(list)
    for w in ws:
        for ms, what in w["slows"]:
            key, extra = place(what)
            places[key].append((ms, extra))
    if places:
        out.append("  slow frames by place:")
        ranked = sorted(places.items(), key=lambda kv: -max(i[0] for i in kv[1]))
        for key, items in ranked[:groups]:
            ms = [i[0] for i in items]
            causes = defaultdict(list)         # "new texts" -> [15, 9]: one value per frame that had it
            for _, extra in items:
                for e in extra:
                    name, value = re.match(r"(\D+?) (\d+)", e).groups()
                    causes[name].append(int(value))
            why = ", ".join(f"{c} in {len(v)} (max {max(v)})"
                            for c, v in sorted(causes.items(), key=lambda kv: -len(kv[1])))
            out.append(f"    {key}: {len(ms)}, worst {max(ms)}, median {statistics.median(ms):.0f}"
                       + (f" ({why})" if why else " (nothing built/loaded)"))
        if groups is not None and len(ranked) > groups:
            out.append(f"    ... {len(ranked) - groups} more place(s) (-v)")
    # the watchdog's stacks name the CAUSE of a stall: always shown (a 10 s freeze in wifi_connect must not hide)
    stalls = defaultdict(list)
    for w in ws:
        for i, stack in w.get("stacks", {}).items():
            ms, what = w["slows"][i]
            at, via = own_frame(stack)
            stalls[at].append((ms, ", ".join(p.strip() for p in what.split(",")[:2]), via, w["time"]))
    if stalls:
        out.append(f"  stalls the watchdog caught (main thread stuck > 0.5 s): {sum(map(len, stalls.values()))}")
        for at, items in sorted(stalls.items(), key=lambda kv: -max(i[0] for i in kv[1])):
            ms, where_, via, t = max(items)
            out.append(f"    {at}: {len(items)}, worst {ms} ms at {t} ({where_})" + (f", waiting in {via}" if via else ""))
    if top:
        worst = sorted(((ms, w["time"], what) for w in ws for ms, what in w["slows"]), reverse=True)[:top]
        if worst:
            out.append(f"  {len(worst)} slowest:")
            out += [f"    {t} {ms} ms: {what[:150]}" for ms, t, what in worst]
    return out


ALL_LINES, ALL_FULL = 8, 2


def worst_of(run, since=None, until=None):
    return max((w["worst"] for w in run["windows"] if (not since or w["time"] >= since) and (not until or w["time"] <= until)),
               default=0.0)


def overview(runs, since=None, until=None, top=0):
    """--boot all, short: the worst runs a line each (no run's watchdog stalls are left out), the very worst in full."""
    ranked = sorted((r for r in runs if worst_of(r, since, until)), key=lambda r: -worst_of(r, since, until))
    out = [f"{len(runs)} run(s), {len(ranked)} with frames; worst first:"]
    for i, run in enumerate(ranked):
        ws = [w for w in run["windows"] if (not since or w["time"] >= since) and (not until or w["time"] <= until)]
        stalls = sum(len(w["stacks"]) for w in ws)
        if i < ALL_LINES or stalls:
            frames = sum(w["n"] for w in ws)
            avg = sum(w["avg"] * w["n"] for w in ws) / frames if frames else 0
            out.append(f"  {run['started'] or '(no start line)'}: worst {worst_of(run, since, until):.0f} ms, avg {avg:.1f}, "
                       f"{sum(w['slow'] for w in ws)} slow of {frames}" + (f", {stalls} stall(s)" if stalls else ""))
    if len(ranked) > ALL_LINES:
        out.append(f"  (the other runs without a stall: worst {worst_of(ranked[ALL_LINES], since, until):.0f} ms or less; -v = all)")
    for run in ranked[:ALL_FULL]:
        out += summarise(run, since, until, top, groups=4)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("log", type=Path)
    ap.add_argument("--boot", default="-1", help='run number: -1 last (default), -2, 1 first, or "all"')
    ap.add_argument("--since", help="HH:MM[:SS], keep windows at or after this time")
    ap.add_argument("--until", help="HH:MM[:SS], keep windows at or before this time")
    ap.add_argument("--top", type=int, default=None, help="slowest lines to list (default 0, 5 with -v)")
    ap.add_argument("-v", "--verbose", action="store_true", help="every place group + the 5 slowest lines")
    a = ap.parse_args(argv)
    runs = parse(a.log.read_text(encoding="utf-8", errors="replace"))
    if not runs:
        print("no perf data")
        return 1
    if a.boot != "all":
        i = int(a.boot)
        try:
            runs = [runs[i - 1 if i > 0 else i]]
        except IndexError:
            print(f"no run {i}: the log has {len(runs)}")
            return 2
    if a.boot == "all" and not a.verbose and len(runs) > ALL_FULL:
        print("\n".join(overview(runs, a.since, a.until, a.top or 0)))
        return 0
    for run in runs:
        top = a.top if a.top is not None else (5 if a.verbose else 0)
        print("\n".join(summarise(run, a.since, a.until, top, groups=None if a.verbose else 4)))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _usage import logged
    sys.exit(logged("perf_summary", main))
