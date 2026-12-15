"""Make the two Windows zips again from their folders after the programs in them were signed (2026-12-15).

    python tools/signed_zips.py        dist/CartShelf-PC.zip   from dist/CartShelf-PC/
                                       dist/ScrapeHelper.zip   from dist/ScrapeHelper/
                                       then both scans again (make_pc.scan, make_scrape_helper.scan)

The signed release build (.github/workflows/build-windows.yml, sign: true) builds the folders and zips as usual, has
CartShelf.exe and ScrapeHelper.exe signed by SignPath, puts the signed files back into the folders, and then runs this:
a zip made before signing would still hold the unsigned programs. Same layout as the builders write (one top folder,
CartShelf/ or ScrapeHelper/, files sorted). Nothing is built, frozen or downloaded here; a folder that is missing or
fails its scan stops it (exit 1) and the zip from before is removed, so an unsigned zip can't slip into the release.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def rezip(folder: Path, zip_path: Path, top: str, compresslevel: int | None) -> int:
    """zip_path made new from folder, every file under top/. Returns the number of files."""
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    if zip_path.exists():
        zip_path.unlink()
    kw = {"compresslevel": compresslevel} if compresslevel is not None else {}
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, **kw) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"{top}/{f.relative_to(folder).as_posix()}")
                n += 1
    return n


def main() -> int:
    import make_pc
    import make_scrape_helper as helper
    ok = True
    for folder, zip_path, top, level, scan in (
            (make_pc.OUT, make_pc.ZIP, make_pc.NAME, 9, make_pc.scan),          # make_pc.assemble's settings
            (helper.OUT, helper.ZIP, helper.NAME, None, helper.scan)):          # make_scrape_helper.assemble's
        try:
            n = rezip(folder, zip_path, top, level)
        except FileNotFoundError:
            print(f"MISSING: {folder}")
            ok = False
            continue
        print(f"{zip_path.name}: {n} files from {folder.name}/")
        if not scan(zip_path):
            zip_path.unlink()
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
