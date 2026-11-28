"""Art for every label shape (owner, 2026-11-22; on by default; plan: shape-art-2026-11-22/PLAN.md).

CartShelf crops a picture to a cart's label up to label_fit.MAX_CROP_RATIO (1.3x); beyond that it shows
the narrow picture over blurred sides. This job makes sure each game has a picture within 1.3x of every
label it can be drawn on, WITHOUT cutting the logo:

  * which labels: a console game only its own cart's; a game on a flexible shelf (Ports, Epic, ...: any
    shape in the Cart Editor) every shape CartShelf offers;
  * what it has: the picture CartShelf draws today (art.label_choice) plus the game's other pictures;
  * crop, don't download: a label within 1.3x of any of them needs nothing (CartShelf crops at draw
    time). When the main picture will be cropped noticeably (1.1x-1.3x), the logo's box is found
    (SteamGridDB's logo image matched against the picture, pygame + plain Python) and saved as logo.json
    {"src", "size", "box", "conf"}, so CartShelf's crop keeps it whole; CartShelf uses it only while
    src and size match the picture it draws (UI functionality session's rule);
  * download only for the misfits: a WIDE picture (SteamGridDB 920x430, ~2.14:1, kept 640x300) serves
    labels from ~1.65 up (GBA, SNES, C64 floppy, Master System); a TALL one (600x900, kept 427x640) serves
    labels up to ~0.87 (NES, Ports / Deck, stream). Saved as shapes/<system>/<id>/wide.jpg | tall.jpg
    (agreed with the UI session; CartShelf lists them as kind "shape"). None found = today's look.

Logo over background (owner, 2026-11-22; plan: shape-art-2026-11-22/SQUARE-PLAN.md): a label that still
has no picture within 1.1x (and no sure logo crop within 1.3x) is drawn by CartShelf PC as the game's logo
over its hero art. On the PC place only (the handheld has no such look), the helper saves SteamGridDB's
hero + logo as shapes/<system>/<id>/hero.jpg + logo.png; with no hero, square.jpg (SteamGridDB's square
grid) only when its title is found in it (find_logo, LOGO_SURE). Steam games with Steam's own
library_hero + logo in its cache need nothing.

Ports on an SD card (owner, 2026-11-23): hero.jpg (PORT_HERO_H px high) + logo.png for every port, so "Logo
on art" is there when a port is moved to another shape; a port's own Deck cart is untouched. Since 2026-11-28
(owner's steamgrid/make_labels.py as a helper option) also square.jpg (PORT_SQUARE_PX, only when its title is found
in it), the Cart Editor's "Square art": CartShelf puts it after "Logo on art" (art.without_photo), so it never
wins over it. Only missing files are written, never over one that's there; a port whose folder holds any other
picture (the user's own) is left alone.

Steam is otherwise left out: CartShelf PC reads Steam's own wide art at runtime. Label scans and photos of whole
carts are left alone (they're shown at their own shape). Needs the user's own SteamGridDB key.
"""
from __future__ import annotations


import json
import math
from pathlib import Path

from cartshelf.scraper import Progress

from . import sgdb
from .jobs import NOT_GAMES, QUERY, _Job, search_name

# label width / height per cart shape, measured from CartShelf's own cart templates (2026-11-22); the
# helper's build doesn't carry the cart pictures, so it keeps the numbers (a test checks them in the repo)
LABEL_ASPECT = {"nes": 0.63, "port": 0.68, "stream": 0.86, "n64": 0.88, "nds": 0.93, "switchcard": 0.99,
                "pico8": 1.0, "disc": 1.0, "cd": 1.0, "dvd": 1.0, "gcdisc": 1.0, "umd": 1.0, "md": 1.12,
                "gb": 1.17, "gbc": 1.17, "hucard": 1.39, "gba": 1.96, "snes": 2.29, "floppy": 2.35, "sms": 2.43}
