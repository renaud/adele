#!/usr/bin/env bash
# The OGN recorder and its dataset ogn_aprs_ch (D39): installs the service, starts the recording, starts
# the hourly fetch.
#
# Push main first, then run as root from the repository root on the Mac:
#   ssh s 'sudo bash -s' < deploy/ogn-recorder.sh 2>&1 | tee deploy/ogn-recorder.txt
# The output shows "<host>" in place of the name of the machine.
#
# 1. checks (nothing is changed before they pass): /opt/adele without local changes, origin/main holds
#    the recorder, uid 5103 free (or already adele-ogn's), nft there, 8 GB of disk;
# 2. /opt/adele to origin/main, uv sync, validate. The other fetches go on;
# 3. the user adele-ogn (uid 5103); the user adele joins its group, to read the hours. adele-query does
#    not: queries read only adele's own tables;
# 4. adele-ogn.service with its network rules (a table of nft for this one uid), both checked first;
# 5. start, then waits at most 2 minutes for lines of ground stations in the file of the hour;
# 6. checks: the user adele-ogn can't reach adele's own port on this machine, adele can read the hours,
#    adele-query can't. If not, the recorder is stopped;
# 7. restarts adele-server.service (it reads the catalog at start), GET /health;
# 8. the timer of the dataset, with ticks from minute 7: the hour is closed by then. Its first fetch, before
#    the first full hour is closed, fails with "closed no hour": expected, the next one repairs it.
# Written so that it can be run again (it then restarts the recorder: some seconds are lost). Not yet
# tried twice.
#
# Undo, as root: systemctl disable --now adele-fetch@ogn_aprs_ch.timer adele-ogn.service
#   The recorded hours stay in /var/lib/adele-ogn: nothing can fetch them again.
set -uo pipefail
# bash reads this script from stdin (bash -s): external programs that could read stdin get </dev/null.

BIN=/opt/adele/server/.venv/bin/adele-server
PY=/opt/adele/server/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1  # root must not leave __pycache__ in /opt/adele
CONF=/etc/adele/adele-server.toml
DATA=/var/lib/adele-ogn
UNITS=/etc/systemd/system
OGN_UID=5103
TIMER=adele-fetch@ogn_aprs_ch.timer

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
step=0
fail() { echo "FAILED at step $step: $*"; exit 1; }
stop_and_fail() { systemctl disable -q --now adele-ogn.service </dev/null; fail "$* (adele-ogn.service is stopped and disabled)"; }

