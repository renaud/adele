#!/usr/bin/env bash
# Corrects the column `suspect` of the OGN hours that are already stored (Renaud, 2026-12-31).
# Why: the first rule marked every row of a device that showed 3 aircraft types or more in an hour. An
# aircraft heard by many ground stations gets there through a few badly decoded messages: on 2026-12-30
# the rule marked 24 % of the rows, most of them good. The new rule is in datasets/ogn_aprs_ch/fetch.py
# (_suspect); a stored hour is never fetched again (`revisions: none`), so this script applies it there.
#
# Push main first, then run from the repository root on the Mac:
#   ssh s 'sudo bash -s' < deploy/ogn-suspect.sh 2>&1 | tee deploy/ogn-suspect.txt
# The output shows "<host>" in place of the name of the machine.
#
# 1. checks (nothing is changed before they pass): /opt/adele without local changes, origin/main has the
#    new rule; lists the commits that come with it;
# 2. /opt/adele to origin/main, uv sync, validate: the next hours get the new rule. The recorder goes on;
# 3. waits for the lock of the dataset (a fetch holds it), at most 5 minutes, and keeps it to step 5;
# 4. copies the files of the table positions to /root/adele-ogn-positions (root only);
# 5. as the user adele, one file (one day) after the other: computes `suspect` again from the other
#    columns, writes the new file next to the old one, compares the two (same rows, no other column
#    changed), then puts it in the place of the old one. A file that is already right is not written.
#    Owner and mode must stay the same;
# 6. restarts adele-server.service (the card has a new code), GET /health.
# Written so that it can be run again: it then finds nothing to correct.
#
# Undo, as root: cp -p /root/adele-ogn-positions/*.parquet /var/lib/adele/ogn_aprs_ch/positions/
#   (only on the same UTC day: the file of the day grows every hour)
set -uo pipefail
# bash reads this script from stdin (bash -s): external programs that could read stdin get </dev/null.

BIN=/opt/adele/server/.venv/bin/adele-server
PY=/opt/adele/server/.venv/bin/python
export PYTHONDONTWRITEBYTECODE=1  # root must not leave __pycache__ in /opt/adele
CONF=/etc/adele/adele-server.toml
DATA=/var/lib/adele/ogn_aprs_ch
TABLE=$DATA/positions
BACKUP=/root/adele-ogn-positions

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
step=0
fail() { echo "FAILED at step $step: $*"; exit 1; }

main() {
step=1; echo "== 1. checks"
[ -z "$(git -C /opt/adele status --porcelain --untracked-files=no </dev/null)" ] || fail "/opt/adele has local changes (git status)"
git -C /opt/adele fetch -q origin </dev/null || fail "git fetch"
git -C /opt/adele grep -q '^MAIN_SHARE = 0.7 ' origin/main -- datasets/ogn_aprs_ch/fetch.py </dev/null \
  || fail "origin/main has no MAIN_SHARE = 0.7 in fetch.py: push main first"
ls "$TABLE"/*.parquet >/dev/null 2>&1 || fail "no file in $TABLE"
[ -f "$DATA/.lock" ] || fail "no $DATA/.lock"
echo "commits that come with this update (a new unit or secret among them needs update-main.sh first):"
git -C /opt/adele log --format='  %h %s' HEAD..origin/main </dev/null | cut -c1-120

step=2; echo "== 2. code"
git -C /opt/adele merge -q --ff-only origin/main </dev/null || fail "git merge --ff-only"
(cd /opt/adele/server && UV_PYTHON_INSTALL_DIR=/opt/uv-python /usr/local/bin/uv sync -q --no-dev --locked </dev/null) \
  || fail "uv sync"
echo "now: $(git -C /opt/adele log -1 --format='%h %ad' --date=short </dev/null)"
(cd /tmp && sudo -u adele "$BIN" --config "$CONF" validate </dev/null | grep ogn_aprs_ch) || fail "validate"

step=3; echo "== 3. the lock of the dataset"
exec 9<"$DATA/.lock" || fail "open the lock"
flock -w 300 9 || fail "a fetch still holds the lock after 5 minutes: run again later"
before=$(stat -c '%n %U:%G %a' "$TABLE"/*.parquet)
echo "locked"

step=4; echo "== 4. the copy"
if [ -e "$BACKUP" ]; then
  echo "$BACKUP is already there (an earlier run): kept"
else
  # under another name first: a copy that stops halfway must not pass for a whole one
  (umask 077; mkdir -p "$BACKUP.part" && cp -p "$TABLE"/*.parquet "$BACKUP.part/" </dev/null) || fail "copy to $BACKUP.part"
  for f in "$TABLE"/*.parquet; do cmp "$f" "$BACKUP.part/${f##*/}" </dev/null || fail "the copy of $f differs"; done
  mv "$BACKUP.part" "$BACKUP" || fail "rename $BACKUP.part"
  echo "$BACKUP: $(du -sh "$BACKUP" </dev/null | cut -f1)"