MAX_CROP = 1.3                  # label_fit.MAX_CROP_RATIO
LOGO_FROM = 1.1                 # crops gentler than this can't lose a logo worth protecting
LOGO_SURE = 0.45                # tuned 2026-11-22 on 32 of the owner's covers: every wrong or partial box
                                # scored <= 0.40 (Dome Romantik); 14 of 21 right ones pass (the rest = no crop)
KINDS = {"wide": (920 / 430, "920x430", (640, 300)), "tall": (600 / 900, "600x900", (427, 640))}
SHAPES = "shapes"
SKIP_SYSTEMS = {"steam"}        # its own wide art, read by CartShelf PC (only the compose step runs)
COMPOSE_FILES = ("hero.jpg", "logo.png")
SQUARE_FILE = "square.jpg"
HERO_MAX, LOGO_MAX, SQUARE_PX = 1280, 800, 640
PORT_HERO_H, PORT_LOGO_MAX = 280, 400       # the handheld's sizes (UI session, 2026-11-23)
PORT_SQUARE_PX = 512                         # make_labels.py's size for a port's square art
PORT_FILES = COMPOSE_FILES + (SQUARE_FILE,)
WHOLE_KINDS = {"label", "cart"}  # shown at their own shape: no crop, nothing to add


def ratio(a: float, b: float) -> float:
    return max(a, b) / min(a, b)


def labels_for(theme, game) -> list:
    """The cart shapes this game can be drawn on."""
    from cartshelf import shapes
    base = shapes.base_of(game.system)
    if shapes.flexible(base.id):
        return [m for m, _ in shapes.choices() if m in LABEL_ASPECT]
    media = shapes.shape_for(theme, game)
    return [media] if media in LABEL_ASPECT else []


def needs(main_aspect: float, other_aspects: list, labels: list) -> set:
    """Which pictures to download ("wide" / "tall") so every label in `labels` has a picture within
    MAX_CROP; a label nothing could serve within 1.3x (e.g. HuCard from a tall cover) is left to today's
    fit. Pure: the tests drive it."""
    have = [main_aspect] + list(other_aspects)
    out = set()
    for media in labels:
        la = LABEL_ASPECT[media]
        if any(ratio(a, la) <= MAX_CROP for a in have):
            continue
        for kind, (ka, _, _) in KINDS.items():
            if ratio(ka, la) <= MAX_CROP:
                out.add(kind)
    return out


def unsure_kinds(main_aspect: float, labels: list) -> set:
    """Pictures that fit within LOGO_FROM a label the main picture would cut 1.1x-1.3x: used when no sure
    logo box is found, since CartShelf then cuts at most 1.1x (owner, 2026-11-22: "when unsure, don't crop")."""
    out = set()
    for media in labels:
        la = LABEL_ASPECT[media]
        if LOGO_FROM < ratio(main_aspect, la) <= MAX_CROP:
            out |= {k for k, (ka, _, _) in KINDS.items() if ratio(ka, la) <= LOGO_FROM}
    return out


def uncovered(aspects: list, labels: list, main_aspect=None, logo_ok: bool = False) -> list:
    """Labels no picture serves within LOGO_FROM (and, with a sure logo box, the main one within MAX_CROP):
    CartShelf composes those (logo over background)."""
    out = []
    for media in labels:
        la = LABEL_ASPECT[media]
        if any(ratio(a, la) <= LOGO_FROM for a in aspects if a):
            continue
        if logo_ok and main_aspect and ratio(main_aspect, la) <= MAX_CROP:
            continue
        out.append(media)
    return out


def on_pc(card) -> bool:
    return getattr(card, "kind", "card") == "pc"


def port_on_card(card, game) -> bool:
    return game.system.id == "ports" and not on_pc(card)


def plan_port(card, game, labels):
    """A port on an SD card: hero + logo + square, unless they're there or the folder holds another picture."""
    if NOT_GAMES.match(game.path.name):
        return None
    folder = shape_dir(card, game)
    if all((folder / n).is_file() for n in PORT_FILES):
        return None
    if folder.is_dir() and any(f.suffix.lower() in (".png", ".jpg", ".jpeg") and ".part" not in f.name
                               and f.name.lower() not in PORT_FILES for f in folder.iterdir()):
        return None
    return (None, None, labels, set(), False, True)


