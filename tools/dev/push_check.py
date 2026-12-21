"""Pre-push check for the CartShelf repo: one call instead of a dozen git commands.

    python tools/dev/push_check.py [RANGE] [--ahead] [--public] [--no-art] [-v]

RANGE defaults to origin/main..HEAD. Prints PASS or FAIL and a short list:
  - files changed in the range (A/M/D + size of binaries)
  - every commit's author AND committer must be the owner's GitHub noreply address (AUTHOR)
  - secrets in any ADDED line of any commit in the range: the SteamGridDB key value
    (read from ../steamgrid/.sgdb_key, compared only, never printed), private keys,
    GitHub/Google/AWS/Slack token shapes, "password=..." / "api_key=..." style values
  - forbidden files: accounts.json, screenscraper-dev.json, *_dev.py, *.sgdb_key, *.key, .env
  - media that must not be in the repo: scraped/SteamGridDB folders (labels/, cartphotos/,
    boxart/, altart/, videos/, media/, steamgrid/), *.zip/*.7z/*.mp4/..., binaries > 1 MB
  - every PNG under assets/ in the range: whether its generator redraws it: a Shell Studio spec
    (assets/shells/<media>.json for assets/carts/<media>.png, assets/console_shells/<spec>.json for
    assets/consoles_drawn/<system id>.png; win; exact or mean diff < 1/255), else a
    tools/draw_*.py pixel-for-pixel
    (imports the script and calls its draw function in memory; never writes the asset). It uses the
    WORKING copies of the script, its imports and the PNG: uncommitted edits elsewhere show as DIFFERS
--ahead first runs git fetch, then lists the range's commits (hash, author ok / BAD, subject) and
warns when the branch is behind origin: the push-approval check in one call.
--public adds the public-release checks: Windows user paths / LAN IPs / e-mail addresses (GitHub noreply
and example.com allowed) and the words in tools/dev/private_words.txt (gitignored, optional) in added
lines, and images outside assets/carts, assets/consoles_drawn, assets/demo_labels (the demo games' own labels, drawn in code), docs/screenshots, docs/tour (tour GIFs only
there, up to 2 MB); and it turns a spec-made picture that doesn't redraw exactly from its spec into a FAIL
(old wording can't slip through). --public always runs the picture checks (--no-art is ignored with it).
FAIL lines must be fixed before pushing; NOTE lines are for a human look. -v lists the files.
Exit code: 0 PASS, 1 FAIL, 2 bad usage.
"""
import argparse
import json
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KEY_FILE = REPO.parent / "steamgrid" / ".sgdb_key"
AUTHOR = "MagicHorse-ui <59569725+MagicHorse-ui@users.noreply.github.com>"
OLD_AUTHORS = ()
AUTHORS = (AUTHOR,) + OLD_AUTHORS
BIG = 1_000_000

FORBIDDEN_NAMES = re.compile(r"(^|/)(accounts\.json|screenscraper-dev\.json|[^/]*_dev\.py|[^/]*\.sgdb_key"
                             r"|[^/]*\.key|[^/]*\.pem|\.env|[^/]*credentials[^/]*)$", re.I)
MEDIA_DIRS = re.compile(r"(^|/)(labels|cartphotos|boxart|altart|videos|media|steamgrid|scraped)/", re.I)
MEDIA_EXT = re.compile(r"\.(zip|7z|rar|mp4|mkv|webm|avi|mov|gif|wav|mp3|ogg|flac|iso|chd|bin|nds|gba|gbc?|sfc|smc|nes|z64|n64)$", re.I)
SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("secret value", re.compile(r"""(?i)\b(password|passwd|api[_-]?key|secret|token|devpassword|ssid)\b\s*[:=]\s*["'][^"'\s]{8,}["']""")),
]
# a real Windows user folder (placeholders such as <user>, %USERNAME%, Public, Default, one letter are fine)
USER_PATH = re.compile(r"(?i)\b[a-z]:[/\\]+users[/\\]+(?!(public|default|all users|you|user|name|username|someone|me|"
                       r"example|[a-z])\b)[a-z0-9_.-]+")
LAN_IP = re.compile(r"\b(10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")
EMAIL = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}\b")
# not addresses: GitHub noreply, example.com / .org, and Windows DLL imports such as 'Func@user32.dll' (Inno Setup)
EMAIL_OK = re.compile(r"(?i)(@users\.noreply\.github\.com|@example\.(com|org)|\.(dll|exe|ocx))$")
# Example LAN addresses that may appear (UI hints, tests): one per line in this COMMITTED, reviewed file. Any other
# private IP fails --public. Never list your own network's addresses here.
EXAMPLE_IPS = REPO / "tools" / "dev" / "example_ips.txt"


