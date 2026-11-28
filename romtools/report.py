"""The report: one HTML page (phone width, the Scrape Helper's dark "Shelf" colours) and a PNG
picture of a shorter version of it, to read on a phone.

The PNG is made by Microsoft Edge in headless mode (it ships with Windows) with its own throw-away
profile folder in ROM Tools' cache (the owner's Edge profile is never used), then trimmed with
pygame. No Edge = HTML only.
"""
from __future__ import annotations

import html
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from cartshelf.systems import BY_ID

from . import VERSION, checks, identify, store

C = dict(bg="#18181e", panel="#1e202a", fg="#f0ece2", dim="#9698a0", accent="#f0ba50", line="#3c3e48",
         field="#2a2c36", fix="#e06250", check="#f0ba50", info="#7c9cd8", ok="#7cc08a")
EDGE = (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
WIDTH = 480
WINDOW = 500        # Edge's headless window is never narrower than ~500 px
SEV_NAME = {"fix": "To fix", "check": "To check", "info": "Good to know"}


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _sys(sid: str) -> str:
    s = BY_ID.get(sid)
    return s.short if s else (sid or "?")


def build_html(res: checks.Result, lib=None, src=None, limit: int | None = None, title="Library report") -> str:
    probs = res.by_severity()
    sev = Counter(p.severity for p in probs)
    when = time.strftime("%Y-%m-%d %H:%M")
    css = f"""
    *{{box-sizing:border-box;overflow-wrap:anywhere}} html,body{{overflow-x:hidden}} body{{margin:0;background:{C['bg']};color:{C['fg']};font:15px/1.4 'Segoe UI',system-ui,sans-serif}}
    .page{{max-width:{WIDTH}px;width:100%;margin:0 auto;padding:16px}}
    h1{{font-size:22px;margin:0}} .sub{{color:{C['dim']};font-size:12.5px;margin:2px 0 14px;word-break:break-all}}
    .tiles{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:12px}}
    .tile{{background:{C['panel']};border-radius:10px;padding:8px 6px;text-align:center}}
    .tile b{{display:block;font-size:22px}} .tile span{{font-size:11.5px;color:{C['dim']}}}
    .chips{{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px}}
    .chip{{background:{C['field']};border-radius:99px;padding:2px 9px;font-size:12.5px}}
    .chip i{{font-style:normal;color:{C['dim']}}}
    .sev{{font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;margin:16px 0 6px}}
    .card{{background:{C['panel']};border-radius:10px;padding:10px 12px;margin-bottom:8px;border-left:4px solid var(--c)}}
    .card h3{{margin:0 0 4px;font-size:14.5px;display:flex;justify-content:space-between;gap:8px}}
    .card h3 span{{color:{C['dim']};font-weight:400}}
    .item{{padding:5px 0;border-top:1px solid {C['line']};font-size:13px}}
    .item:first-of-type{{border-top:0}}
    .item b{{font-weight:600;word-break:break-word}} .item .d{{color:{C['dim']};display:block}}
    .tag{{display:inline-block;background:{C['field']};border-radius:5px;padding:0 5px;margin-right:5px;font-size:11.5px;color:{C['fg']}}}
    .more{{color:{C['dim']};font-size:12.5px;padding-top:4px}}
    .note{{color:{C['dim']};font-size:12.5px;margin:4px 0}}
    .foot{{color:{C['dim']};font-size:11.5px;margin-top:16px;border-top:1px solid {C['line']};padding-top:8px}}
    """
    out = [f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>ROM Tools report</title><style>{css}</style></head><body><div class='page'>"]
    out.append(f"<h1>{_e(title)}</h1>")
    where = " + ".join(_e(s.root) for s in (lib, src) if s is not None)
    out.append(f"<div class='sub'>{when} · {where}</div>")
    games = sum(res.counts.values())
    out.append("<div class='tiles'>")
    for label, n, col in (("games" if lib else "new files", games or sum(res.source_counts.values()), C['fg']),
                          ("to fix", sev.get("fix", 0), C['fix']), ("to check", sev.get("check", 0), C['check']),
                          ("notes", sev.get("info", 0), C['info'])):
        out.append(f"<div class='tile'><b style='color:{col}'>{n}</b><span>{label}</span></div>")
    out.append("</div>")
    counts = res.counts or res.source_counts
    if counts:
        out.append("<div class='chips'>")
        for sid, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            out.append(f"<span class='chip'>{_e(_sys(sid))} <i>{n}</i></span>")
        out.append("</div>")
    for note in res.notes:
        out.append(f"<div class='note'>{_e(note)}</div>")
    by = defaultdict(list)
    for p in probs:
        by[(p.severity, p.kind)].append(p)
    last = None
    if not probs:
        out.append(f"<div class='card' style='--c:{C['ok']}'><h3>Nothing to fix</h3></div>")
    for (severity, kind), items in by.items():
        if severity != last:
            out.append(f"<div class='sev' style='color:{C[severity]}'>{SEV_NAME[severity]}</div>")
            last = severity
        out.append(f"<div class='card' style='--c:{C[severity]}'><h3>{_e(checks.KINDS.get(kind, kind))}<span>{len(items)}</span></h3>")
        shown = items if limit is None else items[:limit]
        for p in shown:
            out.append(f"<div class='item'><span class='tag'>{_e(_sys(p.system))}</span><b>{_e(p.title)}</b>"
                       f"<span class='d'>{_e(p.detail)}</span></div>")
        if len(shown) < len(items):
            out.append(f"<div class='more'>+ {len(items) - len(shown)} more in the full report</div>")
        out.append("</div>")
    out.append(f"<div class='foot'>CartShelf ROM Tools {VERSION}. Read-only report: nothing was changed, "
               f"downloaded or deleted.</div></div></body></html>")
    return "".join(out)


def edge() -> str | None:
    for p in EDGE:
        if os.path.isfile(p):
            return p
    return None


def png_from_html(html_path: Path, png_path: Path, height: int = 4000, timeout: int = 60) -> str:
    """"" when done, else why not."""
    exe = edge()
    if not exe:
        return "Microsoft Edge not found: HTML report only"
    profile = store.cache_dir() / "edge-profile"
    profile.mkdir(parents=True, exist_ok=True)
    args = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
            "--mute-audio", f"--user-data-dir={profile}", "--force-device-scale-factor=2",
            f"--window-size={WINDOW},{height}", f"--screenshot={png_path.resolve()}", html_path.resolve().as_uri()]
    try:
        subprocess.run(args, capture_output=True, timeout=timeout,
                       creationflags=(identify.NO_WINDOW | identify.BELOW_NORMAL) if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Edge failed: {exc}"
    # Edge's launcher can exit before its child process has written the file: wait until the size settles
    last, end = -1, time.monotonic() + 30
    while time.monotonic() < end:
        size = png_path.stat().st_size if png_path.is_file() else -1
        if size > 0 and size == last:
            break
        last = size
        time.sleep(0.5)
    if not png_path.is_file():
        return "Edge made no picture"
    _trim(png_path)
    return ""


def _trim(png_path: Path) -> None:
    """Cut the empty background off the bottom of the picture."""
    try:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        img = pygame.image.load(str(png_path))
        w, h = img.get_size()
        bg = img.get_at((2, h - 2))
        bottom = h
        for y in range(h - 1, 0, -4):
            if any(img.get_at((x, y)) != bg for x in range(0, w, 6)):
                bottom = min(h, y + 40)
                break
        if bottom < h - 8:
            pygame.image.save(img.subsurface((0, 0, w, bottom)).copy(), str(png_path))
    except Exception:
        pass


def write(res: checks.Result, lib=None, src=None, out_dir: Path | None = None, picture: bool = True) -> dict:
    """Writes report.html (everything) and report.png (6 a kind). Returns their paths + any note."""
    out_dir = Path(out_dir) if out_dir else store.reports_dir() / time.strftime("%Y-%m-%d_%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    title = "Library report" if lib and not src else "Import check" if src and not lib else "Library + import check"
    full = out_dir / "report.html"
    full.write_text(build_html(res, lib, src, None, title), encoding="utf-8")
    got = {"html": str(full), "png": "", "note": "", "folder": str(out_dir)}
    if res.no_art:
        lst = out_dir / "no-art.txt"
        lst.write_text("# games without art (system<TAB>path below roms), for the Scrape Helper\n" +
                       "".join(f"{s}\t{r}\n" for s, r in res.no_art), encoding="utf-8")
        got["no_art"] = str(lst)
    if picture:
        short = out_dir / "report-phone.html"
        short.write_text(build_html(res, lib, src, 6, title), encoding="utf-8")
        items = sum(min(6, n) for n in Counter((p.severity, p.kind) for p in res.problems).values())
        height = min(16000, 700 + items * 95 + len(set(p.kind for p in res.problems)) * 70)
        png = out_dir / "report.png"
        got["note"] = png_from_html(short, png, height)
        if not got["note"]:
            got["png"] = str(png)
    return got
