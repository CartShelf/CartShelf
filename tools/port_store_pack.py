"""Pack a port update for the private port store (cartshelf/port_store.py) and add it to store.json.

    python tools/port_store_pack.py SRC --id ftl --title "FTL" --version 1.3 --sh FTL.sh --store STORE_DIR
        [--notes "What's new"] [--game-files "ftl/data/*.dat" ...] [--instructions "Step one." ...] [--keep "ftl/prefs/*" ...]
        [--allow REL ...] [--repo OWNER/REPO]

SRC is laid out like roms/ports on the handheld ("FTL.sh", "ftl/ftl.aarch64", ...) and holds ONLY the port's program files.
Every file is scanned first; the pack stops (nothing written) on anything that looks like game data or a save:
  - the port's own --game-files patterns, disc images and ROM / archive types (port_store.GAME_DATA + SCAN_REFUSE),
  - engine data files that usually are the game itself (data.win, *.pck, *.assets, Content/, *.xnb ...) unless --allow REL,
  - saves / settings (port_store.KEEP): those are never shipped.
Writes STORE_DIR/<id>-<version>.zip and its entry in STORE_DIR/store.json (format 1, one entry per port id, replaced), then prints
the gh commands that put the zip in a release of the private repo. Never prints or reads a key.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import port_store  # noqa: E402

SCAN_REFUSE = ("*.zip", "*.7z", "*.rar", "*.nds", "*.gba", "*.gb", "*.gbc", "*.sfc", "*.smc", "*.nes", "*.n64", "*.z64",
               "*.v64", "*.pbp", "*.cso", "*.rpx", "*.dol", "*.elf.rom", "*.gcz", "*.nkit.*", "*.gci", "*.raw")
SCAN_ASK = ("*/data.win", "data.win", "*/game.droid", "*/game.unx", "*/game.ios", "*.pck", "*.assets", "*.resS", "*/Content/*",
            "*.xnb", "*.dat", "*.pak", "*.big", "*.arc", "*.obb", "*/gamedata/*", "*/assets/*")
MAX_FILE = 200 * 2**20


def _hit(rel: str, patterns) -> str | None:
    for pat in patterns:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch("/" + rel, pat):
            return pat
    return None


def scan(src: Path, port: dict, allow=()) -> tuple[list, list]:
    """(files to pack, problems). A problem stops the pack."""
    files, problems = [], []
    for f in sorted(p for p in src.rglob("*") if p.is_file()):
        rel = f.relative_to(src).as_posix()
        if not port_store._rel_ok(rel):
            problems.append(f"{rel}: name not allowed")
            continue
        why = (_hit(rel, [p for g in port["game_files"] for p in g.split("|")]) and "the port's game files"
               or _hit(rel, port_store.GAME_DATA + SCAN_REFUSE) and "game data / ROM / archive"
               or _hit(rel, port_store.keep_patterns(port)) and "a save or settings file (never shipped)"
               or (_hit(rel, SCAN_ASK) and rel not in allow and "looks like engine game data (--allow it if it is ours)")
               or (f.stat().st_size > MAX_FILE and "over 200 MB"))
        if why:
            problems.append(f"{rel}: {why}")
        else:
            files.append((rel, f))
    if not any(rel == port["sh"] for rel, _ in files):
        problems.append(f"{port['sh']}: the launcher isn't in SRC")
    return files, problems


def pack(files, out: Path) -> tuple[str, int]:
    """A zip with fixed dates (the same files give the same SHA-256)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, f in files:
            info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = ((0o755 if rel.endswith(".sh") or f.stat().st_mode & 0o111 else 0o644) | 0o100000) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, f.read_bytes())
    tmp.replace(out)
    data = out.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("--id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--sh", required=True)
    ap.add_argument("--store", type=Path, required=True, help="folder holding store.json and the zips (a checkout of the private repo)")
    ap.add_argument("--notes", default="")
    ap.add_argument("--folder", default="")
    ap.add_argument("--game-files", nargs="*", default=[])
    ap.add_argument("--what", default="", help='those files in words, for the pop-up: "My Game (USA) disc image (.iso)"')
    ap.add_argument("--instructions", nargs="*", default=[])
    ap.add_argument("--keep", nargs="*", default=[])
    ap.add_argument("--allow", nargs="*", default=[])
    ap.add_argument("--repo", default="OWNER/REPO")
    ap.add_argument("--steam-appid", type=int, default=0, help="PC Helper hint: the game's Steam app id")
    ap.add_argument("--pc-copy", nargs="*", default=[], metavar="FROM=>TO",
                    help="PC Helper hint: FROM (in the Steam install folder) => TO (under roms/ports), e.g. data/ftl.dat=>ftl/gamedata/")
    a = ap.parse_args(argv)
    tag = f"{a.id}-{a.version}"
    port = {"id": a.id, "title": a.title, "version": a.version, "sh": a.sh, "folder": a.folder, "release": tag,
            "asset": f"{tag}.zip", "notes": a.notes, "game_files": a.game_files, "what": a.what, "instructions": a.instructions,
            "keep": a.keep, "sha256": "0" * 64, "size": 0}
    if a.steam_appid or a.pc_copy:
        copy = [dict(zip(("from", "to"), (x.strip() for x in c.split("=>", 1)))) for c in a.pc_copy if "=>" in c]
        port["pc_source"] = {"steam_appid": a.steam_appid, "copy": copy}
        if port_store._pc_source(port["pc_source"]) != port["pc_source"]:
            print("FAIL: --steam-appid / --pc-copy aren't valid (app id > 0, FROM=>TO relative paths, no ..)")
            return 1
    if not port_store.check_store({"format": 1, "ports": [port]})["ports"]:
        print("FAIL: the id / sh / version aren't valid for store.json")
        return 1
    files, problems = scan(a.src, port, set(a.allow))
    if problems:
        print(f"FAIL: {len(problems)} file(s) can't go in the store (nothing written):")
        for p in problems:
            print("  " + p)
        return 1
    zip_path = a.store / "zips" / port["asset"]
    port["sha256"], port["size"] = pack(files, zip_path)
    sj = a.store / port_store.STORE_FILE
    store = json.loads(sj.read_text(encoding="utf-8")) if sj.is_file() else {"format": 1, "ports": []}
    store["ports"] = [p for p in store.get("ports", []) if p.get("id") != a.id] + [port]
    store["ports"].sort(key=lambda p: p["title"].lower())
    port_store.check_store(store)
    sj.write_text(json.dumps(store, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK {a.id} {a.version}: {len(files)} files, {port['size']:,} bytes, sha256 {port['sha256'][:16]}")
    print(f"  zip:   {zip_path}")
    print(f"  entry: {sj}")
    print("Publish (private repo only; the zip is a release asset, store.json a commit; zips/ stays out of git):")
    print(f"  gh release create {tag} \"{zip_path}\" -R {a.repo} --title \"{a.title} {a.version}\" --notes \"{a.notes or tag}\"")
    print(f"  git -C \"{a.store}\" add store.json && git -C \"{a.store}\" commit -m \"{a.title} {a.version}\" && git -C \"{a.store}\" push")
    return 0


if __name__ == "__main__":
    sys.exit(main())
