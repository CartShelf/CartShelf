"""Two pages that open from step 5 (owner's OK of the plan, 2026-11-25; mock-ups menu-mocks/helper-choose):

ChoosePage  "Choose covers": the games with no art (or a ROM hack's guess) on the left; the open game's covers from the
            user's sources side by side (source, size, how it sits on this cart's label, the name the source gives);
            Use this / Skip / Search with another name / Nothing for this one / Undo. Nothing is asked unless opened.
SendPage    "Send to your phone": which shelves, then a ready RetroShelf folder (opened in Explorer) or a copy to a  [RENAME-STEP2]
            removable drive, read back and compared. Steps for a cable, a card, and what the Wi-Fi page takes.
Logic lives in choose.py / candidates.py / picks.py / sendart.py; this file only shows it. Network work runs on a thread
through the run's gate (waits while RetroShelf.exe runs); UI changes go through the window's inbox.  [RENAME-STEP2]
"""
from __future__ import annotations

import base64
import io
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from cartshelf.library import rom_stem

from . import candidates, choose, match, names, picks, plan, sendart, sgdb, store, tidy

TILE_W, TILE_PIC = 170, 150
FIT_COLOUR = {"Fits": "#5aaa8c", "Trimmed a little": "#f0ba50", "Blurred sides": "#e06250"}


def photo(data: bytes, box: int):
    """A Tk picture from PNG / JPEG / WebP bytes, at most box x box (Tk reads PNG itself; pygame shrinks it: no Pillow)."""
    from . import pictures
    small = pictures.fit(pictures.load(data), box, box)
    return tk.PhotoImage(data=base64.b64encode(pictures.encode(small, ".png")))


