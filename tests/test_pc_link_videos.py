"""PC build: Epic / Minecraft / own-program games play the Scrape Helper's preview from <data_dir>/videos
(2026-11-22); Steam keeps its streamed trailer. No network, no ffmpeg."""
import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import pc
from cartshelf.library import LinkGame
from cartshelf.systems import PC_SYSTEMS

SYS = {s.id: s for s in PC_SYSTEMS}


def link(sid, key, title="Game"):
    return LinkGame(SYS[sid], Path("C:/Games/x"), title, None, key, "art", (), uri="x://y")


class LinkVideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for p in (mock.patch.object(pc, "_DATA", [self.data]), mock.patch.object(pc, "_CFG", [None])):   # (_CFG: an App test before this one set it)
            p.start()
            self.addCleanup(p.stop)

    def put(self, rel):
        f = self.data / "videos" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"mp4")
        return f

    def test_paths_match_the_scrape_helper(self):
        from scrapehelper import covers
        for g in (link("epic", "epic:Fortnite:Release"), link("minecraft", "minecraft:launcher"),
                  link("epic", 'epic:A<b>"c"?|*'), link("epic", "epic:..."), link("minecraft", "nokey", "Title")):
            self.assertEqual(pc.video_path(self.data, g), self.data / "videos" / covers.preview_rel(g))
        self.assertEqual(pc.video_path(self.data, link("epic", "epic:Fortnite:Release")),
                         self.data / "videos" / "epic" / "Fortnite_Release.mp4")

    def test_epic_and_minecraft_get_their_video_when_there(self):
        clip = self.put("epic/Fortnite_Release.mp4")
        games = {"epic": [link("epic", "epic:Fortnite:Release"), link("epic", "epic:Other")],
                 "minecraft": [link("minecraft", "minecraft:launcher")]}
        with mock.patch("cartshelf.pc.epic.games", return_value={"epic": games["epic"]}), \
                mock.patch("cartshelf.pc.minecraft.games", return_value={"minecraft": games["minecraft"]}), \
                mock.patch("cartshelf.pc.custom.games", return_value={}):
            found = [f() for f in pc.sources()[1:]]
        self.assertEqual(found[0]["epic"][0].video, clip)
        self.assertIsNone(found[0]["epic"][1].video)          # no video: the cover, as before
        self.assertIsNone(found[1]["minecraft"][0].video)

    def test_own_programs_too(self):
        clip = self.put("custom1/Notepad.mp4")
        own = link("epic", "custom1:Notepad")
        own.system = dataclasses.replace(SYS["epic"], id="custom1")
        with mock.patch("cartshelf.pc.custom.games", return_value={"custom1": [own]}):
            found = pc.sources()[-1]()
        self.assertEqual(found["custom1"][0].video, clip)

    def test_steam_is_left_to_its_trailers(self):
        self.put("steam/620.mp4")
        with mock.patch("cartshelf.pc.steam.games", return_value={"steam": [link("steam", "steam:620")]}):
            found = pc.sources()[0]()
        self.assertIsNone(found["steam"][0].video)

    def test_an_existing_video_is_kept(self):
        self.put("epic/A.mp4")
        g = link("epic", "epic:A")
        g.video = Path("C:/elsewhere/a.mp4")
        with mock.patch("cartshelf.pc.epic.games", return_value={"epic": [g]}):
            found = pc.sources()[1]()
        self.assertEqual(found["epic"][0].video, Path("C:/elsewhere/a.mp4"))

    def test_no_data_folder_no_lookup(self):
        with mock.patch.object(pc, "_DATA", [None]):
            self.assertEqual(len(pc.sources()), 4)               # Steam, Epic, Minecraft, Riot: no custom shelves, no videos


if __name__ == "__main__":
    unittest.main()