def read_example_ips() -> set:
    try:
        return {w.strip() for w in EXAMPLE_IPS.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.lstrip().startswith("#")}
    except OSError:
        return set()


PUBLIC_EXCLUDE = REPO / "tools" / "dev" / "public_exclude.txt"


def read_public_exclude() -> list:
    """Paths that must never be in this repository (committed list): 'folder/' prefixes and exact files."""
    try:
        return [w.strip() for w in PUBLIC_EXCLUDE.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.lstrip().startswith("#")]
    except OSError:
        return []


def excluded(path: str, rules: list) -> bool:
    return any(path.startswith(r) if r.endswith("/") else path == r for r in rules)


def public_hits(line: str, examples: set) -> list:
    """The kinds of personal data in one added line (--public): user folder, LAN IP, e-mail address."""
    hits = []
    if USER_PATH.search(line):
        hits.append("Windows user path")
    if any(m.group() not in examples for m in LAN_IP.finditer(line)):
        hits.append("LAN IP")
    if any(not EMAIL_OK.search(m.group()) for m in EMAIL.finditer(line)):
        hits.append("e-mail address")
    return hits
# Your own words that must never be public (your name, e-mail name, device names): one per line in this
# gitignored file, compared case-insensitively, never printed. Missing file = a NOTE, not a FAIL.
PRIVATE_WORDS = REPO / "tools" / "dev" / "private_words.txt"
# --public: the only image folders allowed (2026-11-22: Firefly art removed; one build, "CartShelf" wording only,
# so consoles_drawn is the public set and the old consoles_drawn_public folder is retired, refused here).
# Spec-made pictures must also redraw exactly from their spec under --public (see check()).
PUBLIC_IMAGE_OK = re.compile(r"^(assets/carts|assets/consoles_drawn|assets/demo_labels|docs/screenshots|docs/tour)/|^assets/stickers/gumbo\.png$")
# README / Pages tour GIFs (CartShelf's own screen recordings) are the only GIFs allowed, and only directly in
# these folders; anywhere else a .gif is media and fails. A tour GIF may be up to DOC_GIF_BIG (a whole-screen
# scrolling clip doesn't fit 1 MB without visible loss); everything else keeps the 1 MB limit.
DOC_GIF_OK = re.compile(r"^docs/(tour|screenshots)/[^/]+\.gif$", re.I)
DOC_GIF_BIG = 2_000_000


def git(*args) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def changed_files(rng):
    out = []
    for line in git("diff", "--name-status", "--no-renames", rng).splitlines():
        status, path = line.split("\t", 1)
        out.append((status[0], path))
    return out


def blob_size(rev, path):
    try:
        return int(git("cat-file", "-s", f"{rev}:{path}").strip())
    except subprocess.CalledProcessError:
        return 0


def added_lines(rng):
    """(commit, path, line) for every '+' line of every commit in the range (history counts)."""
    commit = path = None
    for line in git("log", "-p", "--no-color", "--format=@@COMMIT %h", "--no-ext-diff", rng).splitlines():
        if line.startswith("@@COMMIT "):
            commit = line.split()[1]
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and path:
            yield commit, path, line[1:]


def read_key():
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def read_private_words():
    """The lower-cased words in PRIVATE_WORDS ('#' lines skipped), or None when there is no such file."""
    try:
        return [w.strip().lower() for w in PRIVATE_WORDS.read_text(encoding="utf-8").splitlines()
                if w.strip() and not w.lstrip().startswith("#")]
    except OSError:
        return None


# Code-drawn pictures that draw_scripts() can't find (names worked out at run time, or drawn outside tools/ and
# assets/): (path pattern, script, function); the pattern's groups are the function's arguments.
# A --public push may carry one outside the public art folders only when it is exactly what its script draws now.
DRAWN_BY = [
    (r"assets/demo_labels/([a-z0-9]+)--([a-z0-9]+)\.png", "tools/draw_demo_labels90.py", "label"),  # label(game, shape)
    (r"android/tv/res/drawable/tv_banner\.png", "android/tv/draw_banner.py", "draw"),             # Android TV banner
]


def listed_drawn(path):
    """True when DRAWN_BY names a script for this path."""
    return any(re.fullmatch(pattern, path) for pattern, _, _ in DRAWN_BY)


