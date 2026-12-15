#!/bin/sh
# CartShelf: the power key's short press (multimedia_keys.conf KEY_POWER 1; installed into the settings folder like volume-key.sh).
# 2026-12-10, gift readiness: SP 4's resume is broken (mmc2, the Wi-Fi, "error -110" on every resume), and at a power-on at 1 %
# brightness the screen looked off, so presses put it to sleep and back (suspend 10 s / resume 12 s / suspend 16 s after boot).
#  - the first GRACE_S (60) s after boot a short press does nothing (a long hold still powers off);
#  - with the file power-key-screen-off in the settings folder, a short press turns the screen off / on instead of sleeping
#    (knulli-brightness dispoff / dispon, as Knulli's lid-control does for its dispoff mode);
#  - otherwise Knulli's own /usr/bin/power-button, unchanged.
# The long press is Knulli's logic as read from SP 2's /usr/bin/power-button (2026-12-10): a state file that
# /usr/bin/power-button-release (KEY_POWER 0, unchanged) deletes; still there after LONG_S (2) s = power off.
DATA=${CARTSHELF_DATA:-/userdata/system/cartshelf}
RUN=${CARTSHELF_RUN:-/var/run}
UPTIME=${CARTSHELF_UPTIME:-/proc/uptime}
KNULLI=${CARTSHELF_KNULLI_POWER:-/usr/bin/power-button}
GRACE_S=${CARTSHELF_POWER_GRACE_S:-60}
LONG_S=2
STATE="$RUN/power-button.held"
RESUME="$RUN/power-button.wake"

up=$(cut -d. -f1 "$UPTIME" 2>/dev/null)
screen_off=0
[ -f "$DATA/power-key-screen-off" ] && screen_off=1
if [ "${up:-999}" -ge "$GRACE_S" ] && [ "$screen_off" = 0 ]; then
	exec "$KNULLI"                              # the usual case: Knulli's own
fi

rm -f "$STATE"
if [ -e "$RESUME" ]; then                       # (the press that woke it from sleep: nothing more, as Knulli's)
	rm -f "$RESUME"
	exit 0
fi
exec 9>"$RUN/power-button-script.lock"
flock -n 9 || exit 0
: > "$STATE"
waited=0
while [ -e "$STATE" ] && [ "$waited" -lt $((LONG_S * 10)) ]; do
	sleep 0.1
	waited=$((waited + 1))
done
if [ -e "$STATE" ]; then                        # held: power off, as Knulli's
	rm -f "$STATE"
	command -v knulli-rumble >/dev/null 2>&1 && knulli-board-capability rumble >/dev/null 2>&1 && knulli-rumble 0.2 &
	exec knulli-shutdown -s
fi
[ "${up:-999}" -lt "$GRACE_S" ] && exit 0       # just after power-on: a short press does nothing
if [ -e "$RUN/knulli-brightness" ]; then        # knulli-brightness keeps the level there while the screen is off (or dimmed)
	exec knulli-brightness dispon
fi
exec knulli-brightness dispoff