def steam_local(game) -> bool:
    """True when Steam's own cache has this game's hero AND logo (CartShelf PC composes from those)."""
    if game.system.id != "steam" or ":" not in game.key:
        return False
    try:
        from cartshelf.pc import steam
        root = steam.find_root()
        if root is None:
            return False
        appid = game.key.split(":", 1)[1]
        hero = steam._first(root, appid, ("library_hero",), "library_hero")
        logo = steam._first(root, appid, ("logo",), "logo")
        return bool(hero and logo)
    except Exception:          # no Steam, an odd cache: the helper may fetch them
        return False


def has_compose(card, game) -> bool:
    folder = shape_dir(card, game)
    return (all((folder / n).is_file() for n in COMPOSE_FILES) or (folder / SQUARE_FILE).is_file()
            or steam_local(game))


def crops_hard(main_aspect: float, labels: list) -> bool:
    """True if the main picture will be cropped noticeably (1.1x-1.3x) for one of its labels."""
    return any(LOGO_FROM < ratio(main_aspect, LABEL_ASPECT[m]) <= MAX_CROP for m in labels)


def shape_dir(card, game) -> Path:
    from .covers import preview_rel
    return card.data / SHAPES / preview_rel(game)[:-len(".mp4")]


def find_logo(picture, logo, work_w: int = 96):
    """(box in the picture's pixels, confidence 0..1) of SteamGridDB's logo inside `picture` (pygame surfaces; the
    built helper has no Pillow, 2026-11-25). Edge maps at ~work_w px; the logo is tried at 40-90 % of the width; a spot
    scores high when the picture has strong edges exactly where the logo has edges, and few where the logo is flat (a
    flat empty area must not look like a match). Confidence = how far the best spot stands out from a typical one.
    Plain Python on small grey maps, with running sums per row (a few hundredths of a second a picture)."""
    from . import pictures
    picture, logo = pictures.surface(picture), pictures.surface(logo)
    k = work_w / picture.get_width()
    small = pictures.edges(pictures.grey(picture, work_w, max(2, round(picture.get_height() * k))))
    alpha = pictures.alpha(logo)
    bbox = alpha.bbox(128)
    if not bbox:
        return None, 0.0
    logo = logo.subsurface(bbox)
    sums = small.row_sums()
    results = []
    for frac in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        lw = round(work_w * frac)
        lh = max(2, round(logo.get_height() * lw / logo.get_width()))
        if lh >= small.h or lh < 3:
            continue
        lg = pictures.scaled(logo, lw, lh)
        shape = pictures.alpha(lg).threshold(128)
        # where the logo has edges: its colour edges (over black), plus its outline against the picture
        solid = pictures.grey(pictures.over_black(lg), lw, lh)
        edge = pictures.lighter(pictures.edges(solid), pictures.edges(shape)).threshold(40)
        flat = pictures.subtract(shape, edge.grow())
        edge_runs, flat_runs = edge.runs(), flat.runs()
        if not edge_runs[1]:
            continue
        if not flat_runs[1]:            # thin lettering: no flat inside left, compare with the spot's average
            flat_runs = None
        for y in range(0, small.h - lh + 1, 2):
            for x in range(0, work_w - lw + 1, 2):
                base = (pictures.masked_mean(sums, flat_runs, x, y) if flat_runs is not None
                        else pictures.box_mean(sums, x, y, lw, lh))
                score = pictures.masked_mean(sums, edge_runs, x, y) - base
                results.append((score, x, y, lw, lh))
    if not results:
        return None, 0.0
    results.sort(reverse=True)
    best = results[0]
    if best[0] <= 0:
        return None, 0.0
    _, x, y, lw, lh = best

    def overlap(r):
        _, x2, y2, w2, h2 = r
        ix = max(0, min(x + lw, x2 + w2) - max(x, x2))
        iy = max(0, min(y + lh, y2 + h2) - max(y, y2))
        return ix * iy / float(min(lw * lh, w2 * h2))
    # how clearly the best spot beats the best spot somewhere ELSE (a second strong candidate = not sure)
    elsewhere = next((r[0] for r in results[1:] if overlap(r) < 0.25), 0.0)
    conf = max(0.0, min(1.0, 1.0 - max(0.0, elsewhere) / best[0]))
    return tuple(round(v / k) for v in (x, y, x + lw, y + lh)), round(conf, 3)