def draw_scripts():
    """{asset path: (script, function name, args)} parsed from each tools/draw_*.py's save() call:
    pygame.image.save(fn(), str(DIR / "name.png")), DIR from a `DIR = ROOT / "assets" / "folder"` line
    (assets/carts when the script doesn't say)."""
    found = {}
    for script in sorted((REPO / "tools").glob("draw_*.py")):
        src = script.read_text(encoding="utf-8", errors="replace")
        dirs = {var: "assets/" + folder for var, folder in
                re.findall(r'^(\w+)\s*=\s*ROOT\s*/\s*"assets"\s*/\s*"([\w.-]+)"\s*$', src, re.M)}
        for fn, var, name in re.findall(r"pygame\.image\.save\((\w+)\(\)\s*,\s*str\((\w+)\s*/\s*\"([\w.]+)\"\)", src):
            found[f"{dirs.get(var, 'assets/carts')}/{name}"] = (script, fn, ())
    return found


def drawn_by(asset, scripts):
    """(script, function name, args) that draws `asset`, or None: draw_scripts()' map, then DRAWN_BY."""
    if asset in scripts:
        return scripts[asset]
    for pattern, script, fn in DRAWN_BY:
        m = re.fullmatch(pattern, asset)
        if m and (REPO / script).is_file():
            return REPO / script, fn, m.groups()
    return None


def shell_specs():
    """{asset path: spec path} for Shell Studio specs (assets/shells/<media>.json -> assets/carts/<media>.png).
    These win over draw_*.py: since cecb998 Shell Studio exports those carts."""
    found = {}
    for spec in sorted((REPO / "assets" / "shells").glob("*.json")):
        if spec.name.endswith(".logo.json"):        # a shape's optional top-band logo (lit.py), not a spec
            continue
        try:
            media = json.loads(spec.read_text(encoding="utf-8")).get("media") or spec.stem
        except (OSError, ValueError):
            media = spec.stem
        found[f"assets/carts/{media}.png"] = spec
        if (REPO / "assets" / "carts" / f"{media}.over.png").is_file():
            found[f"assets/carts/{media}.over.png"] = spec
    return found


def _same_picture(drawn, asset):
    """True, False, or the mean RGBA difference (0-255) when the sizes match but pixels don't."""
    import pygame
    on_disk = pygame.image.load(str(REPO / asset))
    if drawn.get_size() != on_disk.get_size():
        return False
    raw = getattr(pygame.image, "tobytes", None) or pygame.image.tostring
    a, b = raw(drawn.convert_alpha(), "RGBA"), raw(on_disk.convert_alpha(), "RGBA")
    if a == b:
        return True
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def _pygame():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    import pygame
    pygame.init()
    if not pygame.display.get_surface():
        pygame.display.set_mode((1, 1))
    return pygame


def shell_matches(asset, spec):
    """Like regenerates(), for a Shell Studio spec (rendered in memory; nothing written)."""
    try:
        _pygame()
        sys.path.insert(0, str(REPO / "tools"))
        from shellstudio import render
        media = Path(asset).stem
        base = media.removesuffix(".over")
        if base in ("disc", "dvd", "gcdisc") and (REPO / "assets" / "carts" / f"{base}.over.png").is_file():
            from shellstudio import lit_disc        # the disc shapes' lit pictures (0.9.17): lit_disc, not lit.py
            pic = lit_disc.over_layer(media[:-5]) if media.endswith(".over") else lit_disc.face(media)
            return _same_picture(pic, asset)
        if media.endswith(".over"):                 # the sticker light of a lit cart (lit.py export_lit)
            from shellstudio import lit
            return _same_picture(lit.over_layer(render.load(spec)), asset)
        if (REPO / "assets" / "carts" / f"{media}.over.png").is_file():   # a lit cart (3D look, 2026-12-19)
            from shellstudio import lit
            return _same_picture(lit.Cart3D(render.load(spec), None).face(), asset)
        return _same_picture(render.render(render.load(spec)), asset)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


CONSOLE_DIR = "assets/consoles_drawn"   # one build since 2026-11-22: "CartShelf" wording only (no _public folder)