main() {
step=1; echo "== 1. checks"
[ -z "$(git -C /opt/adele status --porcelain --untracked-files=no </dev/null)" ] || fail "/opt/adele has local changes (git status)"
git -C /opt/adele fetch -q origin </dev/null || fail "git fetch"
for f in deploy/adele-ogn.service deploy/adele-ogn.nft datasets/ogn_aprs_ch/recorder.py; do
  git -C /opt/adele cat-file -e "origin/main:$f" </dev/null 2>/dev/null || fail "origin/main has no $f: push main first"
done
owner=$(getent passwd "$OGN_UID" </dev/null | cut -d: -f1)
[ -z "$owner" ] || [ "$owner" = adele-ogn ] || fail "uid $OGN_UID belongs to $owner"
# Docker keeps the uids of its images: a process may have a uid that /etc/passwd doesn't know
[ -n "$owner" ] || [ -z "$(ps -eo uid= </dev/null | tr -d ' ' | grep -x "$OGN_UID")" ] || fail "uid $OGN_UID is in use"
[ -x /usr/sbin/nft ] || fail "no /usr/sbin/nft"
free_gb=$(df --output=avail -BG / </dev/null | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 8 ] || fail "only $free_gb GB free on / (the recorder stops below 5 GB)"
echo "runs: $(git -C /opt/adele log -1 --format='%h %ad' --date=short </dev/null); $free_gb GB free"
echo "commits that come with this update (a new unit or secret among them needs update-main.sh first):"
git -C /opt/adele log --format='  %h %s' HEAD..origin/main </dev/null | cut -c1-120

step=2; echo "== 2. code"
git -C /opt/adele merge -q --ff-only origin/main </dev/null || fail "git merge --ff-only"
(cd /opt/adele/server && UV_PYTHON_INSTALL_DIR=/opt/uv-python /usr/local/bin/uv sync -q --no-dev --locked </dev/null) \
  || fail "uv sync"
echo "now: $(git -C /opt/adele log -1 --format='%h %ad' --date=short </dev/null)"
(cd /tmp && sudo -u adele "$BIN" --config "$CONF" validate </dev/null | tail -2) || fail "validate"

step=3; echo "== 3. the user adele-ogn"
id adele-ogn >/dev/null 2>&1 || useradd --system --uid "$OGN_UID" --user-group --no-create-home \
  --home-dir /nonexistent --shell /usr/sbin/nologin adele-ogn || fail "useradd"
usermod -aG adele-ogn adele || fail "usermod"
id adele-ogn; id adele; id adele-query

step=4; echo "== 4. the service and its network rules"
/usr/sbin/nft -c -f /opt/adele/deploy/adele-ogn.nft </dev/null || fail "nft refuses adele-ogn.nft"
install -o root -g root -m 0644 /opt/adele/deploy/adele-ogn.service "$UNITS/" || fail "install the unit"
systemctl daemon-reload || fail "daemon-reload"
systemd-analyze verify "$UNITS/adele-ogn.service" </dev/null || fail "systemd-analyze verify"

step=5; echo "== 5. start"
began=$(date '+%Y-%m-%d %H:%M:%S')
systemctl enable -q adele-ogn.service </dev/null && systemctl restart adele-ogn.service </dev/null || stop_and_fail "start"
got=no
for _ in $(seq 1 60); do
  "$PY" - "$DATA/open" <<'PY' && { got=yes; break; }
import glob, json, sys
s = [json.load(open(p)) for p in glob.glob(sys.argv[1] + "/*.json")]
sys.exit(not any(x["receivers"] > 0 for x in s))
PY
  sleep 2
done
journalctl -u adele-ogn.service --since "$began" -n 20 --no-pager -o cat </dev/null
[ "$got" = yes ] || stop_and_fail "no line of a ground station after 2 minutes"
cat "$DATA"/open/*.json; echo
systemctl show -p MemoryCurrent -p MemoryMax adele-ogn.service </dev/null

step=6; echo "== 6. who reaches what"
[ "$(systemctl is-active adele-server.service </dev/null)" = active ] || fail "adele-server.service doesn't run: the test needs its port"
port_test='import socket, sys
try: socket.create_connection(("127.0.0.1", 8000), 5).close()
except OSError as e: print(type(e).__name__); sys.exit(1)'
(cd /tmp && "$PY" -c "$port_test" </dev/null) || fail "port 8000 doesn't answer root: the test would prove nothing"
if (cd /tmp && sudo -u adele-ogn "$PY" -c "$port_test" </dev/null); then
  stop_and_fail "adele-ogn reaches port 8000 of this machine: the rules of nft don't hold"
fi
echo "adele-ogn: port 8000 refused (as wanted)"
(cd /tmp && sudo -u adele ls "$DATA/hours" >/dev/null </dev/null) || stop_and_fail "adele can't read $DATA/hours"
(cd /tmp && sudo -u adele-query ls "$DATA" >/dev/null 2>&1 </dev/null) && stop_and_fail "adele-query can read $DATA"
echo "adele reads the hours, adele-query doesn't"

step=7; echo "== 7. the query server"
systemctl restart adele-server.service </dev/null || fail "restart adele-server.service"
ok=no
for _ in $(seq 1 60); do
  curl -fsS -o /dev/null http://127.0.0.1:8000/health </dev/null 2>/dev/null && { ok=yes; break; }
  sleep 1
done
[ "$ok" = yes ] || { journalctl -u adele-server.service -n 20 --no-pager -o cat </dev/null; fail "GET /health"; }
echo "GET /health: ok"

step=8; echo "== 8. the hourly fetch"
install -d -m 0755 "$UNITS/$TIMER.d" || fail "$TIMER.d"
printf '%s\n' "# deploy/ogn-recorder.sh: the recorder closes an hour at minute 0; the first tick after it is at minute 7" \
  "[Timer]" "OnCalendar=" "OnCalendar=*-*-* *:07/10:00" > "$UNITS/$TIMER.d/slot.conf" || fail "slot.conf"
systemctl daemon-reload || fail "daemon-reload"
systemctl enable -q "$TIMER" </dev/null && systemctl restart "$TIMER" </dev/null || fail "start $TIMER"
systemctl list-timers --all --no-pager "$TIMER" </dev/null | cut -c1-110
echo "== done. After the next full hour and 10 minutes:"
echo "   journalctl -u adele-ogn -n 5; journalctl -u adele-fetch@ogn_aprs_ch.service -n 5"
}

# the output is kept in a file next to public ones: no name of the machine in it
main 2>&1 | sed -u -e "s/$(hostname)/<host>/g"
exit "${PIPESTATUS[0]}"