def main_picture(theme, game, card):
    """(path, aspect) of the picture CartShelf draws for this game today, or (None, None) when it's a
    printed label, a label scan or a whole-cart photo (nothing to fit). Epic: the SteamGridDB cover the
    helper saved (CartShelf PC lists it; the helper's own scan doesn't)."""
    from cartshelf import art
    from cartshelf.shapes import picture_size
    kind, path = art.label_choice(theme, game)
    if (kind == "text" or path is None) and getattr(game, "uri", ""):
        from .boxart import LINK_ART, link_art_rel
        path = next((card.data / LINK_ART / (link_art_rel(game) + e) for e in (".png", ".jpg")
                     if (card.data / LINK_ART / (link_art_rel(game) + e)).is_file()), None)
        kind = "art" if path else "text"
    if kind in WHOLE_KINDS or path is None:
        return None, None
    size = picture_size(path)
    return (Path(path), size[0] / size[1]) if size else (None, None)


def other_aspects(game, main) -> list:
    from cartshelf.shapes import picture_size
    out = []
    for kind, path in getattr(game, "choices", ()):
        if path and Path(path) != main and kind not in WHOLE_KINDS:
            size = picture_size(path)
            if size:
                out.append(size[0] / size[1])
    return out


def plan_game(theme, game, card):
    """(main path, main aspect, labels, {"wide","tall"} to download, whether a logo box helps, whether
    hero + logo may be needed), or None when the game needs nothing from this job."""
    labels = labels_for(theme, game)
    if not labels:
        return None
    if port_on_card(card, game):
        return plan_port(card, game, labels)
    folder = shape_dir(card, game)
    may_compose = on_pc(card)
    if game.system.id in SKIP_SYSTEMS:          # Steam: only the compose step
        have = other_aspects(game, None)
        if may_compose and uncovered(have, labels) and not has_compose(card, game):
            return (None, None, labels, set(), False, True)
        return None
    main, aspect = main_picture(theme, game, card)
    if main is None:
        from cartshelf import art
        kind, _ = art.label_choice(theme, game)
        if kind in WHOLE_KINDS or not may_compose:
            return None                         # a label scan / cart photo, or the handheld: nothing to do
        have = other_aspects(game, None)        # no picture at all (or a printed label): compose only
        if uncovered(have, labels) and not has_compose(card, game):
            return (None, None, labels, set(), False, True)
        return None
    have = other_aspects(game, main) + [KINDS[k][0] for k in KINDS if (folder / f"{k}.jpg").is_file()]
    want = needs(aspect, have, labels)
    logo = crops_hard(aspect, labels) and not (folder / "logo.json").is_file()
    compose = (may_compose and not has_compose(card, game)
               and bool(uncovered(have + [aspect] + [KINDS[k][0] for k in want], labels, aspect,
                                  (folder / "logo.json").is_file())))
    return (main, aspect, labels, want, logo, compose) if (want or logo or compose) else None


