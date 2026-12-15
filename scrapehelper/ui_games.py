"""CartShelf Helper's "Games" tab (2026-12-02, owner's pick B: two columns, both directions).

Left: games on this PC that aren't on the SP card ("Copy to SD →"); right: games on the card that aren't on this PC
("← Copy to PC"). Console rows open like an accordion; each says how many are new and has its own copy button; a
"✓ N already on both" row opens to show those (greyed). Long names end in "…" and show whole on hover. BIOS /
firmware / keys and same-name-different-file games are listed, never copied. Each column checks free space before
anything starts; a running copy shows progress with Stop; the done line says what was copied and skipped.
The logic (and every rule: copy only, never overwrite, nothing deleted or downloaded) is in romsync.py; this draws.
Clicks: tab (1) > a column's Copy all (2); one console: tab (1) > its row's button (2); one game: tab (1) > open its
console (2) > the game's button (3).
"""
from __future__ import annotations

import logging
import threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, ttk

from romtools import importer

from . import romsync

log = logging.getLogger(__name__)

TITLE = ("Games on this PC and on the SP card", "Copy games across, either way. Nothing is ever moved, deleted or "
         "written over, and nothing is downloaded.")
RULES = ("Copy only: the games stay where they were. The same game = the same file name and size. Games go into "
         "CartShelf's folder for each console on the card (roms\\gba ...), and into your own folder for it on the PC. "
         "BIOS, firmware and key files are never copied.")
SIDES = {"pc": ("On this PC, not on the SD", "Copy all to SD  →", "Copy to SD →", "sd"),
         "sd": ("On the SD, not on this PC", "←  Copy all to PC", "← Copy to PC", "pc")}


class _Tip:
    """The whole name of a row whose name doesn't fit, shown while the pointer rests on it."""

    def __init__(self, tree, full: dict, c: dict):
        self.tree, self.full, self.c = tree, full, c
        self.win = None
        self.row = None
        tree.bind("<Motion>", self.move, add="+")
        tree.bind("<Leave>", lambda e: self.hide(), add="+")

    def move(self, event):
        row = self.tree.identify_row(event.y)
        if row == self.row:
            return
        self.hide()
        self.row = row
        text = self.full.get(row)
        if text and self.tree.item(row, "text") != text:
            self.win = tk.Toplevel(self.tree)
            self.win.wm_overrideredirect(True)
            tk.Label(self.win, text=text, bg=self.c["field"], fg=self.c["fg"], bd=1, relief="solid",
                     padx=6, pady=2).pack()
            self.win.wm_geometry(f"+{event.x_root + 14}+{event.y_root + 12}")

    def hide(self):
        if self.win is not None:
            self.win.destroy()
            self.win = None
        self.row = None


