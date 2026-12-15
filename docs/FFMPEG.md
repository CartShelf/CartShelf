# FFmpeg

CartShelf and its Scrape Helper **don't distribute FFmpeg**: no download of ours includes it, and this repository doesn't either.
The handheld version uses the FFmpeg that comes with Knulli.

Video previews, Steam trailers and the helper's clip fitting use FFmpeg (https://ffmpeg.org) as a separate program. The first time one
of them needs it, CartShelf asks: "Video previews need FFmpeg (about 83 MB, from FFmpeg-Builds on GitHub). Get it?"

- **Yes:** CartShelf downloads FFmpeg-Builds' own release, unchanged: the win64 LGPL shared build n9.1-7-gb19b76de55 (release
  `autobuild-2026-11-30-12-45` of https://github.com/FFmpeg-Builds/FFmpeg-Builds). It checks the download against the sha256
  FFmpeg-Builds publishes for it, and keeps it in CartShelf's data folder (`%APPDATA%\CartShelf\ffmpeg`), next to its
  `LICENSE.txt` and a `SOURCE.txt` that says where it came from.
- **Not now:** everything else works. Video previews are saved untrimmed, and animated covers and video fitting are skipped. The
  answer is remembered, and "Get it" stays available.

You can put any other `ffmpeg.exe` on the PATH instead; CartShelf uses that first.

## Its licence

FFmpeg is not ours. This build is under the GNU LGPL, version 3 or later. Source of exactly this version:
https://github.com/FFmpeg/FFmpeg/tree/b19b76de55. Its build scripts: https://github.com/FFmpeg-Builds/FFmpeg-Builds.
The code that fetches it: `cartshelf/ffmpeg_get.py`.
