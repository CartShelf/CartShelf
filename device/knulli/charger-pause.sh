#!/bin/sh
# CartShelf: "Sleep after ..., not charging" (owner's pick A, 2026-12-01: "while the sp is plugged in? ... I am sick of waking up the sp
# every time"). Knulli's sleep hook (/etc/idlewatcher/extended.d) does nothing while any /var/run/battery-saver/*.pause exists, and
# knulli-suspend has no charger check of its own (SP operator, read-only). So this keeps CartShelf's own pause file in step with the charger:
#   charger-pause.sh check DATA   the pause file now: there when DATA/awake-on-charger exists and the SP is on the charger, else gone
#   charger-pause.sh watch DATA   check, then once more at every power_supply event (`udevadm monitor`: blocked on the kernel's events,
#                                 no polling: no CPU while nothing is plugged or unplugged; also while a game runs). It runs ONLY while a
#                                 ", not charging" choice is set (manager, the no-overhead rule): CartShelf starts it detached when that
#                                 choice is made or found at a start, and stops it (TERM) when a plain time is chosen; it also ends by
#                                 itself at the next event once DATA/awake-on-charger is gone. One at a time: its pid is in PIDFILE.
# CartShelf also checks at start and when the row changes (cartshelf/knulli_saver.py, the same rule). The pause file is in memory
# (/var/run): gone at a reboot, never stuck on.
# "On the charger": a USB or mains supply online (the SP: axp2202-usb/online = 1), else a battery saying Charging or Full.

MODE=${1:-check}
DATA=${2:-$(cd "$(dirname "$0")" && pwd)}
POWER=${CARTSHELF_POWER:-/sys/class/power_supply}
PAUSE=${CARTSHELF_CHARGE_PAUSE:-/var/run/battery-saver/cartshelf-charging.pause}
UDEVADM=${CARTSHELF_UDEVADM:-udevadm}
PIDFILE=${CARTSHELF_CHARGER_PID:-/var/run/cartshelf-charger.pid}

on_charger() {
	for d in "$POWER"/*; do
		[ -d "$d" ] || continue
		t=""; o=""
		[ -r "$d/type" ] && read -r t < "$d/type"
		[ -r "$d/online" ] && read -r o < "$d/online"
		case "$t" in USB|Mains) [ "$o" = 1 ] && return 0 ;; esac
	done
	for d in "$POWER"/*; do
		[ -f "$d/capacity" ] && [ -r "$d/status" ] || continue
		read -r s < "$d/status"
		case "$s" in Charging|Full) return 0 ;; esac
	done
	return 1
}

check() {
	if [ -f "$DATA/awake-on-charger" ] && on_charger; then
		mkdir -p "$(dirname "$PAUSE")" && : > "$PAUSE"
	else
		rm -f "$PAUSE"
	fi
}

case "$MODE" in
	check)
		check
		;;
	watch)
		check
		[ -f "$DATA/awake-on-charger" ] || exit 0                 # (no ", not charging" choice: nothing to watch)
		echo $$ > "$PIDFILE"
		# udevadm writes into a named pipe this shell reads itself (not a | pipeline), so a TERM to this shell stops udevadm too:
		# nothing is left behind blocked on the kernel's events
		FIFO="${CARTSHELF_TMP:-/tmp}/cartshelf-charger.$$"
		rm -f "$FIFO"
		mkfifo "$FIFO" || exit 1
		"$UDEVADM" monitor --kernel --subsystem-match=power_supply > "$FIFO" 2>/dev/null &
		MON=$!
		trap 'kill "$MON" 2>/dev/null; rm -f "$FIFO"; exit 0' TERM INT
		trap 'kill "$MON" 2>/dev/null; rm -f "$FIFO"; [ "$(cat "$PIDFILE" 2>/dev/null)" = "$$" ] && rm -f "$PIDFILE"' EXIT
		while read -r line; do
			case "$line" in
				*power_supply*)
					check
					[ -f "$DATA/awake-on-charger" ] || exit 0      # the choice went back to a plain time: done
					;;
			esac
		done < "$FIFO"
		;;
	*)
		echo "usage: $0 check|watch [DATA]" >&2
		exit 1
		;;
esac
