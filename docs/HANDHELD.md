# CartShelf on a Knulli handheld

**This is a beta: expect bugs.** Check the zip against the release's checksum, `cartshelf.zip.sha256` ([how](CODE_SIGNING.md#check-a-download)).

Made for **Knulli** and tested on one device, the RG SP. Others are untested. Back up your card first.
No games, BIOS files or emulators are included.

## Install

1. Copy `cartshelf.zip` to `roms/ports/autoinstall/` on the games card and open PortMaster, or unzip it into `roms/ports/`.
2. Start **CartShelf** from Ports. The first time it asks you to press each button.

To update, do the same with the newer zip. Settings, favorites and art are kept in `system/cartshelf/`.

## Start at power-on (optional)

START > System > Advanced > Start-up > Start at power-on. Turn it off the same way. **Don't just delete `system/custom.sh`:** Knulli
would then start to a black screen until `system.es.atstartup=0` is removed from `system/knulli.conf`.

## If something is wrong

Run **CartShelf Diagnostics** from Ports, and look in `system/cartshelf/` for log files. Read a log before you share it.

## For testers

CartShelf can take test commands from files in `/tmp` (any program on the device could use them), so they are off. An empty file
`system/cartshelf/test-hooks` turns them on after a restart; delete it when you are done.

## Remove it

First turn Start at power-on off and restart once. Then delete `roms/ports/cartshelf/`, `CartShelf.sh` and
`CartShelf Diagnostics.sh` from `roms/ports/`, and `system/cartshelf/` (your CartShelf settings). Your games stay.

## Build the zip

`python tools/make_port.py --release` writes it to `dist/`; without `--release` it is a test build, which is offered the release of the same version. `python tools/install_to_card.py --help`: copy the app to a card in your PC.