def console_spec(asset):
    """(spec path, system id) for assets/consoles_drawn/<sid>.png, else None.
    Made by `python tools/shellstudio consoles` from assets/console_shells/<spec>.json
    (consoles.CONSOLE_IDS maps the system id to the spec name, e.g. megadrive -> md)."""
    folder, _, name = asset.rpartition("/")
    if folder != CONSOLE_DIR or not name.endswith(".png"):
        return None
    try:
        sys.path.insert(0, str(REPO / "tools"))
        from shellstudio import consoles
    except Exception:
        return None
    sid = name[:-4]
    spec_name = consoles.CONSOLE_IDS.get(sid)
    spec = REPO / "assets" / "console_shells" / f"{spec_name}.json"
    return (spec, sid) if spec_name and spec.is_file() else None


def console_matches(asset, sid):
    """Like shell_matches(), for a console icon: rendered the way `shellstudio consoles` exports it (default size,
    wording on = "CartShelf"); in memory, nothing written."""
    try:
        _pygame()
        from shellstudio import consoles
        return _same_picture(consoles.render_console(sid), asset)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


def regenerates(asset, script, fn, args=()):
    """True/False: does script.fn(*args) draw exactly the committed PNG? str: why it couldn't tell."""
    try:
        _pygame()
        sys.path.insert(0, str(REPO))
        spec = importlib.util.spec_from_file_location(f"_pc_{script.stem}", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        drawn = getattr(mod, fn)(*args)
        return _same_picture(drawn, asset) is True
    except Exception as exc:  # report, don't crash the whole check
        return f"{type(exc).__name__}: {exc}"


def check(rng, public=False, art=True):
    fails, notes = [], []
    tip = rng.split("..")[-1] or "HEAD"
    files = changed_files(rng)
    commits = git("log", "--format=%h|%an <%ae>|%cn <%ce>", rng).splitlines()
    if not commits:
        return [], ["no commits in range"], files, 0

    for row in commits:
        h, author, committer = row.split("|")
        if author not in AUTHORS:
            fails.append(f"{h}: author is {author}")
        if committer not in AUTHORS:
            fails.append(f"{h}: committer is {committer}")

    for status, path in files:
        if public and status != "D" and excluded(path, read_public_exclude()):
            fails.append(f"not in this repository (tools/dev/public_exclude.txt): {path}")
        if status == "D":
            continue
        if FORBIDDEN_NAMES.search(path):
            fails.append(f"forbidden file: {path}")
        if MEDIA_DIRS.search(path):
            fails.append(f"scraped/third-party media folder: {path}")
        if MEDIA_EXT.search(path) and not DOC_GIF_OK.match(path):
            fails.append(f"media/archive/ROM file: {path}")
        size = blob_size(tip, path)
        if size > (DOC_GIF_BIG if DOC_GIF_OK.match(path) else BIG):
            fails.append(f"big file ({size / 1e6:.1f} MB): {path}")
        if public and re.search(r"\.(png|jpe?g|webp|bmp|gif)$", path, re.I) and not PUBLIC_IMAGE_OK.match(path) \
                and not listed_drawn(path):                 # those: checked against their script below
            fails.append(f"image outside the public art folders (assets/carts, assets/consoles_drawn, assets/demo_labels, "
                         f"docs/screenshots, docs/tour): {path}")

    key = read_key()
    if key is None:
        notes.append(f"SteamGridDB key file not found ({KEY_FILE.name}): key value not checked")
    words = read_private_words() if public else []
    if words is None:
        notes.append(f"{PRIVATE_WORDS.name} not found: your own private words not checked")
        words = []
    examples = read_example_ips() if public else set()
    seen = set()
    for commit, path, line in added_lines(rng):
        hits = []
        if key and key in line:
            hits.append("SteamGridDB key value")
        hits += [name for name, rx in SECRET_PATTERNS if rx.search(line)]
        if public:
            hits += public_hits(line, examples)
            if any(w in line.lower() for w in words):
                hits.append(f"private word (from {PRIVATE_WORDS.name})")
        for name in hits:
            if (commit, path, name) not in seen:   # one line per kind per file per commit
                seen.add((commit, path, name))
                fails.append(f"{commit} {path}: {name}")   # never print the line itself

    pngs = [p for s, p in files if s != "D" and p.lower().endswith(".png") and (p.startswith("assets/") or listed_drawn(p))]
    if pngs and art:
        scripts, shells = draw_scripts(), shell_specs()
        for p in pngs:
            made = None
            if p in shells:
                same, made = shell_matches(p, shells[p]), shells[p]
                fix = f"python tools/shellstudio export {shells[p].stem} --check"
            elif cs := console_spec(p):
                same, made = console_matches(p, cs[1]), cs[0]
                fix = (f"python tools/shellstudio consoles --only {cs[1]}"
                       " (non-default --max-w/--max-h exports differ by size)")
            if made is not None:
                spec = made.relative_to(REPO).as_posix()
                if same is True or (isinstance(same, float) and same < 1):
                    notes.append(f"{p}: regenerated identically: code-drawn (shellstudio spec {spec})"
                                 + ("" if same is True else f", mean diff {same:.2f}/255"))
                else:
                    why = (f"DIFFERS from shellstudio {spec}"
                           + (f" (mean diff {same:.1f}/255)" if isinstance(same, float)
                              else " (size)" if same is False else f": couldn't render it ({same})")
                           + f": re-export with {fix}")
                    # public: a picture that isn't exactly what its spec draws now may carry old wording
                    # (e.g. real console names from before the CartShelf-only rule): never let it through
                    (fails if public else notes).append(f"{p}: {why}")
                continue
            made_by = drawn_by(p, scripts)
            if made_by is None:
                notes.append(f"{p}: no draw script (scraped/AI/hand-made art: check its licence)")
                continue
            script, fn, args = made_by
            same = regenerates(p, script, fn, args)
            name = script.relative_to(REPO).as_posix()
            # public: a picture outside the art folders goes out only as exactly what its script draws now
            outside = (fails if public and not PUBLIC_IMAGE_OK.match(p) else notes)
            if same is True:
                notes.append(f"{p}: regenerated identically by {name}")
            elif same is False:
                outside.append(f"{p}: DIFFERS from {name} output (re-run it or check)")
            else:
                outside.append(f"{p}: couldn't run {name} ({same})")
    elif pngs:
        notes.append(f"{len(pngs)} code-drawn PNG(s) not compared (--no-art)")
    return fails, notes, files, len(commits)


def ahead(rng):
    """The push-approval lines: fetch, behind/ahead counts, one line per commit. Read-only apart from the fetch."""
    out = []
    try:
        git("fetch", "-q", "origin")
    except subprocess.CalledProcessError as exc:
        out.append(f"WARN git fetch failed ({(exc.stderr or '').strip()[:80]}): origin/main may be stale")
    base, _, tip = rng.partition("..")
    tip = tip or "HEAD"
    try:
        behind = int(git("rev-list", "--count", f"{tip}..{base}").strip() or 0)
        rows = git("log", "--reverse", "--format=%h|%an <%ae>|%s", rng).splitlines()
    except subprocess.CalledProcessError as exc:
        return out + [f"FAIL: git error: {exc.stderr.strip()}"]
    out.append(f"{len(rows)} commit(s) ahead of {base}" + (f", {behind} BEHIND (pull/rebase first)" if behind else ""))
    for row in rows:
        h, who, subject = row.split("|", 2)
        out.append(f"  {h} {'ok ' if who in AUTHORS else 'BAD'} {subject[:90]}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog="Exit 0 PASS, 1 FAIL. Never prints secret values.")
    ap.add_argument("range", nargs="?", default="origin/main..HEAD", help="git commit range (default origin/main..HEAD)")
    ap.add_argument("--public", action="store_true", help="also apply the public-release checks")
    ap.add_argument("--no-art", action="store_true", help="skip the draw-script PNG comparison")
    ap.add_argument("-v", "--verbose", action="store_true", help="list every file and every NOTE")
    ap.add_argument("--ahead", action="store_true",
                    help="git fetch origin first, then list each commit of the range (hash, author ok, subject)")
    a = ap.parse_args(argv)
    if a.ahead:
        for line in ahead(a.range):
            print(line)
    try:
        fails, notes, files, n = check(a.range, a.public, a.public or not a.no_art)   # public: never skip art
    except subprocess.CalledProcessError as exc:
        print(f"FAIL: git error: {exc.stderr.strip()}")
        return 2
    print(f"{'FAIL' if fails else 'PASS'}: {a.range}, {n} commit(s), {len(files)} file(s)")
    for f in fails:
        print(f"  FAIL {f}")
    same = [n for n in notes if "regenerated identically" in n]
    for f in (notes if a.verbose else [n for n in notes if n not in same]):
        print(f"  NOTE {f}")
    if same and not a.verbose:
        print(f"  NOTE {len(same)} PNG(s) regenerated identically by their draw scripts")
    if a.verbose:
        print("  files: " + ", ".join(f"{s} {p}" for s, p in files))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _usage import logged
    sys.exit(logged("push_check", main))
