# Privacy

**DRAFT for the 0.9 beta, to be checked against the released version.**

CartShelf has no account of its own, no advertising, no usage statistics and no crash upload. Logs stay on your device.
Information goes to other systems only for these features:

| Feature | Sent to | What | When, and how to stop it |
|---|---|---|---|
| Epic covers (Windows) | Epic Games' servers | the game's catalog ids (namespace and item) | **off** until you turn it on: START > Games & Library > Art & trailers > Download Epic covers |
| FFmpeg (Windows) | GitHub (FFmpeg-Builds' releases) | nothing about you: a plain download | once, the first time video needs it, and only if you say yes ([FFMPEG.md](FFMPEG.md)) |
| Steam trailers (Windows) | Steam's store, then the servers it streams from | the game's Steam number (app id); no log-in, no name | when you rest on a Steam game; START > Games & Library > Art & trailers > Stream Steam trailers turns it off; nothing is saved; off if CartShelf was started on battery, and on a connection Windows calls metered |
| Download art | libretro's thumbnails and its lists on GitHub, and ScreenScraper or TheGamesDB with your own account or key; with a SteamGridDB key of yours also SteamGridDB, for games without a picture or a real scan | game name, system; for ScreenScraper also checksum, size and log-in; for SteamGridDB only the name and your key | when you start it, and once by itself for games without art |
| Pictures for a poster, or to choose from for one cart | the same sites as Download art, and SteamGridDB with your own key | the game's name, system; for ScreenScraper also checksum, size and log-in; for SteamGridDB only the name and your key | only when you pick a game for a poster, press This game > Download art > Choose a picture, or open the Cart Editor's Label page |
| RetroAchievements | retroachievements.org | your user name and web API key | only after you enter them |
| RetroAchievements badges | RetroAchievements' picture server (media.retroachievements.org) | the badge's file name; no key, no user name | after you enter your RetroAchievements log-in: when a game's achievements page opens, and for recently played games; never while a game runs; each picture once |
| Update (handheld) | GitHub (this project's releases) | nothing about you: the latest version's number, then the zip and its SHA-256 | only when you press A on the update row in System Information |
| Moonlight (handheld) | your own PC | pairing and streaming | only when you use it |
| Syncthing (handheld) | Knulli's own service | turned on or off | only when you switch it |
| Scrape Helper (Windows) | SteamGridDB, ScreenScraper, libretro / GitHub | game names, your own key or log-in | only when you run it |
| Scrape Helper: port achievements (Windows) | Steam's public web service and picture server | the game's Steam number (for the share of players per achievement) and the achievement pictures' file names; no key, no log-in | only when you import a port's achievements; your own unlocks are read from Steam's files on your PC, never sent |

Steam, Epic and Minecraft games are read from your own disk; a game is started by its own launcher, which may go online.
Those services see your IP address and have their own privacy rules. Log-ins are kept, not encrypted, in `accounts.json` on your
device: don't share that file. Questions: [GitHub Issues](https://github.com/CartShelf/CartShelf/issues).