class ShapeArtJob(_Job):
    def __init__(self, card, client: sgdb.Client, games: list, theme=None, queries: dict | None = None,
                 gate=None, manifest=None):
        super().__init__()
        self.card = card
        self.client = client
        self.games = games
        self.theme = theme
        self.queries = dict(queries or {})
        self.manifest = manifest
        if gate is not None:
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]

    def run(self):
        p = self.progress = Progress(total=len(self.games))
        try:
            for game in self.games:
                if self.cancelled:
                    p.message = "Stopped"
                    break
                p.current = game.title
                try:
                    job = plan_game(self.theme, game, self.card)
                    if job is None:
                        p.skipped += 1
                    else:
                        self._one(game, *job)
                except sgdb.BadKey:
                    raise
                except (sgdb.SGDBError, OSError, ValueError) as exc:
                    p.errors += 1
                    self.say(f"{game.title}: {exc}")
                    self.failed(game.title, exc)
                p.done += 1
        except sgdb.BadKey as exc:
            p.message = str(exc)
            self.stopped(exc)
        if not p.message:
            p.message = f"Art for every label shape: {p.found} pictures, {p.missing} games have none"
        p.current = ""
        p.finished = True

    def _game_id(self, game):
        from cartshelf.library import rom_stem
        stem = rom_stem(game.path) if not getattr(game, "uri", "") else game.title
        forced = self.queries.get(stem) or QUERY.get(stem)
        query = forced or search_name(stem, game.title)
        found = self.client.search(query)
        if not found:
            return None
        best, sim = sgdb.pick(found, query)
        return best["id"] if (forced or sgdb.good_match(best, sim, query)) else None

    def _one(self, game, main, aspect, labels, want, logo, compose=False):
        from . import pictures
        p = self.progress
        gid = self._game_id(game)
        if gid is None:
            p.missing += 1
            return
        folder = shape_dir(self.card, game)
        sure = (folder / "logo.json").is_file()
        if logo:
            sure = self._logo(gid, main, folder)
            if not sure:
                want = set(want) | {k for k in unsure_kinds(aspect, labels) if not (folder / f"{k}.jpg").is_file()}
        got = 0
        if port_on_card(self.card, game):
            got, compose = self._compose(gid, folder, port=True), False
            p.missing += not got
        for kind in sorted(want):
            ka, dims, size = KINDS[kind]
            grids = [g for g in self.client.api(f"grids/game/{gid}?dimensions={dims}&types=static").get("data") or []
                     if not g.get("nsfw") and not g.get("humor") and g.get("id") not in sgdb.SKIP_GRIDS
                     and g.get("mime") in ("image/png", "image/jpeg") and g.get("url")]
            if not grids:
                continue
            img = pictures.fit(pictures.load(self.client.image(grids[0])), *size)
            folder.mkdir(parents=True, exist_ok=True)
            out = folder / f"{kind}.jpg"
            tmp = folder / f"{kind}.part.jpg"
            tmp.write_bytes(pictures.encode(img, ".jpg"))
            from cartshelf import safe_fs
            safe_fs.replace(tmp, out)   # retried: Windows may hold the file a moment
            if self.manifest is not None:
                self.manifest.add(out, "shape")
            got += 1
        if compose:
            have = other_aspects(game, main) + ([aspect] if aspect else []) + \
                [KINDS[k][0] for k in KINDS if (folder / f"{k}.jpg").is_file()]
            if uncovered(have, labels, aspect, sure) and not has_compose(self.card, game):
                got += self._compose(gid, folder)
        if got:
            p.found += got
        elif want or compose:
            p.missing += 1

    def _first(self, path: str, mimes: tuple):
        """The first usable SteamGridDB image at `path` (a list endpoint): (bytes, entry) or (None, None)."""
        for g in self.client.api(path).get("data") or []:
            if (not g.get("nsfw") and not g.get("humor") and g.get("id") not in sgdb.SKIP_GRIDS
                    and g.get("mime") in mimes and g.get("url")):
                return self.client.image(g), g
        return None, None

    def _save(self, img, out: Path, kind: str, fmt: str):
        from cartshelf import safe_fs
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.stem + ".part" + out.suffix)
        from . import pictures
        tmp.write_bytes(pictures.encode(img, ".jpg" if fmt == "JPEG" else ".png"))
        safe_fs.replace(tmp, out)
        if self.manifest is not None:
            self.manifest.add(out, kind)

    def _compose(self, gid, folder, port: bool = False) -> int:
        """hero.jpg + logo.png for CartShelf's logo-over-background label; with no hero, a square grid
        whose title find_logo can see. A port on a card: hero + logo and the titled square, each only where
        it's missing. The number of pictures saved."""
        from . import pictures
        logo_data, _ = self._first(f"logos/game/{gid}?types=static", ("image/png",))
        if logo_data is None:
            return 0                            # no logo: nothing to compose, and no way to check a square
        logo = pictures.load(logo_data)
        if port and min(pictures.alpha(logo).data) > 200:
            return 0                            # not see-through: it would cover the hero as a box
        if port:
            return self._port(gid, folder, logo)
        hero_data, _ = self._first(f"heroes/game/{gid}?types=static", ("image/png", "image/jpeg"))
        if hero_data is not None:
            hero = pictures.fit(pictures.load(hero_data), HERO_MAX, HERO_MAX)
            self._save(hero, folder / COMPOSE_FILES[0], "compose", "JPEG")
            self._save(pictures.fit(logo, LOGO_MAX, LOGO_MAX), folder / COMPOSE_FILES[1], "compose", "PNG")
            return 1
        return self._square(gid, logo, folder, SQUARE_PX)

    def _port(self, gid, folder, logo) -> int:
        from . import pictures
        got = 0
        hero_f, logo_f = (folder / n for n in COMPOSE_FILES)
        if not (hero_f.is_file() and logo_f.is_file()):
            hero_data, _ = self._first(f"heroes/game/{gid}?types=static", ("image/png", "image/jpeg"))
            if hero_data is not None:
                hero = pictures.load(hero_data)
                if hero.get_height() > PORT_HERO_H:
                    hero = pictures.scaled(hero, round(hero.get_width() * PORT_HERO_H / hero.get_height()), PORT_HERO_H)
                if not hero_f.is_file():
                    self._save(hero, hero_f, "compose", "JPEG")
                if not logo_f.is_file():
                    self._save(pictures.fit(logo, PORT_LOGO_MAX, PORT_LOGO_MAX), logo_f, "compose", "PNG")
                got += 1
        if not (folder / SQUARE_FILE).is_file():
            got += self._square(gid, logo, folder, PORT_SQUARE_PX)
        return got

    def _square(self, gid, logo, folder, px: int) -> int:
        """SteamGridDB's square grid, only when the game's title (its logo) is found in it."""
        from . import pictures
        sq_data, _ = self._first(f"grids/game/{gid}?dimensions=512x512,1024x1024&types=static",
                                 ("image/png", "image/jpeg"))
        if sq_data is None:
            return 0
        sq = pictures.load(sq_data)
        if find_logo(sq, logo)[1] < LOGO_SURE:
            return 0                            # an emblem without the title: never on a label
        self._save(pictures.fit(sq, px, px), folder / SQUARE_FILE, "shape", "JPEG")
        return 1

    def _logo(self, gid, main, folder):
        """logo.json for the main picture, if SteamGridDB has a logo and the match is sure (returns True then)."""
        from . import pictures
        logos = [g for g in self.client.api(f"logos/game/{gid}").get("data") or []
                 if not g.get("nsfw") and g.get("mime") == "image/png" and g.get("url")]
        if not logos:
            return False
        data = self.client.image({"id": f"logo-{logos[0]['id']}", "url": logos[0]["url"], "mime": "image/png"})
        picture = pictures.load(Path(main).read_bytes())
        box, conf = find_logo(picture, pictures.load(data))
        if box is None or conf < LOGO_SURE:
            return False
        folder.mkdir(parents=True, exist_ok=True)
        info = {"src": main.name, "size": list(picture.get_size()), "box": list(box), "conf": conf}
        (folder / "logo.json").write_text(json.dumps(info), encoding="utf-8")
        if self.manifest is not None:
            self.manifest.add(folder / "logo.json", "logo")
        return True
