"""Install or update CartShelf on a Knulli handheld's games card from this folder, then verify every file.
For players the zip (tools/make_port.py) is simpler; this is for trying your own changes.

    python tools/install_to_card.py D:/            install or update
    python tools/install_to_card.py D:/ --boot     ...and start CartShelf at power-on
    add --keys to make MENU + volume change brightness only (Knulli changed volume too)
    add --theme to replace the handheld's theme with the one in dev_data/theme.json

The argument is the card Knulli uses as /userdata (the games card, since the
OS card's knulli-boot.conf says sharedevice=ANYEXTERNAL). It copies:
  system/cartshelf/app/       the app and its assets (CartShelf's own drawn carts and consoles), README, CREDITS, LICENSE
  system/cartshelf/theme.json and boxart/   only if you have them in dev_data (your own look and box art;
                              the theme only the first time, or with --theme)
  roms/ports/CartShelf.sh     the launcher, shown under Ports
  roms/ports/CartShelf Diagnostics.sh    checks the device, writes system/<settings folder>/diagnostics.txt
It never copies accounts.json (credentials), config.json or state.json (PC paths).
It only adds files, and only replaces CartShelf's own files from an earlier run.
Back the card up first.
"""
import hashlib
import shutil
import sys
from pathlib import Path

project = Path(__file__).resolve().parent.parent
args = [a for a in sys.argv[1:] if not a.startswith("--")]
boot = "--boot" in sys.argv
keys = "--keys" in sys.argv
if len(args) != 1:
    sys.exit(__doc__)
card = Path(args[0])                        # the card's /userdata, e.g. D:/
if not (card / "system").is_dir() or not (card / "roms").is_dir():
    sys.exit(f"{card} doesn't look like Knulli's games card (no system/ and roms/ folders)")
# a CartShelf-named app's folder (since the rename); on a card from before it, the launcher and custom.sh copy the old
# system/retroshelf settings in once at the next start (83f185a) and keep the old folder
app = card / "system" / "cartshelf" / "app"
data = card / "system" / "cartshelf"
ports = card / "roms" / "ports"

skip_dirs = {"__pycache__", "demo_labels", "backup-own-carts-2026-11-19"}
skip_files = {"check.png"}


def wanted(rel: Path) -> bool:
    return not (set(rel.parts) & skip_dirs) and rel.name not in skip_files


plan = []  # (source, destination)
plan.append((project / "main.py", app / "main.py"))
for name in ("README.md", "CREDITS.md", "LICENSE", "NOTICE.md", "CLAUDE.md"):
    if (project / name).is_file():           # whichever this checkout has
        plan.append((project / name, app / name))
for folder in ("cartshelf", "assets", "device"):
    for src in sorted((project / folder).rglob("*")):
        rel = src.relative_to(project)
        if src.is_file() and wanted(rel) and src.suffix != ".pyc":
            plan.append((src, app / rel))
# the theme is copied the first time only: after that the handheld's own theme
# (changed in its menu) wins, unless --theme asks to replace it with the PC's
own_theme = project / "dev_data" / "theme.json"           # only if you have one
if own_theme.is_file() and (not (data / "theme.json").exists() or "--theme" in sys.argv):
    plan.append((own_theme, data / "theme.json"))
for src in sorted((project / "dev_data" / "boxart").rglob("*")):
    if src.is_file():
        plan.append((src, data / "boxart" / src.relative_to(project / "dev_data" / "boxart")))
plan.append((project / "device" / "knulli" / "CartShelf.sh", ports / "CartShelf.sh"))
plan.append((project / "device" / "knulli" / "CartShelf Diagnostics.sh", ports / "CartShelf Diagnostics.sh"))
OLD_LAUNCHERS = [ports / n for n in ("RetroShelf.sh", "RetroShelf Diagnostics.sh")]  # OLD-NAME: launchers from before the rename (2026-11-28)
custom = card / "system" / "custom.sh"
if boot:  # Knulli runs system/custom.sh at the end of every boot
    if custom.exists() and not any(w in custom.read_text(encoding="utf-8", errors="ignore") for w in ("CartShelf", "RetroShelf")):  # OLD-NAME: files from before the rename (2026-11-28) say RetroShelf
        sys.exit(f"{custom} already exists and isn't CartShelf's: not replacing it. Merge by hand.")
    plan.append((project / "device" / "knulli" / "custom.sh", custom))

keyconf = card / "system" / "configs" / "multimedia_keys.conf"
if keys:  # Knulli uses this file instead of its own key shortcuts (S50triggerhappy)
    if keyconf.exists() and not any(w in keyconf.read_text(encoding="utf-8", errors="ignore") for w in ("CartShelf", "RetroShelf")):  # OLD-NAME: files from before the rename (2026-11-28) say RetroShelf
        sys.exit(f"{keyconf} already exists and isn't CartShelf's: not replacing it. Merge by hand.")
    plan.append((project / "device" / "knulli" / "multimedia_keys.conf", keyconf))
    for script in ("volume-key.sh", "game-exit-key.sh"):   # (cartshelf/device.py KEY_SCRIPTS)
        plan.append((project / "device" / "knulli" / script, data / script))

# never overwrite something that isn't ours (CartShelf's folder and launcher are)
ours = (str(data), str(ports / "CartShelf.sh"), str(ports / "CartShelf Diagnostics.sh"), str(custom),
        str(keyconf))
existing = [d for _, d in plan if d.exists() and not str(d).startswith(ours)]
if existing:
    sys.exit("refusing to overwrite: " + ", ".join(map(str, existing)))


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


total = 0
for src, dst in plan:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    total += src.stat().st_size
bad = [str(d) for s, d in plan if sha(s) != sha(d)]
print(f"installed {len(plan)} files ({total / 2**20:.1f} MB); verification problems: {len(bad)}")
for b in bad[:10]:
    print("  BAD", b)
old = [p.name for p in OLD_LAUNCHERS if p.exists()]
if old:
    print("still on the card from before the rename (they work, left as they are; delete them if you like):", ", ".join(old))
for name in ("CartShelf.sh", "CartShelf Diagnostics.sh"):
    print(f"{name} has Windows line endings:", bytes([13]) in (ports / name).read_bytes())
by_top = {}
for _, d in plan:
    key = str(d.relative_to(card)).split("\\")[0:3]
    by_top["\\".join(key)] = by_top.get("\\".join(key), 0) + 1
for k, v in sorted(by_top.items()):
    print(f"  {v:4} files  {k}")