class GamesPage:
    def __init__(self, win):
        self.win = win
        c, px = win.c, win.px
        self.frame = ttk.Frame(win.root, style="Bg.TFrame", padding=(20, 10, 20, 14))
        self.cmp = None
        self.card_root = None
        self.loaded_for = None
        self.runner = None
        self.gen = 0                            # each look-around's number: an older, slower one never wins
        self.rows: dict = {}                    # tree row id -> ("console" | "game", side, payload)
        self.full: dict = {}                    # tree row id -> the whole name (for the hover)
        from .ui import FONT
        self.font = tkfont.Font(family=FONT, size=10)

        ttk.Label(self.frame, text=TITLE[0], style="Page.TLabel").pack(anchor="w")
        ttk.Label(self.frame, text=TITLE[1], style="Sub.TLabel").pack(anchor="w", pady=(0, 8))

        place = win._panel(self.frame)
        line = ttk.Frame(place, style="Card.TFrame")
        line.pack(fill="x")
        ttk.Label(line, text="SP card:", style="Dim.TLabel").pack(side="left")
        self.card_l = ttk.Label(line, text="", font=(FONT, 11, "bold"))
        self.card_l.pack(side="left", padx=(8, 12))
        win._link(line, "Change", "", command=self.change_card).pack(side="left")
        line2 = ttk.Frame(place, style="Card.TFrame")
        line2.pack(fill="x", pady=(6, 0))
        ttk.Label(line2, text="Searched on this PC:", style="Dim.TLabel").pack(side="left")
        self.roots_l = ttk.Label(line2, text="", style="TLabel")
        self.roots_l.pack(side="left", padx=(8, 10))
        win._link(line2, "Add folder", "", command=self.add_folder).pack(side="left")
        win._link(line2, "Change", "", command=self.pick_pc_dest).pack(side="right")
        self.dest_l = ttk.Label(line2, text="", style="Dim.TLabel")
        self.dest_l.pack(side="right", padx=(0, 8))

        self.status = ttk.Frame(self.frame, style="Bg.TFrame")
        self.status.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(self.status, text=RULES, style="Sub.TLabel", wraplength=px(1000), justify="left").pack(side="bottom",
                                                                                                          anchor="w")
        run = ttk.Frame(self.status, style="Bg.TFrame")
        run.pack(fill="x", pady=(0, 6))
        self.bar = ttk.Progressbar(run, mode="determinate", length=px(360))
        self.run_l = ttk.Label(run, text="", style="Sub.TLabel")
        self.stop_b = ttk.Button(run, text="Stop", command=self.stop)
        self.done_l = ttk.Label(run, text="", style="Ok.TLabel", wraplength=px(1000), justify="left")
        self.done_l.pack(side="left")

        cols = ttk.Frame(self.frame, style="Bg.TFrame")
        cols.pack(fill="both", expand=True)
        cols.columnconfigure(0, weight=1, uniform="col")
        cols.columnconfigure(1, weight=1, uniform="col")
        cols.rowconfigure(0, weight=1)
        self.side = {}
        for i, side in enumerate(("pc", "sd")):
            title, all_words, _one, _to = SIDES[side]
            box = ttk.Frame(cols, style="Bg.TFrame")
            box.grid(row=0, column=i, sticky="nsew", padx=(0, 10) if i == 0 else (10, 0))
            head = win._panel(box, fill="x")
            top = ttk.Frame(head, style="Card.TFrame")
            top.pack(fill="x")
            words = ttk.Frame(top, style="Card.TFrame")
            words.pack(side="left", fill="x", expand=True)
            ttk.Label(words, text=title, style="Big.TLabel").pack(anchor="w")
            sub = ttk.Label(words, text="", style="Dim.TLabel")
            sub.pack(anchor="w")
            go = ttk.Button(top, text=all_words, style="Go.TButton", command=lambda s=side: self.copy_all(s))
            go.pack(side="right")
            holder = ttk.Frame(box, style="Bg.TFrame")
            holder.pack(fill="both", expand=True)
            tree = ttk.Treeview(holder, columns=("size", "act"), show="tree", selectmode="browse")
            tree.column("#0", width=px(250), minwidth=px(150), stretch=True)
            tree.column("size", width=px(70), anchor="e", stretch=False)
            tree.column("act", width=px(130), anchor="e", stretch=False)
            tree.tag_configure("console", font=(FONT, 10, "bold"))
            tree.tag_configure("dim", foreground=c["dim"])
            tree.tag_configure("bios", foreground="#e06250")
            tree.tag_configure("differ", foreground=c["accent"])
            tree.tag_configure("act", foreground=c["accent"])
            scroll = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            tree.pack(side="left", fill="both", expand=True)
            tree.bind("<ButtonRelease-1>", lambda e, s=side: self.click(s, e))
            _Tip(tree, self.full, c)
            self.side[side] = {"tree": tree, "sub": sub, "go": go}

    # -- place ----------------------------------------------------------------------------------------------------
    def change_card(self):
        self.win.show_tab("art")
        self.win.show(1)

    def _extra(self) -> list:
        got = self.win.settings["rom_folders"]
        return [str(p) for p in got] if isinstance(got, list) else []

    def add_folder(self):
        folder = filedialog.askdirectory(parent=self.win.root, title="A folder with your games (or its roms folder)")
        if not folder:
            return
        extra = self._extra()
        if folder not in extra:
            extra.append(folder)
            self.win.settings["rom_folders"] = extra
            self._save()
        self.loaded_for = None
        self.show()

    def pick_pc_dest(self):
        folder = filedialog.askdirectory(parent=self.win.root, title="Where games copied to this PC go")
        if folder:
            self.win.settings["pc_copy_to"] = folder
            self._save()
            self._dest_words()

    def _save(self):
        try:
            self.win.settings.save()
        except OSError as exc:
            log.info("settings not saved: %s", exc)

    def _pc_dest(self):
        dest = self.win.settings["pc_copy_to"]
        return dest if isinstance(dest, str) and dest else None

    def _dest_words(self):
        dest = self._pc_dest()
        self.dest_l.configure(text="Copies to the PC go to: " + (dest or "your own folder for each console"))

    # -- filling ----------------------------------------------------------------------------------------------------
    def show(self):
        self._dest_words()
        place = self.win.place()
        if place is None or getattr(place, "kind", "card") != "card":
            self.card_l.configure(text="none found")
            self._message("Put the SP's SD card in this PC, or pick it with Change.")
            return
        self.card_l.configure(text=str(place.label or place.root) + self._free(place.root))
        key = (str(place.root), tuple(self._extra()))
        if self.loaded_for == key or self.busy():
            return
        self.loaded_for = key
        self.rescan()

    def _free(self, root) -> str:
        try:
            import shutil
            return f"  ·  {importer.mb(shutil.disk_usage(root).free)} free"
        except OSError:
            return ""

    def rescan(self, keep_done: bool = False):
        place = self.win.place()
        if place is None:
            return
        self.card_root = place.root
        if keep_done:                                   # after a copy: the done line stays while the lists refresh
            for s in self.side.values():
                s["sub"].configure(text="Looking again...")
        else:
            self._message("Looking at this PC's games and the card's...")
        roots = romsync.pc_roots(self._extra())
        self.roots_l.configure(text="  ·  ".join(str(r) for r in roots) or "no game folders found: Add folder")
        self.gen += 1
        threading.Thread(target=self._compare, args=(roots, place.root, keep_done, self.gen), daemon=True).start()

    def _compare(self, roots, card, keep=False, gen=None):
        try:
            got, err = romsync.compare(roots, card), ""
        except Exception as exc:             # the page says it; the log has the type only
            log.info("games compare: %s", type(exc).__name__)
            got, err = None, "Couldn't read the games: " + str(exc)
        self.win._inbox.append(lambda: self._fill(got, err, keep) if gen in (None, self.gen) else None)

    def _message(self, text):
        for s in self.side.values():
            s["tree"].delete(*s["tree"].get_children())
            s["sub"].configure(text="")
        self.done_l.configure(text=text, style="Sub.TLabel")

    def _fit(self, text: str, width: int) -> str:
        """The name cut with "…" to fit the name column (the hover shows it whole)."""
        if self.font.measure(text) <= width:
            return text
        while text and self.font.measure(text + "…") > width:
            text = text[:-1]
        return text + "…"

    def _fill(self, cmp, err, keep_done: bool = False):
        if cmp is None:
            self._message(err)
            return
        self.cmp = cmp
        self.rows.clear()
        self.full.clear()
        if not keep_done:
            self.done_l.configure(text="", style="Ok.TLabel")
        for side in ("pc", "sd"):
            tree = self.side[side]["tree"]
            tree.delete(*tree.get_children())
            room = max(120, tree.column("#0", "width") - 40)
            _t, _a, one, to = SIDES[side]
            games = cmp.all(side)
            for con in cmp.consoles:
                mine = con.only_pc if side == "pc" else con.only_sd
                skipped = [s for s in con.skipped if s[0] == side]
                if not (mine or con.both or (con.differ and side == "pc") or skipped):
                    continue
                new = ((f"{len(mine)} new" if side == "pc" else f"{len(mine)} only on the SD") if mine
                       else "nothing to copy")
                cid = tree.insert("", "end", text=f"{con.name}  ·  {new}", tags=("console",),
                                  values=(importer.mb(con.size(side)) if mine else "", ("All →" if side == "pc" else "← All") if mine else ""))
                self.rows[cid] = ("console", side, con)
                for g in mine:
                    gid = tree.insert(cid, "end", text=self._fit(g.name, room), values=(importer.mb(g.size), one), tags=("act",))
                    self.rows[gid] = ("game", side, g)
                    self.full[gid] = g.name
                if side == "pc":
                    for a, b in con.differ:
                        did = tree.insert(cid, "end", text=self._fit(a.name, room), tags=("differ",),
                                          values=("", "different on the SD"))
                        self.full[did] = f"{a.name}: a different file with this name is on the SD (not copied over)"
                for _s, name, why in skipped:
                    sid = tree.insert(cid, "end", text=self._fit(name, room), tags=("bios",), values=("", "never copied"))
                    self.full[sid] = f"{name}: {why}"
                if con.both:
                    bid = tree.insert(cid, "end", text=f"✓  {len(con.both)} already on both", tags=("dim",), values=("", ""))
                    for a, b in con.both:
                        nm = a.name if side == "pc" else b.name
                        xid = tree.insert(bid, "end", text=self._fit(nm, room - 20), tags=("dim",), values=("", ""))
                        self.full[xid] = nm
            p = romsync.plan(games, to, cmp, self._pc_dest())
            n, size = len(games), importer.mb(sum(g.size for g in games))
            where = "on the card" if to == "sd" else "on this PC"
            words = f"{n} games · {size}  ·  " + (p.blocked if p.blocked else f"fits ({where})") if n else "Nothing to copy"
            self.side[side]["sub"].configure(text=words, style="Warn.TLabel" if p.blocked else "Dim.TLabel")
            self.side[side]["go"].configure(state="disabled" if (p.blocked or not n or self.busy()) else "normal")

    # -- copying ------------------------------------------------------------------------------------------------------
    def busy(self) -> bool:
        return self.runner is not None and self.runner.is_alive()

    def click(self, side, event):
        tree = self.side[side]["tree"]
        if tree.identify_column(event.x) != "#2" or self.busy():
            return
        row = tree.identify_row(event.y)
        what = self.rows.get(row)
        if not what:
            return
        kind, _side, item = what
        games = (item.only_pc if side == "pc" else item.only_sd) if kind == "console" else [item]
        self.start(games, SIDES[side][3])

    def copy_all(self, side):
        if self.cmp is not None and not self.busy():
            self.start(self.cmp.all(side), SIDES[side][3])

    def start(self, games, to):
        if not games or self.cmp is None:
            return
        p = romsync.plan(games, to, self.cmp, self._pc_dest())
        if p.blocked:
            self.done_l.configure(text=p.blocked, style="Warn.TLabel")
            return
        self.runner = importer.Runner(p)
        self.runner.start()
        for s in self.side.values():
            s["go"].configure(state="disabled")
        self.done_l.pack_forget()
        self.bar.configure(maximum=max(1, self.runner.total), value=0)
        self.bar.pack(side="left")
        self.run_l.pack(side="left", padx=(12, 12))
        self.stop_b.pack(side="left")
        self._poll()

    def stop(self):
        if self.busy():
            self.runner.cancel()
            self.run_l.configure(text="Stopping after this file...")

    def _poll(self):
        r = self.runner
        if r is None:
            return
        self.bar.configure(value=r.done)
        if r.is_alive():
            self.run_l.configure(text=f"Copying {r.done + 1} of {r.total}" + (f":  {r.current}" if r.current else ""))
            self.win.root.after(200, self._poll)
            return
        s = romsync.summary(r)
        for w in (self.bar, self.run_l, self.stop_b):
            w.pack_forget()
        parts = [("Stopped: " if s["stopped"] else "✓ ") + f"copied {s['copied']} file{'s' if s['copied'] != 1 else ''}"]
        if s["skipped"]:
            parts.append(f"{len(s['skipped'])} skipped ({s['skipped'][0][1]}" + (", ..." if len(s["skipped"]) > 1 else "") + ")")
        if s["failed"]:
            parts.append(f"{len(s['failed'])} failed ({s['failed'][0][1]})")
        parts.append("nothing written over, nothing deleted")
        self.done_l.configure(text="  ·  ".join(parts), style="Warn.TLabel" if s["failed"] else "Ok.TLabel")
        self.done_l.pack(side="left")
        self.runner = None
        self.rescan(keep_done=True)             # both columns as they are now
