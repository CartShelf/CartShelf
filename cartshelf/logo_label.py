"""The "logo label" (owner's pick B, 2026-12-19): with no scan of the real label, a cart shows the game's own logo
(libretro's Named_Logos) over a dimmed, blurred copy of its box art, on every cart shape.

Download art (scraper.ScrapeJob) files the two pictures where the Scrape Helper's "logo over art" pair goes, so the
existing drawing does the rest (library.shape_files -> "hero" / "logoart", art.shape_pick -> label_fit.compose):
  <data_dir>/shapes/<system>/<rom name>/logo.png         the logo, as downloaded
  <data_dir>/shapes/<system>/<rom name>/herobox.png|jpg  the box art, as downloaded; "herobox" tells the drawing to blur
                                                         and dim it (label_fit.box_ground, Compose.blur)
Nothing is decoded while downloading (SP 4 2026-12-19: blurring there gave 206-216 ms frames on the shelf): the
label is drawn like any other, by the art cache. art.LOGO_LABELS turns the look on (config logo_labels); off = box art
as before. A label scan or cart photo still wins.
"""
from __future__ import annotations

from pathlib import Path

HERO = "herobox"


def folder(data_dir: Path, system_id: str, stem: str) -> Path:
    return Path(data_dir) / "shapes" / system_id / stem


def has_pair(data_dir: Path, system_id: str, stem: str) -> bool:
    f = folder(data_dir, system_id, stem)
    return (f / "logo.png").is_file() and any((f / (HERO + ext)).is_file() for ext in (".png", ".jpg"))


def _write(target: Path, data: bytes) -> None:
    """Written beside the game's folder first (a half-written file inside it would be listed as one of its pictures)."""
    from . import safe_fs
    tmp = target.parent.parent / f".{target.parent.name}.{target.name}.part"
    tmp.write_bytes(data)
    safe_fs.replace(tmp, target)


def save_pair(data_dir: Path, system_id: str, stem: str, box: bytes, logo: bytes) -> bool:
    """Writes logo.png + herobox.png|jpg for this game; False (nothing written) when either picture is unusable."""
    from .scraper import image_ext
    ext = image_ext(box)
    if image_ext(logo) != ".png" or not ext:     # libretro's logos are transparent PNGs; anything else isn't one
        return False
    f = folder(data_dir, system_id, stem)
    f.mkdir(parents=True, exist_ok=True)
    for old in (".png", ".jpg"):
        if old != ext:
            (f / (HERO + old)).unlink(missing_ok=True)
    _write(f / (HERO + ext), box)
    _write(f / "logo.png", logo)
    return True
