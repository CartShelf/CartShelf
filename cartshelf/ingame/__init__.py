"""The SP's in-game menu (owner, 2026-12-01: "pressing the menu button on the SP opens a overlay infront of your game with options").

A tap of MENU during a game freezes it, draws CartShelf's menu over its own frozen picture straight into fb0 and takes the pad; Resume
gives everything back. It runs in the watcher (watcher.py), a plain python3 process started next to the game in both "While playing"
modes; nothing here imports pygame except the drawing of the menu itself (draw.py). Design, proof test and the reasons:
the manager's notes, sp-home-menu-design-2026-12-01.md. This package must stay light: no imports at package level.
"""
