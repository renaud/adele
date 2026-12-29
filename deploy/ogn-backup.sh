#!/bin/bash
# Copies the closed hours of the OGN recorder from the server to this Mac. Nothing can fetch them again:
# this is the only other copy (D39). Run on the Mac:
#   deploy/ogn-backup.sh              copy what is new
#   deploy/ogn-backup.sh --install    the same every Sunday at 12:00 (at the next wake if the Mac sleeps)
#   deploy/ogn-backup.sh --uninstall
# To ~/adele-ogn-backup: outside SWITCHdrive (its quota), not a *_nosync folder (those hold what can be
# downloaded again). A closed hour never changes, so a file that is here is not copied again, and a file
# that is deleted on the server stays here.
set -uo pipefail

SRC=${OGN_SRC:-s:/var/lib/adele-ogn/hours/}   # OGN_SRC and OGN_DEST: for a test with local folders
DEST=${OGN_DEST:-$HOME/adele-ogn-backup}
LABEL=ch.adele.ogn-backup
PLIST=$HOME/Library/LaunchAgents/$LABEL.plist

case "${1:-}" in
--install)
  mkdir -p "$DEST" "$HOME/Library/LaunchAgents"
  cp "$0" "$DEST/ogn-backup.sh" && chmod 0755 "$DEST/ogn-backup.sh" || exit 1   # not in a worktree that may go
  cat > "$PLIST" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$DEST/ogn-backup.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>12</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$DEST/backup.log</string>
  <key>StandardErrorPath</key><string>$DEST/backup.log</string>
</dict></plist>
XML
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null
  launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "installed: Sundays at 12:00, log in $DEST/backup.log"
  exit ;;
--uninstall)
  launchctl bootout "gui/$(id -u)/$LABEL"; rm -f "$PLIST"; exit ;;
"") ;;
*) echo "usage: $0 [--install | --uninstall]"; exit 1 ;;
esac

mkdir -p "$DEST/hours" || exit 1
mark=$(mktemp "$DEST/.start.XXXXXX") || exit 1
trap 'rm -f "$mark"' EXIT
echo "$(date '+%Y-%m-%d %H:%M') from $SRC"
case "$SRC" in
*:*) rsync -r --ignore-existing --rsync-path='sudo rsync' "$SRC" "$DEST/hours/" ;;
*) rsync -r --ignore-existing "$SRC" "$DEST/hours/" ;;
esac || { echo "FAILED: rsync"; exit 1; }

bad=0; new=0
while IFS= read -r f; do   # every new file must be whole, else it goes and is copied again next time
  new=$((new + 1))
  gzip -t "$f" 2>/dev/null || { echo "not whole, removed: $f"; rm -f "$f"; bad=1; }
done < <(find "$DEST/hours" -name '*.gz' -newer "$mark")
hours=0
for j in "$DEST"/hours/*.json; do
  [ -e "$j" ] || continue
  hours=$((hours + 1))
  for k in positions receivers; do [ -e "${j%.json}.$k.gz" ] || { echo "missing: ${j%.json}.$k.gz"; bad=1; }; done
done
echo "$new new files, $hours hours here, last $(ls "$DEST/hours" | grep json | tail -1 | cut -c1-13), $(du -sh "$DEST" | cut -f1)"
[ "$bad" = 0 ] || { echo "FAILED: see above"; exit 1; }
