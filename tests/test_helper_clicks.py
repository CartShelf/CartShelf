"""The owner's click rule in the Scrape Helper (2026-11-28: "reducing clicks where ever you can"): no window, pop-up or
message box where an inline field or a greyed button with its reason does. Fake places only; no network."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_helper_choose import HAVE_TK, NoNetwork  # noqa: E402
from scrapehelper import cards, devkeys, picks  # noqa: E402


@unittest.skipUnless(HAVE_TK, "no display")
class ClickTests(NoNetwork):
    def window(self, place=True):
        import tkinter as tk
        from scrapehelper import store, ui
        for p in (mock.patch.object(cards, "pc_place", return_value=None),
                  mock.patch.object(cards, "find_cards", return_value=[]),
                  mock.patch.object(picks, "cartshelf_running", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(lambda: (root.update(), root.destroy()))
        w = ui.Window(root, store.Settings())
        w.set_cards([self.card] if place else [], str(self.card.root) if place else None)
        w._place_changed()
        root.update()
        return root, w

    def no_popups(self):
        from tkinter import filedialog, messagebox, simpledialog
        for mod, names in ((messagebox, ("showinfo", "showwarning", "askyesno")), (simpledialog, ("askstring",)),
                           (filedialog, ("askdirectory",))):
            for n in names:
                p = mock.patch.object(mod, n, side_effect=AssertionError(f"a pop-up: {n}"))
                p.start()
                self.addCleanup(p.stop)

    def test_more_accounts_open_in_place_and_save_with_the_rest(self):
        self.no_popups()
        root, w = self.window()
        self.assertEqual(w.more_f.winfo_manager(), "")
        w.toggle_more()
        self.assertEqual(w.more_f.winfo_manager(), "pack")
        w.more_vars["tgdb_key"].set("  my-own-key  ")
        w._save_accounts()
        saved = json.loads((self.card.data / "accounts.json").read_text(encoding="utf-8"))
        self.assertIn("my-own-key", json.dumps(saved))
        w.toggle_more(False)
        w._place_changed()                                    # something saved there: shown without a click
        self.assertEqual(w.more_f.winfo_manager(), "pack")
        self.assertFalse(hasattr(__import__("scrapehelper.ui").ui, "AccountsDialog"))

    def test_a_build_with_its_own_developer_access_hides_those_two(self):
        root, w = self.window()
        with mock.patch.object(devkeys, "has_developer", return_value=True):
            w.toggle_more(True)
            self.assertEqual(w._more_keys(), ["tgdb_key"])
            self.assertEqual(w.more_rows["ss_devid"][1].winfo_manager(), "")

    def test_send_to_your_phone_greys_with_its_reason_without_a_place(self):
        self.no_popups()
        root, w = self.window(place=False)
        for b, why in w.send_buttons:
            self.assertEqual(str(b.cget("state")), "disabled")
            self.assertIn("step 2", why.cget("text"))
        w.show_send()                                         # no message box either way
        self.assertIsNone(w.extra)

    def test_with_a_place_send_to_your_phone_is_ready(self):
        root, w = self.window()
        self.assertTrue(all(str(b.cget("state")) == "normal" and not why.cget("text") for b, why in w.send_buttons))

    def test_own_clips_open_from_step_one(self):
        self.no_popups()
        (self.card.roms / "gba").mkdir(parents=True)
        root, w = self.window()
        names = list(w.own_box.cget("values"))
        self.assertTrue(names)
        w.own_shelf.set(names[1])
        with mock.patch.object(w, "_open_videos") as opened:
            w.open_own_clips()
        opened.assert_called_once_with(w.own_ids[1])

    def test_a_ports_name_is_fixed_inline_on_the_done_page(self):
        self.no_popups()
        root, w = self.window()
        w.settings["sgdb_key"] = "k"
        w.show(4)
        w.tree.insert("", "end", iid="port:Celeste Classic", values=("Celeste Classic", "", "not found"))
        w.tree.selection_set("port:Celeste Classic")
        root.update()
        self.assertEqual(str(w.port_entry.cget("state")), "normal")
        self.assertEqual(w.port_name.get(), "Celeste Classic")
        w.port_name.set("Celeste")
        with mock.patch.object(w, "_run") as ran:
            w.fix_search()
        self.assertEqual(w.settings["queries"]["Celeste Classic"], "Celeste")
        ran.assert_called_once()

    def test_choose_covers_other_name_is_inline(self):
        self.no_popups()
        self.rom("gba", "Tin Parade (USA).gba")
        root, w = self.window()
        page = w.choose_page
        from scrapehelper.choose import Row
        g = self.game("gba", "Tin Parade (USA).gba")
        page.rows = [Row(g, "No art", False)]
        page.list.insert("", "end", iid="0", values=("Tin Parade", ""))
        page.list.selection_set("0")
        with mock.patch.object(page, "_finder", return_value=mock.Mock(find=lambda *a: [])):
            page.open()
            self.assertEqual(page.other.get(), "Tin Parade")
            page.other.set("Tin Parade Deluxe")
            with mock.patch.object(page, "open") as opened:
                page.search()
        opened.assert_called_once_with("Tin Parade Deluxe")
        self.assertIn("Tin Parade Deluxe", json.dumps(w.settings["queries"]))

    def test_send_to_your_phone_remembers_its_folder(self):
        self.no_popups()
        root, w = self.window()
        page = w.send_page
        out = self.root / "phone-folder"
        out.mkdir()
        w.settings["send_dir"] = str(out)
        page._show_dir()
        self.assertIn("phone-folder", page.dir_l.cget("text"))
        with mock.patch.object(page, "_run") as ran:
            page.make()                                       # no folder dialog
        ran.assert_called_once_with(out, open_after=True)
        from tkinter import filedialog
        with mock.patch.object(filedialog, "askdirectory", return_value=str(self.root)):
            page.change_dir()
        self.assertEqual(Path(w.settings["send_dir"]), self.root)


    # -- item 1: the returning user's one-page download (owner: "Build it", the 1-5 strip kept) ---------------------------
    def returning_window(self, ran=True):
        import time
        from scrapehelper import store
        st = store.Settings()
        st["ran_once"] = ran
        st["card"] = str(self.card.root)
        st.save()
        root, w = self.window()
        for _ in range(300):
            root.update()
            w.poll()
            if not w.counting:
                break
            time.sleep(0.01)
        return root, w

    def test_a_returning_user_opens_ready_to_download(self):
        self.rom("gba", "Tin Parade.gba")
        from scrapehelper import store, ui
        st = store.Settings()
        st["ran_once"] = True
        st["card"] = str(self.card.root)
        st.save()
        import tkinter as tk
        with mock.patch.object(cards, "pc_place", return_value=None),                 mock.patch.object(cards, "find_cards", return_value=[self.card]):
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(lambda: (root.update(), root.destroy()))
            w = ui.Window(root, store.Settings())
        self.assertEqual(w.step, 2)
        self.assertEqual(w.page_title.cget("text"), "Ready to download")
        self.assertEqual(w.next.cget("text").strip()[:8], "Download"[:8])
        self.assertEqual(len(w.pills), 5)                                          # the 1-5 strip stays
        w.show(1)
        w.show(2)
        self.assertEqual(w.page_title.cget("text"), ui.Window.TITLES[2][0])       # through the steps: as before

    def test_a_first_run_still_starts_on_step_one(self):
        from scrapehelper import store, ui
        import tkinter as tk
        with mock.patch.object(cards, "pc_place", return_value=None),                 mock.patch.object(cards, "find_cards", return_value=[self.card]):
            root = tk.Tk()
            root.withdraw()
            self.addCleanup(lambda: (root.update(), root.destroy()))
            w = ui.Window(root, store.Settings())
        self.assertEqual(w.step, 0)

    def test_the_choices_strip_counts_again_and_matches_step_one(self):
        self.rom("gba", "Tin Parade.gba")
        root, w = self.window()
        w.show(2)
        with mock.patch.object(w, "_count") as counted:
            w.counting = False
            w.v["videos"].set(False)
            w._changed()
            counted.assert_called_once()
            w.counting = True                          # a count running: once more after it, with the new choices
            w._changed()
            self.assertTrue(w.again)
            w._counted([], 0, "")
            self.assertEqual(counted.call_count, 2)
        w.counting = False
        w.size_box.set("PC-quality videos")
        w.size_box.event_generate("<<ComboboxSelected>>")
        root.update()
        self.assertEqual(w.v_quality.get(), "pc")
        w.v_quality.set("small")
        self.assertEqual(w.size_box.get(), "Small videos")

    def test_change_place_or_accounts_goes_to_step_two(self):
        root, w = self.window()
        w.show(2)
        link = next(c for c in w.where.master.winfo_children()
                    if c.winfo_class() == "TLabel" and c.cget("text") == "Change place or accounts")
        link.event_generate("<Button-1>")
        root.update()
        self.assertEqual(w.step, 1)

    def test_only_the_shelf_and_note_columns_give_way(self):
        root, w = self.window()
        cols = {c: w.space.column(c) for c in w.space["columns"]}
        for k in ("note", "shelf"):
            self.assertTrue(cols[k]["stretch"])
            self.assertLess(cols[k]["minwidth"], cols[k]["width"])
        self.assertTrue(all(not v["stretch"] for k, v in cols.items() if k not in ("note", "shelf")))
        self.assertEqual(w.pages[2].winfo_children()[1].pack_info()["side"], "right")   # the right panel first
        w._fit_columns(mock.Mock(width=w.px(450)))
        self.assertEqual(int(w.space.column("shelf", "width")), w.px(110))
        self.assertEqual(int(w.space.column("size", "width")), w.px(66))             # the numbers stay whole
        w._fit_columns(mock.Mock(width=w.px(1200)))
        self.assertEqual(int(w.space.column("shelf", "width")), w.px(170))


if __name__ == "__main__":
    unittest.main()
