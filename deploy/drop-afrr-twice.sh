#!/usr/bin/env bash
# Removes the 105 aFRR prices that entsoe_activated_balancing_prices stores twice (Renaud, 2026-12-29).
# Why: for 2026-11-26 23:00 to 2026-11-27 13:00 UTC ENTSO-E changed the resource type from generation to
# mixed after adele's first fetch. The type is part of the key, so the policy `overwrite` kept both rows,
# with the same price. No fetch brings the old rows back: ENTSO-E serves these hours as mixed, and the
# lookback (14 days) no longer reaches them.
#
# 1. waits for the lock of the dataset (a fetch holds it), at most 2 minutes, and keeps it to the end;
# 2. copies the partition file 2026-11.parquet to /root (root only);
# 3. as the user adele: finds the generation rows of these hours that have a mixed twin with the same
#    price. It stops unless there are exactly 105. It writes the file without them next to the old one,
#    compares the two (105 rows less, no other row changed), then puts it in the place of the old one;
# 4. compares owner and mode of the file before and after.
# Run again, it finds no such row and changes nothing.
#
# Run from the repository root on the Mac, not at minute 0 (the hourly fetch):
#   ssh s 'sudo bash -s' < deploy/drop-afrr-twice.sh 2>&1 | tee deploy/drop-afrr-twice.txt
# Undo, as root: cp -p /root/adele-afrr-2026-11.parquet /var/lib/adele/entsoe_activated_balancing_prices/prices/2026-11.parquet
#   (only before the file changes again: it holds November 2026, which no scheduled fetch touches now)
set -uo pipefail
# bash reads this script from stdin (bash -s): external programs that could read stdin get </dev/null.

PY=/opt/adele/server/.venv/bin/python
DATA=/var/lib/adele/entsoe_activated_balancing_prices
FILE=$DATA/prices/2026-11.parquet
BACKUP=/root/adele-afrr-2026-11.parquet

[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
fail() { echo "FAILED: $*"; exit 1; }

echo "== 1. the lock of the dataset"
[ -f "$FILE" ] || fail "no $FILE"
[ -f "$DATA/.lock" ] || fail "no $DATA/.lock"
exec 9<"$DATA/.lock" || fail "open the lock"
flock -w 120 9 || fail "a fetch still holds the lock after 2 minutes: run again later"
before=$(stat -c '%U:%G %a' "$FILE")
echo "locked; $FILE is $before, $(stat -c %s "$FILE") bytes"

echo "== 2. the copy"
if [ -e "$BACKUP" ]; then
  echo "$BACKUP is already there (an earlier run): kept"
else
  (umask 077; cp --preserve=timestamps "$FILE" "$BACKUP" </dev/null) || fail "copy to $BACKUP"
  cmp "$FILE" "$BACKUP" </dev/null || fail "the copy differs"
  echo "$BACKUP"
fi

echo "== 3. the rows"
(cd /tmp && umask 022 && sudo -u adele "$PY" -c '
import os, sys
import duckdb
path, tmp, want = sys.argv[1], sys.argv[1] + ".tmp-drop", 105
con = duckdb.connect()
con.execute("SET TimeZone = $$UTC$$")
con.execute("CREATE TABLE old AS SELECT * FROM read_parquet($p)", {"p": path})
con.execute("""CREATE TABLE twice AS SELECT g.* FROM old g SEMI JOIN (SELECT * FROM old WHERE resource = $$mixed$$) m
    ON g.area = m.area AND g.reserve = m.reserve AND g.direction = m.direction
       AND g.delivery_start = m.delivery_start AND g.price = m.price
    WHERE g.reserve = $$aFRR$$ AND g.resource = $$generation$$
      AND g.delivery_start BETWEEN TIMESTAMPTZ $$2026-11-26 23:00:00+00$$ AND TIMESTAMPTZ $$2026-11-27 13:00:00+00$$""")
def count(sql):
    return con.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
rows, n = count("FROM old"), count("FROM twice")
print(f"{rows} rows in the file, {n} of them twice")
if n == 0:
    print("nothing to do")
    sys.exit()
if n != want:
    sys.exit(f"expected {want}: nothing changed")
try:
    con.execute(f"""COPY (SELECT o.* FROM old o ANTI JOIN twice t USING (area, reserve, resource, direction, delivery_start)
        ORDER BY delivery_start, area, reserve, resource, direction)
        TO $${tmp}$$ (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"CREATE VIEW new AS SELECT * FROM read_parquet($${tmp}$$)")
    same_columns = con.execute("DESCRIBE old").fetchall() == con.execute("DESCRIBE new").fetchall()
    gone, added = count("FROM old EXCEPT ALL FROM new"), count("FROM new EXCEPT ALL FROM old")
    not_ours = count("(FROM old EXCEPT ALL FROM new) EXCEPT ALL FROM twice")
    if not (same_columns and count("FROM new") == rows - want and (gone, added, not_ours) == (want, 0, 0)):
        sys.exit(f"the new file is not the old one without these rows ({gone}, {added}, {not_ours}): nothing changed")
    os.replace(tmp, path)
finally:
    if os.path.exists(tmp):
        os.remove(tmp)
print(f"{rows - want} rows in the new file, {gone} removed, 0 others changed")
' "$FILE" </dev/null) || fail "the rows"

echo "== 4. owner and mode"
after=$(stat -c '%U:%G %a' "$FILE")
echo "before $before, after $after"
[ "$before" = "$after" ] || fail "owner or mode changed: the query server may not read the file"
echo "== done. The checks of the dataset run again with its next fetch"