class ChoosePage:
    TITLE = ("Choose covers", "Pick one, or skip. Only these games are listed: the others had a sure match.")

    def __init__(self, win):
        self.win = win
        px, c = win.px, win.c
        self.page = page = win._new_page()
        self.rows, self.cands, self.sel = [], [], None
        self.seq = 0                      # which open game a worker is for: older answers are dropped
        self.last = []                    # games picked this time, for Undo
        self.images = {}
        self.tile_w = {}                  # candidate number -> its tile (this open game only)
        left = ttk.Frame(page, style="Bg.TFrame", width=px(300))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        f = win._panel(left, "Need a look", fill="both", expand=True)
        self.every = tk.BooleanVar(value=False)
        self.undo_b = ttk.Button(f, text="Undo last pick", command=self.undo)
        self.undo_b.pack(side="bottom", anchor="w", pady=(6, 0))
        ttk.Checkbutton(f, text="Show all games", variable=self.every, command=self.refill).pack(side="bottom", anchor="w")
        self.list = ttk.Treeview(f, columns=("game", "status"), show="headings", selectmode="browse")
        self.list.heading("game", text="Game", anchor="w")
        self.list.heading("status", text="", anchor="w")
        self.list.column("game", width=px(170), anchor="w")
        self.list.column("status", width=px(80), anchor="w")
        self.list.tag_configure("done", foreground=c["dim"])
        self.list.pack(fill="both", expand=True)
        self.list.bind("<<TreeviewSelect>>", lambda e: self.open())

        right = ttk.Frame(page, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        f = win._panel(right, fill="both", expand=True)
        head = ttk.Frame(f, style="Card.TFrame")          # owner's click rule (2026-11-28): the other name inline,
        head.pack(fill="x")                                # on the title's line (no taller page, no pop-up)
        ttk.Button(head, text="Search", command=self.search).pack(side="right")      # packed first: a long title
        self.other = tk.StringVar()                                                  # gets what's left, never these
        self.other_e = ttk.Entry(head, textvariable=self.other, width=26)
        self.other_e.pack(side="right", padx=(8, 6))
        self.other_e.bind("<Return>", lambda e: self.search())
        ttk.Label(head, text="Search as", style="Dim.TLabel").pack(side="right")
        self.name_l = ttk.Label(head, text="", style="Big.TLabel")
        self.name_l.pack(side="left", anchor="w")
        self.file_l = ttk.Label(f, text="", style="Dim.TLabel")
        self.file_l.pack(anchor="w", pady=(0, 6))
        self.note_l = ttk.Label(f, text="", foreground=c["accent"], wraplength=px(640), justify="left")
        self.status_l = ttk.Label(f, text="", style="Dim.TLabel", wraplength=px(640), justify="left")
        self.status_l.pack(anchor="w")
        strip = ttk.Frame(f, style="Card.TFrame")
        strip.pack(fill="both", expand=True, pady=(6, 6))
        self.canvas = tk.Canvas(strip, height=px(TILE_PIC + 112), bg=c["panel"], highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(strip, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=bar.set)
        bar.pack(side="bottom", fill="x")
        self.canvas.pack(fill="both", expand=True)
        self.tiles = ttk.Frame(self.canvas, style="Card.TFrame")
        self.canvas.create_window(0, 0, window=self.tiles, anchor="nw")
        self.tiles.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x")
        self.use_b = ttk.Button(row, text="Use this", style="Go.TButton", command=self.use)
        self.use_b.pack(side="left")
        ttk.Button(row, text="Skip", command=self.skip).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="Nothing for this one", command=self.nothing).pack(side="left", padx=(8, 0))
        self.pending_b = ttk.Button(row, text="Put picks on", command=self.apply_pending)
        self.said_l = ttk.Label(f, text="", style="Dim.TLabel", wraplength=px(640), justify="left")
        self.said_l.pack(anchor="w", pady=(8, 0))

    # -- the list ------------------------------------------------------------------------------------------------------
    def show(self):
        place = self.win.place()
        if not place:
            return
        self.picks = picks.Picks(place)
        self.refill()

    def refill(self):
        place = self.win.place()
        self.list.delete(*self.list.get_children())
        self.rows = choose.rows(place, getattr(self.win, "run_sids", None), self.every.get(), self.picks) if place else []
        for i, r in enumerate(self.rows):
            self.list.insert("", "end", iid=str(i), values=(r.title, r.status),
                             tags=("done",) if r.status in ("Picked", "Nothing", "Has art") else ())
        self._pending()
        if self.rows:
            self.list.selection_set("0")
        else:
            self._clear("Nothing needs a look: every game has a cover." if not self.every.get() else "No games here.")

    def _pending(self):
        n = len(self.picks.pending()) if hasattr(self, "picks") else 0
        if n:
            self.pending_b.configure(text=f"Put {n} picks on")
            self.pending_b.pack(side="left", padx=(8, 0))
        else:
            self.pending_b.pack_forget()
        self.undo_b.configure(state="normal" if self.last else "disabled")

    def _clear(self, text=""):
        for w in self.tiles.winfo_children():
            w.destroy()
        self.tile_w, self.images = {}, {}
        self.cands, self.sel = [], None
        self.name_l.configure(text="")
        self.file_l.configure(text="")
        self.note_l.pack_forget()
        self.status_l.configure(text=text)
        self.use_b.configure(state="disabled")

    def current(self):
        s = self.list.selection()
        return self.rows[int(s[0])] if s and s[0].isdigit() and int(s[0]) < len(self.rows) else None

    # -- one game ------------------------------------------------------------------------------------------------------
    def open(self, query: str = ""):
        r = self.current()
        if r is None:
            return
        self._clear("Looking...")
        g = r.game
        self.name_l.configure(text=r.title)
        self.file_l.configure(text=f"{g.system.name}   ·   {g.path.name}")
        stem = rom_stem(g.path)
        self.other.set(query or match.own_name(self.win.settings["queries"], g.system.id, stem) or match.clean(stem))
        if match.is_hack(stem):
            self.note_l.configure(text=hack_note(stem, g.title))
            self.note_l.pack(anchor="w", after=self.file_l, pady=(0, 6))
        self.seq += 1
        seq = self.seq
        qs = ([match.Query(query, "own", True)] if query else
              match.queries(g.system.id, stem, g.title, self.win.settings["queries"], _arcade(g.system.id),
                            named=names.own(g)))
        finder = self._finder()
        aspect = candidates.label_aspect(g)

        def work():
            errors = []
            try:
                found = finder.find(g, qs, errors)
            except Exception as exc:          # one game's failure never ends the page
                found, errors = [], errors + [candidates._words(exc)]
            self.win._inbox.append(lambda: self._found(seq, found, errors, aspect))
            for i, cand in enumerate(found):
                if seq != self.seq:
                    return
                try:
                    data = cand.preview()
                except Exception:
                    data = b""
                if data and not cand.size and cand.source != "steamgriddb":
                    cand.size = candidates.picture_size(data)
                self.win._inbox.append(lambda i=i, d=data: self._tile(seq, i, d, aspect))
        threading.Thread(target=work, daemon=True).start()

    def _finder(self):
        gate = plan.Gate(cancelled=lambda: self.win.extra != "choose", on_wait=self._waiting)
        key = self.win.settings["sgdb_key"]
        client = sgdb.Client(key, store.cache_dir()) if key else None
        if client is not None:
            _get = client.get
            client.get = lambda url, headers: (gate(), _get(url, headers))[1]
        from cartshelf import scraper
        return candidates.Finder(self.win.accounts(), client, get=lambda url: (gate(), scraper.http_get(url))[1])

    def _waiting(self, busy):
        if busy:
            self.win._inbox.append(lambda: self.status_l.configure(text="Waiting while CartShelf is running..."))

    def _found(self, seq, found, errors, aspect):
        if seq != self.seq:
            return
        self.cands = found
        words = (f"{len(found)} found." if found else "Nothing found with this name.")
        if errors:
            words += "  Not reached: " + "; ".join(dict.fromkeys(errors)) + "."
        if not self.win.settings["sgdb_key"]:
            words += "  More covers with your own SteamGridDB key (step 2)."
        self.status_l.configure(text=words)
        for i in range(len(found)):
            self._tile(seq, i, None, aspect)

    def _tile(self, seq, i, data, aspect):
        if seq != self.seq or i >= len(self.cands):
            return
        c, px = self.win.c, self.win.px
        cand = self.cands[i]
        old = self.tile_w.pop(i, None)
        if old is not None and old.winfo_exists():
            old.destroy()
        t = tk.Frame(self.tiles, bg=c["panel"], highlightthickness=2, highlightbackground=c["line"], width=px(TILE_W))
        t.grid(row=0, column=i, padx=(0, px(8)), sticky="n")
        self.tile_w[i] = t
        if data:
            try:
                img = photo(data, px(TILE_PIC))
                self.images[(seq, i)] = img
                tk.Label(t, image=img, bg=c["panel"], width=px(TILE_PIC), height=px(TILE_PIC)).pack(padx=6, pady=6)
            except Exception:
                data = None
        if not data:
            tk.Label(t, text="...", bg=c["panel"], fg=c["dim"], width=18, height=8).pack(padx=6, pady=6)
        lines = [(cand.label, c["fg"]), (cand.name[:28], c["dim"]),
                 ("x".join(str(v) for v in cand.size) if cand.size else "", c["dim"])]
        if cand.author:
            lines.append(("by " + cand.author[:24], c["dim"]))
        if cand.note:
            lines.append((cand.note, c["accent"]))
        word = candidates.fit(cand.size, aspect)
        if word:
            lines.append((word, FIT_COLOUR[word]))
        for text, colour in lines:
            if text:
                tk.Label(t, text=text, bg=c["panel"], fg=colour, anchor="w", justify="left",
                         wraplength=px(TILE_W - 12)).pack(fill="x", padx=6)
        for w in (t, *t.winfo_children()):
            w.bind("<Button-1>", lambda e, i=i: self.select(i))
        if self.sel == i or (self.sel is None and i == 0):
            self.select(i)

    def select(self, i):
        c = self.win.c
        self.sel = i
        for k, t in self.tile_w.items():
            if t.winfo_exists():
                t.configure(highlightbackground=c["accent"] if k == i else c["line"])
        self.use_b.configure(state="normal")

    # -- the buttons ---------------------------------------------------------------------------------------------------
    def use(self):
        r = self.current()
        if r is None or self.sel is None or self.sel >= len(self.cands):
            return
        cand, seq = self.cands[self.sel], self.seq
        self.use_b.configure(state="disabled")
        self.said_l.configure(text="Saving...")

        def work():
            try:
                said = self.picks.pick(r.game, cand, r.has_art)
                ok = True
            except Exception as exc:
                said, ok = "Not saved: " + candidates._words(exc), False
            self.win._inbox.append(lambda: self._used(r, said, ok, seq))
        threading.Thread(target=work, daemon=True).start()

    def _used(self, r, said, ok, seq):
        self.said_l.configure(text=f"{r.title}: {said}")
        if ok:
            self.last.append(r.game)
            r.status = "Picked"
            self._mark(r)
            self.next()
        elif seq == self.seq:
            self.use_b.configure(state="normal")
        self._pending()

    def _mark(self, r):
        i = self.rows.index(r)
        self.list.item(str(i), values=(r.title, r.status), tags=("done",))

    def next(self):
        s = self.list.selection()
        i = int(s[0]) + 1 if s else 0
        if i < len(self.rows):
            self.list.selection_set(str(i))
            self.list.see(str(i))
        else:
            self._clear("That was the last one. Close, or choose Show all games.")

    def skip(self):
        self.next()

    def nothing(self):
        r = self.current()
        if r is None:
            return
        self.picks.nothing(r.game)
        r.status = "Nothing"
        self._mark(r)
        self.said_l.configure(text=f"{r.title}: not listed again.")
        self.next()

    def search(self):
        r = self.current()
        if r is None:
            return
        stem = rom_stem(r.game.path)
        name = self.other.get()
        if not name or not name.strip():
            return
        self.win.settings["queries"][match.own_key(r.game.system.id, stem)] = name.strip()
        self.win.settings.save()
        sent = ", ".join(n for n, on in (("SteamGridDB", bool(self.win.settings["sgdb_key"])),
                                         ("TheGamesDB", self.win.accounts().tgdb_ready)) if on) or "no site (no key)"
        self.open(name.strip())
        self.said_l.configure(text=f"\"{name.strip()}\" was sent as typed to {sent}, and is remembered for the next run.")

    def undo(self):
        if not self.last:
            return
        g = self.last.pop()
        said = self.picks.undo(g) or "Nothing to undo."
        for r in self.rows:
            if r.game.key == g.key:
                r.status = "No art" if not r.has_art else "Has art"
                i = self.rows.index(r)
                self.list.item(str(i), values=(r.title, r.status), tags=())
        self.said_l.configure(text=f"{g.title}: {said}")
        self._pending()

    def apply_pending(self):
        n = self.picks.apply_pending()
        self.said_l.configure(text=f"{n} picks put on." if n else "CartShelf is still open: close it first.")
        self._pending()


def hack_note(stem: str, title: str = "") -> str:
    """What the page says over a ROM hack's covers: whose covers they are, by name."""
    original = match.original_of(stem) or match.clean(title if title and title != stem else stem)
    return (f"Looks like a ROM hack: its own cover is rare. The covers below are of the original game, {original}; "
            "none is put on by itself.")


def _arcade(system_id):
    """code -> title for the arcade shelves (cartshelf.arcade_names: no download), else None."""
    from cartshelf import arcade_names
    if system_id not in arcade_names.SYSTEMS:
        return None

    def title(stem):
        t = arcade_names.title(stem)
        return "" if t == stem.upper() else t
    return title


class SendPage:
    TITLE = ("Send to your phone", "For CartShelf on Android. Nothing is sent by itself: you copy it, by cable or card.")

    def __init__(self, win):
        self.win = win
        px, c = win.px, win.c
        self.page = page = win._new_page()
        self.busy = False
        from .ui import _Scroll
        self.col = _Scroll(page, px(400), c["bg"])       # scrolls when the shelves don't fit (150 % scaling, many systems)
        left = self.col.inner
        f = win._panel(left, "What to copy", fill="x")
        self.shelves = ttk.Frame(f, style="Card.TFrame")
        self.shelves.pack(fill="x")
        self.v_sys = {}
        self.clips = tk.BooleanVar(value=False)
        self.replace = tk.BooleanVar(value=False)
        win._check(f, "Clips too", self.clips, "the phone shows four still pictures of a clip", command=lambda: None)
        win._check(f, "Replace art already on the drive", self.replace, command=lambda: None)
        ttk.Label(f, text="Never copied: games, log-ins, keys, settings.", style="Dim.TLabel").pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.make_b = ttk.Button(row, text="Make it and open it", style="Go.TButton", command=self.make)
        self.make_b.pack(side="left")
        self.dir_l = ttk.Label(row, text="", style="Dim.TLabel")             # owner's click rule: no folder dialog
        self.dir_l.pack(side="left", padx=(8, 0))                           # each time, a remembered one
        lk = ttk.Label(row, text="Change", style="Link.TLabel", cursor="hand2")
        lk.pack(side="left", padx=(6, 0))
        lk.bind("<Button-1>", lambda e: self.change_dir())
        self._show_dir()
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Or a card / stick:").pack(side="left")
        self.drive = tk.StringVar(value="")
        self.drive_box = ttk.Combobox(row, textvariable=self.drive, state="readonly", width=5)
        self.drive_box.pack(side="left", padx=(8, 0))
        self.drive_b = ttk.Button(row, text="Copy and check", command=self.to_drive)
        self.drive_b.pack(side="left", padx=(6, 0))
        self.bar = ttk.Progressbar(f, mode="determinate")
        self.bar.pack(fill="x", pady=(10, 0))
        self.said_l = ttk.Label(f, text="", wraplength=px(360), justify="left")
        self.said_l.pack(anchor="w", pady=(6, 0))

        right = ttk.Frame(page, style="Bg.TFrame")
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        for head, steps in (
                ("USB cable", ("Make the folder (left), connect the phone and choose File transfer on it.",
                               "Open the phone in Windows, then its main storage.",
                               "Drag the RetroShelf folder there and choose to merge.",  # RENAME-STEP2
                               "Windows can't let the helper check a phone: compare the number of files it shows.")),
                ("SD card or USB stick", ("Copy to a drive (left): it is read back and compared.",
                                         "Put the card in the phone. In its Files app, move CartShelf to the main "
                                         "storage: CartShelf reads art from there only.")),
                *wifi_steps()):
            p = win._panel(right, head, fill="x")
            for i, s in enumerate(steps):
                _wrapping(ttk.Label(p, text=(f"{i + 1}.  {s}" if len(steps) > 1 else s), justify="left"), p)
        ttk.Label(f, text="Then on the phone: START › Rescan games.", style="Head.TLabel").pack(anchor="w", pady=(10, 0))
        _wrapping(ttk.Label(f, text="The games there need the same file names as here; art for games the phone doesn't "
                                    "have is ignored.", style="Dim.TLabel", justify="left"), f)

    def show(self):
        for w in self.shelves.winfo_children():
            w.destroy()
        place = self.win.place()
        self.v_sys = {}
        if place is not None:
            from .cards import systems_for
            phone = {s.id for s in sendart.phone_systems()}
            left_out = set(self.win.settings["send_left_out"] or ())   # the shelves left out last time stay out; a new one is in
            for s in systems_for(place):
                if s.id in phone and _has_games(place, s):
                    self.v_sys[s.id] = tk.BooleanVar(value=s.id not in left_out)
                    self.win._check(self.shelves, s.name, self.v_sys[s.id], command=lambda: None)
        if not self.v_sys:
            ttk.Label(self.shelves, text="No shelves with games here.", style="Dim.TLabel").pack(anchor="w")
        drives = sendart.removable_drives()
        self.drive_box.configure(values=drives)
        self.drive.set(drives[0] if drives else "")
        self.drive_b.configure(state="normal" if drives else "disabled")
        self.said_l.configure(text="" if drives else "No removable drive found: put a card or stick in, then open "
                                                     "this page again.")
        self.bar.configure(value=0)
        self.col.watch()
        self.col.fit()

    def _sids(self):
        return [sid for sid, v in self.v_sys.items() if v.get()]

    def send_dir(self) -> Path:
        """Where the RetroShelf folder for the phone is made: the last folder chosen, else Documents."""  # RENAME-STEP2
        saved = self.win.settings["send_dir"]
        if saved and Path(saved).is_dir():
            return Path(saved)
        docs = Path(os.path.expanduser("~")) / "Documents"
        return docs if docs.is_dir() else Path.home()

    def _show_dir(self):
        d = self.send_dir()
        self.dir_l.configure(text=f"in {d.name or d}")

    def change_dir(self):
        where = filedialog.askdirectory(parent=self.win.root, title="Where should the RetroShelf folder go?",  # RENAME-STEP2
                                        initialdir=str(self.send_dir()))
        if where:
            self.win.settings["send_dir"] = where
            self.win.settings.save()
            self._show_dir()

    def make(self):
        self._run(self.send_dir(), open_after=True)

    def to_drive(self):
        if self.drive.get():
            self._run(Path(self.drive.get()), open_after=False)

    def _run(self, where: Path, open_after: bool):
        place, sids = self.win.place(), self._sids()
        if self.busy or place is None or not sids:
            if not sids:
                self.said_l.configure(text="Choose at least one shelf.")
            return
        self.win.settings["send_left_out"] = sorted(set(self.v_sys) - set(sids))   # as left next time (a phone without an
        self.win.settings.save()                                                    # emulator for a shelf: once, not each time)
        if os.path.normcase(os.path.abspath(where)).startswith(os.path.normcase(os.path.abspath(place.data))):
            self.said_l.configure(text="Pick a place outside CartShelf's own folder.")
            return
        self.busy = True
        self.make_b.configure(state="disabled")
        self.drive_b.configure(state="disabled")
        self.said_l.configure(text="Looking at the art...")
        clips, replace = self.clips.get(), self.replace.get()

        def progress(done, n):
            self.win._inbox.append(lambda: self.bar.configure(maximum=max(1, n), value=done))

        def work():
            try:
                p = sendart.plan(place, sids, clips)
                self.win._inbox.append(lambda: self.said_l.configure(
                    text=f"Copying {len(p.items)} files ({p.bytes / 1e6:.0f} MB) for {p.games} games..."))
                r = sendart.copy(p, where, replace, cancelled=lambda: self.win.extra != "send", progress=progress)
                text = r.message
                if r.kept:
                    text += f"  {len(r.kept)} different files already there were kept (choose Replace art already on the drive to change them)."
                if p.left_out:
                    text += "  Left out: " + ", ".join(f"{n} {why}" for why, n in p.left_out.items()) + "."
                ok = r.ok
            except Exception as exc:
                text, ok = "Stopped: " + candidates._words(exc), False
            self.win._inbox.append(lambda: self._done(text, ok, where if open_after else None))
        threading.Thread(target=work, daemon=True).start()

    def _done(self, text, ok, open_at):
        self.busy = False
        self.make_b.configure(state="normal")
        self.drive_b.configure(state="normal" if self.drive.get() else "disabled")
        self.said_l.configure(text=("✓ " if ok else "") + text, foreground=self.win.c["fg"] if ok else self.win.c["accent"])
        if ok and open_at is not None:
            try:
                os.startfile(str(open_at / sendart.OUT))  # noqa: S606 - the user's own folder in Explorer
            except (OSError, AttributeError):
                pass


def wifi_steps() -> list:
    """The Wi-Fi panel: CartShelf's own words (android/art_help.py) once the devices' page takes art, else what it takes now."""
    if sendart.WIFI_ART:
        return [("Over Wi-Fi (a phone or a Google TV)",
                 ("Over Wi-Fi: on the phone or TV, open ROM folder > Add games and art over Wi-Fi. Open the address it shows in this "
                  "PC's browser, type its PIN, and drop the RetroShelf folder this made.",))]  # RENAME-STEP2
    return [("Add games and art over Wi-Fi, a Google TV", ("The phone's page takes games and clips (.mp4) named like a game, "
                                                   "not pictures yet. A Google TV: clips only, that way.",))]


def _wrapping(label, panel):
    """A label that wraps to its panel's width, whatever the window's size."""
    label.pack(anchor="w", fill="x", pady=(0, 4))
    panel.bind("<Configure>", lambda e: [w.configure(wraplength=max(100, e.width - 36))
                                         for w in panel.winfo_children() if isinstance(w, ttk.Label)], add="+")


def _has_games(place, system) -> bool:
    from cartshelf.library import scan_system
    try:
        return bool(scan_system(system, place.roms, place.data / "labels"))
    except OSError:
        return False


class TidyPage:
    """"Delete art not in use" as a list (owner, 2026-11-28: "Clips too"; plan: delete-art-not-in-use-plan-2026-11-28.md).
    Every row ticked; untick to keep one. Only what tidy.unused_items offers can be chosen."""
    TITLE = ("Delete art not in use", "Only what this helper made and nothing uses now. Everything is chosen: click a ✓ to keep that one.")
    NEVER = ("Never your own pictures or clips, Skraper's or ES-DE's: only files this helper listed when it made them. "
             "Each game keeps the picture its cart uses now, its Cart Editor choice and your picks. Clips: only the "
             "helper's own, of games that are no longer on their shelf. If you change a cart's shape later, the helper "
             "can download its picture again.")

    def __init__(self, win):
        self.win = win
        px, c = win.px, win.c
        self.page = page = win._new_page()
        self.place, self.items, self.on, self.names = None, [], set(), {}
        self.image = None
        left = ttk.Frame(page, style="Bg.TFrame")
        left.pack(side="left", fill="both", expand=True)
        f = win._panel(left, "Not in use", fill="both", expand=True)
        row = ttk.Frame(f, style="Card.TFrame")
        row.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Button(row, text="Choose all", command=lambda: self._all(True)).pack(side="left")
        ttk.Button(row, text="Keep all", command=lambda: self._all(False)).pack(side="left", padx=(8, 0))
        self.list = ttk.Treeview(f, columns=("on", "name", "what", "size"), show="headings", selectmode="browse")
        for col, text, w, anchor in (("on", "", 30, "center"), ("name", "Game", 300, "w"), ("what", "What", 120, "w"),
                                     ("size", "Size", 70, "e")):
            self.list.heading(col, text=text, anchor=anchor)
            self.list.column(col, width=px(w), anchor=anchor, stretch=col == "name")
        from .ui import FONT
        self.list.tag_configure("shelf", font=(FONT, 10, "bold"))
        self.list.tag_configure("off", foreground=c["dim"])
        bar = ttk.Scrollbar(f, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True)
        self.list.bind("<Button-1>", self._click)
        self.list.bind("<space>", lambda e: self._toggle(self.list.focus()))
        self.list.bind("<<TreeviewSelect>>", lambda e: self._preview())

        right = ttk.Frame(page, style="Bg.TFrame", width=px(330))
        right.pack(side="left", fill="y", padx=(14, 0))
        right.pack_propagate(False)
        f = win._panel(right, "Preview")
        self.pic_l = tk.Label(f, bg=c["panel"], width=px(280), height=px(170))
        self.pic_l.pack(anchor="w")
        self.what_l = ttk.Label(f, text="", style="Dim.TLabel", wraplength=px(290), justify="left")
        self.what_l.pack(anchor="w", pady=(6, 0))
        f = win._panel(right, "Where they go", fill="both", expand=True)
        self.where_l = ttk.Label(f, text="", justify="left", wraplength=px(290))
        self.where_l.pack(anchor="w", fill="x")
        self.never_l = ttk.Label(f, text=self.NEVER, style="Dim.TLabel", justify="left", wraplength=px(290))
        self.never_l.pack(anchor="w", fill="x", pady=(8, 0))
        self.total_l = ttk.Label(f, text="", style="Head.TLabel")
        self.total_l.pack(anchor="w", pady=(12, 6))
        self.go_b = ttk.Button(f, text="", style="Go.TButton", command=self.go)
        self.go_b.pack(anchor="w")
        self.said_l = ttk.Label(f, text="", wraplength=px(290), justify="left")
        self.said_l.pack(anchor="w", pady=(8, 0))
        self.bin_b = ttk.Button(f, text="Open the Recycle Bin", command=self.open_bin)

    # -- filling --------------------------------------------------------------------------------------------------------
    def looking(self):
        self.items, self.on = [], set()
        self.list.delete(*self.list.get_children())
        self.list.insert("", "end", values=("", "Looking for what's not in use...", "", ""))
        self.said_l.configure(text="")
        self.bin_b.pack_forget()
        self._totals()

    def fill(self, place, items: list, names: dict, err: str = ""):
        """items: tidy.Item list; names: system id -> shelf name."""
        self.place, self.items, self.names = place, list(items), dict(names)
        self.on = set(range(len(self.items)))
        self.bin_b.pack_forget()
        self.said_l.configure(text=f"Couldn't check: {err}" if err else "")
        self._draw()

    def _draw(self):
        t = self.list
        t.delete(*t.get_children())
        if not self.items:
            t.insert("", "end", values=("", "Nothing to delete: everything this helper made is in use.", "", ""))
        for shelf in sorted({i.shelf for i in self.items}, key=lambda s: self.names.get(s, s).casefold()):
            mine = [n for n, i in enumerate(self.items) if i.shelf == shelf]
            on = sum(1 for n in mine if n in self.on)
            mark = "✓" if on == len(mine) else ("–" if on else "")
            mb = sum(self.items[n].bytes for n in mine) / 1e6
            t.insert("", "end", iid=f"s:{shelf}", tags=("shelf",),
                     values=(mark, f"{self.names.get(shelf, shelf or 'Other')}  ({len(mine)})", "", _mb(mb)))
            for n in mine:
                i = self.items[n]
                t.insert("", "end", iid=f"i:{n}", tags=() if n in self.on else ("off",),
                         values=("✓" if n in self.on else "", "    " + i.name, i.what, _mb(i.bytes / 1e6)))
        self._totals()

    def _totals(self):
        chosen = [self.items[n] for n in sorted(self.on)]
        mb = sum(i.bytes for i in chosen) / 1e6
        pics = sum(1 for i in chosen if not i.clip)
        clips = len(chosen) - pics
        parts = [f"{pics} picture{'s' if pics != 1 else ''}"] + ([f"{clips} clip{'s' if clips != 1 else ''}"] if clips else [])
        self.total_l.configure(text=f"{' and '.join(parts)}, {_mb(mb)}" if chosen else "Nothing chosen")
        bin_here = self.place is not None and self.items and tidy.recycle_bin_here(self.items[0].path)
        if self.items and not bin_here:
            self.where_l.configure(text="This is an SD card or a USB stick: Windows has no Recycle Bin there, so what "
                                        "you delete here can't be put back.")
            self.go_b.configure(text=f"Delete {len(chosen)} for good...")
        else:
            self.where_l.configure(text="They go to the Recycle Bin: you can put them back from there.")
            self.go_b.configure(text=f"Move {len(chosen)} to the Recycle Bin")
        self.go_b.configure(state="normal" if chosen else "disabled")

    # -- ticks ----------------------------------------------------------------------------------------------------------
    def _click(self, event):
        if self.list.identify_column(event.x) == "#1":
            self._toggle(self.list.identify_row(event.y))

    def _toggle(self, iid: str):
        if iid.startswith("i:"):
            n = int(iid[2:])
            self.on ^= {n}
        elif iid.startswith("s:"):
            mine = {n for n, i in enumerate(self.items) if i.shelf == iid[2:]}
            self.on = (self.on - mine) if mine <= self.on else (self.on | mine)
        else:
            return
        self._draw()
        if self.list.exists(iid):
            self.list.focus(iid)

    def _all(self, on: bool):
        self.on = set(range(len(self.items))) if on else set()
        self._draw()

    def _preview(self):
        sel = self.list.selection()
        if not sel or not sel[0].startswith("i:"):
            return
        i = self.items[int(sel[0][2:])]
        self.image = None
        if not i.clip:
            try:
                self.image = photo(i.path.read_bytes(), self.win.px(170))      # whole, inside the box
            except Exception:                  # an unreadable picture: its name is enough
                self.image = None
        self.pic_l.configure(image=self.image or "", text="" if self.image else ("A clip" if i.clip else ""))
        self.what_l.configure(text=f"{i.name}\n{i.what}, {_mb(i.bytes / 1e6)}\n{self._rel(i.path)}")

    def _rel(self, path) -> str:
        try:
            return Path(os.path.relpath(path, self.place.data)).as_posix()
        except (ValueError, AttributeError):
            return str(path)

    # -- delete ---------------------------------------------------------------------------------------------------------
    def go(self):
        chosen = [self.items[n] for n in sorted(self.on)]
        if not chosen or self.place is None:
            return
        for_good = not tidy.recycle_bin_here(chosen[0].path)
        if for_good and not messagebox.askyesno(
                f"Delete {len(chosen)} for good?",
                f"{len(chosen)} files, {_mb(sum(i.bytes for i in chosen) / 1e6)}.\n\nThis can't be undone: Windows has no "
                "Recycle Bin on an SD card or a USB stick.", icon="warning", default="no", parent=self.win.root):
            return
        n, b, where = tidy.delete(self.place, chosen, for_good=for_good)
        if where == "failed":
            self.said_l.configure(text="Windows' Recycle Bin didn't take them, so nothing was deleted.")
            return
        gone = {os.path.normcase(str(i.path)) for i in chosen if not i.path.exists()}
        self.items = [i for i in self.items if os.path.normcase(str(i.path)) not in gone]
        self.on = set()                                     # what's left was kept on purpose: it stays unticked
        self._draw()
        if where == "recycle bin":
            self.said_l.configure(text=f"Moved {n} ({_mb(b / 1e6)}) to the Recycle Bin.")
            self.bin_b.pack(anchor="w", pady=(6, 0))
        else:
            self.said_l.configure(text=f"Deleted {n} ({_mb(b / 1e6)}).")

    def open_bin(self):
        try:
            os.startfile("shell:RecycleBinFolder")       # Windows' own Recycle Bin window: put things back from there
        except (AttributeError, OSError):
            pass


def _mb(mb: float) -> str:
    return f"{mb * 1000:.0f} KB" if mb < 1 else plan.nice_mb(mb) if mb >= 10 else f"{mb:.1f} MB"
