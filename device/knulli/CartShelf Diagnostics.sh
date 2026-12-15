#!/bin/bash
# CartShelf Diagnostics: checks the device and CartShelf, changes nothing.
# Run it from Ports. The report is written to the games card at
#   system/cartshelf/diagnostics.txt
# (on the device: /userdata/system/cartshelf/diagnostics.txt; system/retroshelf/ before the rename).

# CartShelf can live in two places: installed as a PortMaster port
# (roms/ports/cartshelf/app) or by tools/install_to_card.py / install_to_sp.py (system/cartshelf/app).
# Use whichever copy is newer. A card from before the rename (2026-11-28) has them under retroshelf/:
# still found; its settings stay in system/retroshelf until a CartShelf-named copy is installed.
APP=
for d in /userdata/roms/ports/cartshelf/app /userdata/system/cartshelf/app \
	/userdata/roms/ports/retroshelf/app /userdata/system/retroshelf/app; do  # OLD-NAME: retroshelf/ = before the rename
	[ -f "$d/main.py" ] || continue
	if [ -z "$APP" ] || [ "$d/main.py" -nt "$APP/main.py" ]; then
		APP=$d
	fi
done
[ -n "$APP" ] || APP=/userdata/system/cartshelf/app
case "$APP" in
	*/cartshelf/app) DATA=/userdata/system/cartshelf ;;
	*) DATA=/userdata/system/retroshelf ;;  # OLD-NAME: an app from before the rename keeps its old settings folder
esac
OLD_DATA=/userdata/system/retroshelf  # OLD-NAME: the settings folder before the rename
OUT="$DATA/diagnostics.txt"
mkdir -p "$DATA"

section() { echo; echo "== $*"; }

{
	echo "CartShelf diagnostics report"
	echo "date: $(date '+%F %T %Z')"

	section "system"
	uname -a
	for f in /usr/share/batocera/batocera.version /usr/share/knulli/knulli.version /boot/knulli.board; do
		[ -f "$f" ] && echo "$f: $(head -n 1 "$f")"
	done
	ls /usr/share 2>/dev/null | grep -i -E '^(knulli|batocera)' | sed 's/^/share dir: /'
	echo "uptime: $(uptime)"

	section "cpu"
	echo "cores: $(nproc 2>/dev/null)"
	grep -m 1 -i -E 'hardware|model name' /proc/cpuinfo
	for c in /sys/devices/system/cpu/cpu[0-9]*; do
		f="$c/cpufreq"
		[ -d "$f" ] || continue
		echo "$(basename "$c"): governor=$(cat "$f/scaling_governor" 2>/dev/null) cur=$(cat "$f/scaling_cur_freq" 2>/dev/null) min=$(cat "$f/scaling_min_freq" 2>/dev/null) max=$(cat "$f/scaling_max_freq" 2>/dev/null) hwmax=$(cat "$f/cpuinfo_max_freq" 2>/dev/null)"
	done
	echo "available governors: $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_available_governors 2>/dev/null)"

	section "gpu"
	ls -l /dev/dri 2>/dev/null
	for d in /sys/class/devfreq/*; do
		[ -d "$d" ] || continue
		echo "$(basename "$d"): governor=$(cat "$d/governor" 2>/dev/null) cur=$(cat "$d/cur_freq" 2>/dev/null) max=$(cat "$d/max_freq" 2>/dev/null)"
	done

	section "memory"
	free -m

	section "storage"
	df -h / /userdata /boot 2>/dev/null
	mount | grep -E 'userdata|/boot|mmcblk' | sed 's/^/mount: /'

	section "temperature (millidegrees C)"
	for t in /sys/class/thermal/thermal_zone*; do
		[ -d "$t" ] && echo "$(cat "$t/type" 2>/dev/null): $(cat "$t/temp" 2>/dev/null)"
	done

	section "battery"
	for p in /sys/class/power_supply/*; do
		[ -d "$p" ] && echo "$(basename "$p"): capacity=$(cat "$p/capacity" 2>/dev/null) status=$(cat "$p/status" 2>/dev/null)"
	done

	section "knulli integration"
	ls -l /userdata/system/knulli.conf /userdata/system/batocera.conf 2>&1
	for c in emulatorlauncher knulli-audio batocera-audio knulli-brightness batocera-brightness \
		knulli-wifi batocera-wifi knulli-settings-get batocera-settings-get python3 pidof; do
		printf '%-24s %s\n' "$c" "$(command -v "$c" || echo MISSING)"
	done
	echo "emulationstation services: $(ls /etc/init.d/ 2>/dev/null | grep -i emulation | tr '\n' ' ')"
	echo "boot scripts mentioning custom.sh: $(grep -l custom.sh /etc/init.d/* 2>/dev/null | tr '\n' ' ')"
	ls -l /userdata/system/custom.sh 2>&1
	ls -l /usr/share/emulationstation/es_systems.cfg /userdata/system/configs/emulationstation/es_systems*.cfg 2>&1
	echo "volume now: $( (knulli-audio getSystemVolume || batocera-audio getSystemVolume) 2>/dev/null | head -n 1)"
	echo "brightness now: $( (knulli-brightness || batocera-brightness) 2>/dev/null | head -n 1)"

	section "input devices"
	grep -E '^N: Name' /proc/bus/input/devices

	section "processes"
	ps 2>/dev/null | grep -i -E 'emulationstation|python|retroshelf|custom' | grep -v grep  # RENAME-STEP2

	section "python"
	python3 --version 2>&1
} > "$OUT" 2>&1

# CartShelf's own checks and speed tests (needs Python; works without pygame too)
if command -v python3 >/dev/null 2>&1 && [ -d "$APP/cartshelf" ]; then
	cd "$APP" && python3 -m cartshelf.diagnostics >> "$OUT" 2>&1
else
	echo "== cartshelf: skipped (python3 or the app is missing)" >> "$OUT"
fi

# The settings self-test (2026-11-21): every CartShelf setting tried off-screen on a copy of the
# settings; its own report is system/retroshelf/selftest.txt. Skipped when CartShelf's menu runs  # RENAME-STEP2
# the diagnostics (START > System Information has its own self-test item).
if [ -z "$CARTSHELF_NO_SELFTEST" ] && command -v python3 >/dev/null 2>&1 && [ -f "$APP/main.py" ]; then
	echo >> "$OUT"
	echo "== settings self-test (full report: $DATA/selftest.txt)" >> "$OUT"
	( cd "$APP" && SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYGAME_HIDE_SUPPORT_PROMPT=1 \
		python3 main.py --selftest --data "$DATA" > "$DATA/selftest.log" 2>&1 )
	grep -E '^(FAIL|WARN)' "$DATA/selftest.txt" >> "$OUT" 2>/dev/null
	tail -n 1 "$DATA/selftest.txt" >> "$OUT" 2>/dev/null || echo "(no self-test report)" >> "$OUT"
fi

{
	section "logs"
	for f in boot.log error.log console.log retroshelf.log; do  # RENAME-STEP2
		echo "--- $f (last 40 lines)"
		tail -n 40 "$DATA/$f" 2>/dev/null || echo "(none)"
	done
	echo
	echo "end of report"
} >> "$OUT" 2>&1
sync