fi

step=5; echo "== 5. the rows"
(cd /tmp && sudo -u adele "$PY" - "$TABLE" <<'PY'
import glob, os, sys
import duckdb

# the same rule as _suspect in datasets/ogn_aprs_ch/fetch.py
NEW = """
WITH a AS (SELECT *, count(*) OVER (PARTITION BY received_hour, device, aircraft_type) AS _n,
                  count(*) OVER (PARTITION BY received_hour, device) AS _rows FROM old),
     b AS (SELECT *, max(_n) OVER (PARTITION BY received_hour, device) AS _most FROM a)
SELECT * EXCLUDE (_n, _rows, _most) REPLACE (
    CASE WHEN _most / _rows < 0.7::DOUBLE THEN 'changing_type'
         WHEN _n < _most THEN 'other_type'
         WHEN ground_speed > 1200 OR altitude > 15000 OR abs(climb) >= 50.7::DOUBLE THEN 'impossible_value'
    END AS suspect)
FROM b ORDER BY received_hour, valid_at, seq"""  # the order of adele (_order in storage.py)
for path in sorted(glob.glob(sys.argv[1] + "/*.parquet")):
    day, tmp = os.path.basename(path)[:-8], path + ".tmp-suspect"
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'; SET threads = 2; SET memory_limit = '1GB'")
    con.execute(f"CREATE VIEW old AS SELECT * FROM read_parquet('{path}')")
    try:
        con.execute(f"COPY ({NEW}) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
        con.execute(f"CREATE VIEW new AS SELECT * FROM read_parquet('{tmp}')")
        if con.execute("DESCRIBE old").fetchall() != con.execute("DESCRIBE new").fetchall():
            sys.exit(f"{day}: other columns or types. This file is unchanged")
        rows, was = con.execute("SELECT count(*), count(suspect) FROM old").fetchone()
        new_rows, now = con.execute("SELECT count(*), count(suspect) FROM new").fetchone()
        pairs, other = con.execute("""WITH o AS (SELECT * EXCLUDE (suspect) FROM old), n AS (SELECT * EXCLUDE (suspect) FROM new)
            SELECT count(*), count(*) FILTER (o IS DISTINCT FROM n) FROM o JOIN n USING (received_hour, seq)""").fetchone()
        if not (rows == new_rows == pairs and other == 0):
            sys.exit(f"{day}: {rows} rows, {new_rows} in the new file, {pairs} pairs, {other} differ. This file is unchanged")
        marks = con.execute("""SELECT count(*) FROM old JOIN new USING (received_hour, seq)
            WHERE old.suspect IS DISTINCT FROM new.suspect""").fetchone()[0]
        if marks:
            os.chmod(tmp, os.stat(path).st_mode & 0o777)  # sudo sets its own umask
            os.replace(tmp, path)
        print(f"{day}: {rows} rows, marked {was} --> {now}, {marks} marks changed, no other column changed", flush=True)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
PY
) || fail "the rows (the days without a line above are unchanged)"
[ "$before" = "$(stat -c '%n %U:%G %a' "$TABLE"/*.parquet)" ] || fail "owner, mode or list of files changed: the query server may not read them"
exec 9<&-  # frees the lock

step=6; echo "== 6. the query server"
systemctl restart adele-server.service </dev/null || fail "restart adele-server.service"
ok=no
for _ in $(seq 1 60); do
  curl -fsS -o /dev/null http://127.0.0.1:8000/health </dev/null 2>/dev/null && { ok=yes; break; }
  sleep 1
done
[ "$ok" = yes ] || { journalctl -u adele-server.service -n 20 --no-pager -o cat </dev/null; fail "GET /health"; }
echo "GET /health: ok"
echo "== done"
}

# the output is kept in a file next to public ones: no name of the machine in it
main 2>&1 | sed -u -e "s/$(hostname)/<host>/g"
exit "${PIPESTATUS[0]}"
