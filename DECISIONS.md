# Decisions

Implementation choices and why we made them. SPEC.md says what adele does. This file says how
we build it, why, and which alternatives we rejected.

Open questions sit at the top. When one is answered, it becomes a new Dn entry and leaves the
list.

Entries are append-only. To reverse a decision, add a new entry that supersedes it, and add
"Superseded by Dn" to the old one. Don't change the old entry otherwise.

## Open

None.

## D1 - Client depends only on DuckDB; frictionless is server-only (2026-11-13)

**Decision.** The client package depends on duckdb only. frictionless-py is a server dependency.

**Why.** The client is what every team member installs. Measured with `uv pip compile` (Linux,
Python 3.12, duckdb 2.0.0, frictionless 5.21.0; install sizes measured on macOS):

- duckdb: 0 dependencies, ~49 MB (one native wheel).
- frictionless: 38 dependencies, ~35 MB. Most of them serve features that adele doesn't use:
  reading tabular data (petl, chardet, simpleeval), its own CLI (typer, rich, shellingham),
  report rendering (jinja2, marko, tabulate). The server only needs frictionless to validate
  descriptors at startup (SPEC.md, Catalog).
- For scale: fastapi + uvicorn alone bring 14 packages. fastapi + uvicorn + duckdb +
  frictionless + pyyaml bring 47.

**Rejected.**

- frictionless on both sides.
- Replacing frictionless on the server by jsonschema + pyyaml, validating against the Data
  Package JSON Schema (7 packages). Possible later, if the checks that frictionless runs beyond
  the JSON Schema turn out not to matter.

## D2 - The CLI uses the standard library only (2026-11-13)

**Decision.** The client parses its arguments with `argparse` and calls the server with
`urllib.request`, both from the standard library. With D1, the client installs one package:
duckdb.

**Why.** Rule: the CLI gets what it needs, with as few libraries as possible. Beyond DuckDB, the
CLI needs an argument parser for four subcommands, and an HTTP client, because every command
calls the server's REST API (`query` sends SQL, `pull` downloads Parquet files). The standard
library covers both. Users who call the REST API directly bring their own HTTP client (e.g.
`requests`); that adds nothing to the client's dependencies.

**Rejected.** typer + httpx (19 packages in total, with duckdb). typer generates help text from
type hints; httpx reuses connections when `pull` downloads many partitions. Neither matters at
four commands. Revisit if `pull` turns out slow.

## D3 - Two distributions: `adele` and `adele-server` (2026-11-13)

**Decision.** The client and the server ship as two separate distributions: `adele` (the CLI,
D1 and D2) and `adele-server`.

**Why.** Every team member installs the client; only the Linux server runs the server. With two
distributions, the server's dependencies can't end up in the client's install.

**Rejected.** One package with an optional extra (`pip install adele[server]`). The client
package would then contain the server code, which fails to import unless the extra is installed.

## D4 - The library and the CLI ship together in `adele` (2026-11-13)

**Decision.** The `adele` distribution (D3) contains both the Python library (`import adele`,
e.g. `adele.query(...)`) and the CLI. The library is the core. The CLI is a thin layer: each
subcommand parses its arguments, calls one library function and prints the result.
`[project.scripts]` in `pyproject.toml` creates the `adele` command on install.

**Why.** Agents that work in Python call the library; agents that use the shell call the CLI.
Since D2 the CLI adds no packages, so nothing argues for a split. With one code path, the CLI
and the library can't behave differently. The same package installs two ways:
`uv tool install adele` (the command, in its own environment) or `uv add adele` (importable in
a project).

**Rejected.** Three distributions (`adele`, `adele-cli`, `adele-server`), or a CLI extra
(`adele[cli]`). A split only pays off if the CLI needs dependencies that library users
shouldn't have to install (typer, rich).

## D5 - Client and server are two independent uv projects in one repo (2026-11-13)

**Decision.** One repo with two folders: `client/` (distribution `adele`) and `server/`
(distribution `adele-server`, D3). Each folder is an independent uv project with its own
`pyproject.toml`, `uv.lock` and `.venv`. For end-to-end tests, the server's dev dependency group
installs the client from its folder.

**Why.** The client's `.venv` then holds duckdb and nothing else (D1, D2). If client code imports
any other package, the import fails at once, in development and in the tests. In a shared
`.venv` the same import would succeed, because the server's packages are installed there, and
the error would show up only when a team member installs the client.

**Rejected.**

- A uv workspace (one lockfile and one `.venv` for both): it hides the imports that break D1
  and D2, for the reason above.
- Two GitHub repos: a change to the HTTP API changes both sides, and one commit should hold
  both.

## D6 - Library API for the POC (2026-11-13)

**Decision.** For the POC, the library has one function per CLI subcommand:

- `adele.datasets()` and `adele.describe(id)` return the text that the CLI prints.
- `adele.query(sql)` returns an object with `columns`, `rows`, `total` (the row count before
  the cap) and `footer`. Its `str()` is what the CLI prints.

**Why.** The server renders the describe card and the query footer as text, so that the CLI and
the HTTP fallback show the same thing. Returning that text costs nothing. `query` returns rows
because a Python agent computes on the values, not on printed text. The name `datasets` avoids
`list`, which would shadow Python's built-in.

**Later.** Typed returns for `datasets()` and `describe()` (e.g. the merged descriptor as a
dict), once someone uses them from Python. `pull()` comes with POC 2 (TODOs.md).

## D7 - On the Mac, the data folder is `data_nosync/` (2026-11-13)

**Decision.** When the server runs on the Mac, its data folder is `data_nosync/` at the repo
root. The suffix `_nosync` keeps it out of the SWITCHdrive sync, and `.gitignore` keeps it out
of git.

**Why.** Every fetch rewrites month partitions, which SWITCHdrive would upload again each time.
The folder has no backup. That is acceptable on the Mac, because a backfill from the ENTSO-E API
regenerates it. On the Linux server, the config sets the data folder, and SPEC.md, Backups,
applies.

## D8 - SQL table names are qualified: `<dataset>.<table>` (2026-11-13)

**Decision.** Option A of docs/sql-table-names.md. Each dataset is a DuckDB schema named after
its id. Each resource of its datapackage is a view in that schema, named after the resource.
Queries always name both: `entsoe_day_ahead_prices.prices`. Dataset ids and resource names use
`[a-z0-9_]` and start with a letter. A dataset id must not be a name that DuckDB reserves
(`main`, `temp`, `system`, `memory`, `information_schema`, `pg_catalog`). The server checks both
rules at startup.

**Why.**

- Two tables can't have the same name, by construction.
- It matches Frictionless exactly: package --> schema, resource --> table. Resource names only
  need to be unique within their package, as the standard says.
- An agent that leaves out the dataset id gets an error, not a wrong number. Tested with duckdb
  2.0.0: `FROM prices` returns `Did you mean "entsoe_day_ahead_prices.prices or
  entsoe_imbalance_prices.prices"?`
- The query footer reads the dataset from the schema name.
- The cost, a longer name in every query, is small: under C, table names would have to carry the
  source anyway to stay unique.

**Rejected.** B (no join on the server). C (a rule across the whole catalog that the standard
doesn't have, checked at startup; it was the first recommendation of docs/sql-table-names.md).
D (two ways to write the same query, and the search path must be set before the configuration is
locked).

## D9 - DuckDB writes the partitions; no ingestion library (2026-11-13)

**Decision.** The server writes the month partitions with DuckDB. For each delivery month of a
fetched batch: read the month's partition, drop the rows whose primary key is in the batch, add
the batch, write a temp file, rename it. No ingestion library.

**Why.** dlt (the candidate of docs/prior-art.md) would duplicate what adele already takes from
the descriptor: the fetch window (lookback, horizon) and the schema (`datapackage.yaml`). And its
file destination doesn't fit SPEC.md, Storage
(https://dlthub.com/docs/dlt-ecosystem/destinations/filesystem, read 2026-11-13):

- with plain Parquet files, "`merge` - falls back to `append`". Merge on a key needs Delta or
  Iceberg tables.
- the layout placeholders are the table name, the load id, the file id and the time of the
  load. None of them comes from a value in the rows, so dlt can't write one file per delivery
  month.

**Rejected.** dlt as a library. Revisit if the number of sources or of revision policies grows.

## D10 - Agent SQL: engine settings for reads, a statement filter for writes (2026-11-13)

**Decision.** Each query gets a fresh in-memory DuckDB connection: `enable_external_access =
false` with `allowed_directories = [data_dir]`, extensions neither installed nor loaded
automatically, `memory_limit`, `threads`, `TimeZone = 'UTC'`, then `lock_configuration = true`.
Only one statement per query, and only SELECT or EXPLAIN, as DuckDB's parser classifies it
(`extract_statements`). A timer calls `interrupt()` at the time limit. On the Linux server, the
HTTP process runs as a user that can only read the data folder; the fetch runs as another user.

**Why.** Measured with duckdb 2.0.0; the attempts are now tests (`server/tests/test_engine.py`):

- Reads outside the data folder fail, including `..` and symlinks. So do reads over https,
  installing or loading an extension, and changing a setting after the lock. `getenv` doesn't
  exist in the Python API.
- Writes inside an allowed folder succeed: `COPY ... TO`, `EXPORT DATABASE` and `ATTACH` created
  files next to the partitions. A query could have added or replaced a partition. No DuckDB
  setting makes an allowed folder read-only. The statement filter blocks these writes; the OS
  user is the layer that doesn't depend on parsing.
- DuckDB has no time limit of its own. `interrupt()` stopped a query after 1.00 s.
- SPEC.md, Security says the limits are set in the engine, not by inspecting the SQL text. The
  filter reads DuckDB's own parse, not the text, but it is still a check of the query. That is
  why the OS user matters on Linux.

Side effects: PIVOT is refused (DuckDB classifies it as MULTI, even inside a subquery).
DESCRIBE, SUMMARIZE and SHOW are SELECT and pass. `current_setting('allowed_directories')`
shows the server's data path (accepted).

**Rejected.** `allowed_paths` with one entry per partition file: it blocks new files, not the
replacement of a listed file.

## D11 - adele replaces `swiss_energy_data` (2026-11-13)

**Decision.** adele is the one data layer of the EnTr projects. Renaud drops the sibling project
`_EnTr/projects/swiss_energy_data/` (catalog as tables, `_asof` views, embargo, QA gate, source
YAMLs). What adele should keep from it is listed in `docs/from-swiss-energy-data.md`.

**Why.** The two projects overlapped on most of their scope (catalog, freshness, revisions,
checks against published figures), and both planned ENTSO-E next.

**Rejected.** adele serving `swiss_energy_data`'s tables to agents while it keeps the ingestion;
keeping both separate (one on the Mac for the swissgrid project, one on a server for the team).

## D12 - Published figures are checks, in `checks.yaml` (2026-11-13)

**Decision.** A dataset folder may hold `checks.yaml`: figures published by others (regulators,
exchanges, papers), each with a question, an SQL query, the expected value, a tolerance and the
source. The server runs them after each fetch, on `recheck` and on `adele-server check`. An error,
an empty result or a value outside the tolerance sets the status to failing and names the check.
The describe card shows one line about them, not the list.

**Why.** Renaud, 2026-11-13: "the figures ARE the QA". They test the stored numbers against
sources that don't go through adele. entsoe_day_ahead_prices has 82 (the 79 matches of
`qa/published_figures.md`, FR 2015 negative hours, CRE's rounded 96.9 and RTE's 513); all pass,
in about 2 s. Figures that differ for a known reason stay out and are explained in
`qa/published_figures.md`. A separate file, because 82 examples would put 82 queries in every
describe card: examples teach agents, checks test the data.

**Rejected.**

- `expected` and `source` on `adele.examples` (accepted first, changed for the size of the card).
- Agent QA with 3 runs per question. The 20 questions of `qa/` stay as a regression set, run
  once when the skill or the describe card changes. The figures don't test whether an agent finds
  the right SQL; those runs do.

## D13 - Each `fetch.py` declares its dependencies and runs through uv (2026-11-13)

**Decision.** A `fetch.py` with a PEP 723 block (`# /// script`) runs in a separate process:
the server writes a small runner with the block's dependencies plus pandas and pyarrow, starts it
with `uv run --no-project --script`, and reads the Parquet files that it writes to a temporary
folder. The time limit per fetch kills the process group. A `fetch.py` without the block runs in
a spawned child process, as before (the test datasets). The server no longer depends on
entsoe-py.

**Why.** WeatherNext 3 needs zarr, gcsfs and numcodecs; ENTSO-E needs entsoe-py. Each source's
libraries would otherwise land in the server's environment, and two sources may need versions
that conflict. A dataset folder that carries its own dependencies can also move to its own
repository later (packaging, TODOs.md). Cost, accepted by Renaud: the server needs uv, and access
to PyPI for the first run of each `fetch.py`. entsoe-py is pinned (0.8.1), because the fetch
calls two of its private functions.

**Rejected.** All source libraries as server dependencies.

## D14 - A dataset names its window column: `adele.window` (2026-11-13)

**Decision.** `adele.window` names the time column that the server uses for the fetch window,
for the [start, end) filter on staged rows and for the partitions. The default is
`delivery_start`. weathernext3 uses `init_time`. `adele list` shows the coverage of that column
when it is not `delivery_start`.

**Why.** A forecast run made at T covers T+1 h to T+48 h. With the window on the delivery time, a
run is read once for each day that it touches (2 to 3 times, 4.4 GB each), and the runs at the
edges of a backfill are cut. With the window on the init time, a run belongs to one window, is
read once and is stored whole. Accepted by Renaud on 2026-11-13. SPEC.md (Adding a dataset,
Storage) still says delivery time: paste-ready text in TODOs.md.

**Rejected.** A window on the delivery time for every dataset.

## D15 - Revision policy `none`: fetch only what isn't stored (2026-11-13)

**Decision.** A third policy next to `overwrite` and `append-only`: `revisions: none`, for
sources whose values never change once published (forecast runs). A fetch asks only for the
parts of the window that hold no stored value of the window column; a value counts as stored
only when every table of the dataset has rows for it. Each gap gets its own `fetch` call, and its
rows are cut to that gap. A fetched row whose key is stored with other values is an error, and
nothing is written. A backfill that stops can be run again and continues where it stopped.

**Why.** weathernext3 with `overwrite` re-read every run of its 12 h lookback at each hourly
refresh: about 22 GB per hour on the server, for runs that never change. With `none`, each run is
read once, and a run that appears late is still fetched while it is inside the lookback.
Accepted by Renaud on 2026-11-13.

**Known limit.** A run that never appears sets the status to failing only while it is inside the
lookback; after that the status clears. `stale` (TODOs.md) or a check on gaps would keep it
visible.

**Rejected.** `overwrite` with a short lookback (still re-reads), and passing the list of stored
values to `fetch` (changes the signature of every `fetch.py`).

## D16 - Partitions by month or by day, declared per dataset (2026-11-13)

**Decision.** `adele.partition: month | day`, default month, on the window column (D14).
weathernext3 uses day. A folder that holds files of the other size makes fetches and checks fail
until `adele-server repartition <id>` has rewritten it. The size is declared, not chosen by the
server, and day files are not compacted into months later.

**Why.** The merge rewrites a whole partition. A month of weathernext3 holds about 50 million
rows (730 MB), so each hourly run would rewrite 730 MB to add 70,000 rows; a day file is about
25 MB. A declared size is visible in git, and the skill `add-dataset` can choose it from the
backfill profile. Compaction would add a second layout and a step that rewrites checked data,
for almost no gain: DuckDB reads 365 files of 25 MB per year well. Accepted by Renaud on
2026-11-13.

**Rejected.** An automatic choice from the row count; compacting closed months.

## D17 - Instants: a table has `delivery_start` or `valid_at` (2026-11-13)

**Decision.** A table has exactly one time field. `delivery_start` marks the start of an interval
and comes with a resolution. `valid_at` marks an instant and has no resolution. Coverage uses
that field; `adele list` shows "instants" in the resolution column, and the card's conventions
say how to match an instant to an interval.

**Why.** WeatherNext 3 gives solar radiation as an amount over the hour that ends at the forecast
time (an interval), and cloud cover as the value at that time (an instant). Stored with
`delivery_start` and PT1H, a cloud value would read as a mean over the following hour, and a join
with hourly data would pair it with one hour although it is as close to the one before. A
different column name makes the difference visible to an agent. Accepted by Renaud on 2026-11-13
(clouds in `weathernext3.weather`).

**Rejected.** `delivery_start` with resolution PT0S (consistent, but a weight by duration gives
these rows zero weight); leaving instants out.

## D18 - Prepared for one repository per dataset (2026-11-13)

**Decision.** Every descriptor carries `adele.format: 1`; the server refuses a missing or
unknown format. `adele.secrets` lists the environment variables that a fetch gets; it gets
nothing else besides what uv and Python need (PATH, HOME, locale, certificates, proxies, `UV_*`,
`PYTHON*`, `XDG_*`). Both ways of running a fetch are subprocesses with that environment. The
server config lists `datasets_dirs`: an entry with a `datapackage.yaml` is one dataset (its folder
name is free), any other entry is a folder of datasets; a duplicate id is an error.
`datasets_dir` still works for one entry.

**Why.** Renaud, 2026-11-13: one repository per dataset, so that a dataset can have an owner
without access to the server code, can be shared outside the team, and the server repository
stays tidy. The split waits until the descriptor format has held for a week on the server (POC
step 6): today it changed six times (D12 to D17), and with separate repositories each change
means one pull request per dataset. Then: `git subtree split` per dataset, a template repository,
and `adele-server sync` with pinned tags that only the admin moves. Code from other owners runs
on the server, so a fetch must not see the secrets of other datasets. The filter covers
environment variables only; files that the fetch user can read stay readable.

**Rejected.** Splitting now; datasets as Python packages (each fetch needs its own environment
anyway, D13).

## D19 - `adele.format` is named `adele.format_version` (2026-11-14)

**Decision.** The version of the descriptor format (D18) is `adele.format_version: 1`. The
server refuses a descriptor without it or with another version. Supersedes the name in D18.

**Why.** Renaud, 2026-11-14: `format` reads as a file format; the field holds a version.

## D20 - The query footer shows only the warnings marked for it (2026-11-14)

**Decision.** A warning in `adele.warnings` is either a string or a mapping
`{text: ..., footer: true}`. `describe` shows every warning. The footer under a query result
shows only the warnings marked `footer: true` (plus units, resolution and freshness, as before).
Not built yet (TODOs.md).

**Why.** The footer printed every warning under every result: 8 lines for weathernext3. An agent
reads `describe` once, but the footer each time; a long footer gets skipped. The dataset owner
decides which warnings matter for every query.

**Rejected.** All warnings in the footer (too long); one line "N warnings: run adele describe"
(the agent would have to act on it, and the warning that matters most is not in front of it).

## D21 - Expected spacing of the window column, checked for gaps (2026-11-14)

**Decision.** A dataset can declare the spacing of its window values (D14) in periods, in the
same shape as `resolution`:

    adele:
      expected_spacing:
        - {from: 2024-01-01, value: PT3H}   # weathernext3: 8 runs per day in 2024-2025
        - {from: 2026-01-01, value: PT1H}   # 24 runs per day from 2026

The server lists each expected value between the first `from` and the last stored value that no
table holds. Each one is a problem: the status is failing, and `describe` shows the count and
the ranges. Values before the first `from` are not checked. Not built yet (TODOs.md).

**Why.** With `revisions: none` (D15), a run that never appears fails the status only while it is
inside the lookback (12 h for weathernext3); then the status clears and the gap goes unnoticed.
A gap in forecast runs is the failure that `stale` doesn't catch: newer runs keep arriving.

**Rejected.** Waiting for `stale` (it sees only that nothing new arrives). Open: a run that the
source never publishes keeps the status failing; how to accept such a gap (a list of known gaps,
or a warning) is decided when it happens.

## D22 - A table may have no time column; each fetch replaces it whole (2026-11-14)

**Decision.** A table has `delivery_start`, or `valid_at` (D17), or no time column. A table
without one (a register of plants, a list of stations) is stored as one file. Each fetch returns
the whole table and the server replaces the stored one: a row that the source no longer delivers
goes. A fetch that returns no row for such a table is an error, and the stored table stays. The
window (D14), the partitions (D16) and `revisions: none` (D15) don't apply to such a table. In
place of a coverage, `adele list` and `describe` show its row count and the time of its last
change. Supersedes "exactly one time field" in D17. Not built yet (TODOs.md).

**Why.** Nobody decided against such tables: the rule of D17 came from the first two datasets,
which are time series, and D14 gave the time column three jobs (which rows a fetch brings, which
file a row goes into, the coverage). In the inventory of the two earlier projects
(docs/datasets-inventory.md), 18 of the 85 tables of sources have no time column, and most series
need one of them to explain their codes: 135 stations with position and altitude don't fit in
`categories`. Renaud, 2026-11-14: "we should definitely find a way to support any dataset that
does not have a time column"; the table mirrors the source (his answer "1 a").

**Rejected.** Rows that are only added or changed, never removed: the table would keep a plant
that left the register, with no mark. With `append-only` (POC 2), the history of a row that goes
can be kept.

## D23 - Nothing passes between two fetches for now; no journal, no SQLite file (2026-11-14)

**Decision.** `fetch(start, end)` gets the window and nothing else. adele keeps no journal of its
requests and no SQLite file per dataset. What a dataset holds (its coverage, the stored values of
the window column) is computed from the Parquet files when needed. A bookmark (a small JSON that
`fetch` gets and returns, kept in `state.json`) is added when the first dataset needs one.

**Why.** Renaud, 2026-11-14: "I'm not sold on using an SQLite per dataset", then "5 ok, fine
then. no sqlite for this". Between nothing and a bookmark, Claude recommended nothing; his answer
was "Use subagents for 1,3,4", which Claude read as an ok for this point (3). Measured the same
day: computing what is stored costs milliseconds (the footers of 120 day files with 201 million
rows: 11-19 ms; `count, min, max` over them: 68-108 ms). A subagent then looked for a dataset
that needs memory among the 83 of docs/datasets-inventory.md: none has an API with a cursor, none
serves only what changed since the last call, and no recorded limit is exceeded at the `every`
that the source needs. An answer of Swissgrid's TSI file is 120 bytes (median of about 2,300
downloads in the poller's log), so asking every minute without an ETag moves 0.17 MB a day.

**Limits.** Three cases will need a bookmark or a conditional request when they come. Swissgrid's
year files, if they are asked more often than once a day: EnergieUebersichtCH is 18 to 26 MB, and
the poller, which asked hourly, got "not modified" for 360 of 469 answers (1.1 GB saved in 20
days; read in its log by the subagent). The "recent" files of MeteoSwiss SMN, if they are asked
more often than once a day: 851 MB per fetch. The Open-Meteo backfill: its budget of calls
belongs to the source, not to one dataset, so a bookmark per dataset can't enforce it. The check
also found three defects of the server that memory would not solve (TODOs.md): a hole older than
the lookback is never fetched again, a backfill doesn't resume, and with `revisions: none` a run
stored in part counts as stored.

**Rejected.** A journal in a SQLite file per dataset (Claude's first recommendation): a second
store that can contradict the Parquet files, against a cost of computing that the measurements
don't show. A bookmark now: no dataset would use it.

## D24 - A query reads only the folders of the tables, and lists decide what is a read (2026-11-14)

**Decision.** Two changes to D10. (1) `allowed_directories` is one folder per table of the catalog
(`<data_dir>/<dataset>/<table>/`), not the data folder. (2) The filter on writes becomes a set of
allow-lists, all read from DuckDB's parser: one statement, of type SELECT or EXPLAIN; in its parse
tree (`json_serialize_sql`) only query nodes that read (SELECT, set operations, recursive CTE), at
any depth; table functions only from a list of 37 (`TABLE_FUNCTIONS` in `engine.py`). A SELECT
that DuckDB can't serialize is refused. For EXPLAIN, the server takes the text after the keyword,
checks it as a SELECT and adds `EXPLAIN` itself. So `EXPLAIN ANALYZE` and an EXPLAIN with options
are refused, and so are the table functions `query`, `query_table` and `histogram`, which
answered before. Built: `server/src/adele_server/engine.py`, 93 new tests.

**Why.** Found on 2026-11-14 with the real engine. Reads: the data folder also holds the query
log (`logs/queries.jsonl`, the SQL of every member), `alerts.log` and a `state.json` per dataset;
`read_json` returned the 36 lines of the log. Writes: the filter of D10 looked only at the type of
the statement. `EXPLAIN ANALYZE COPY ... TO` has the type EXPLAIN and runs the COPY. A COPY in a
CTE of a SELECT has the type SELECT. Three table functions run SQL that they get as data (`query`,
`json_execute_serialized_sql`, `destroy_external_resource`). Each of these added or replaced a
partition of a table (synthetic data: 96 --> 97 rows, then 2). DuckDB 2.0.0 has no setting that
makes a folder read-only. Renaud, 2026-11-14: to "Apply the fix of the readable folders now?" he
answered "Use subagents for 1,3,4", which Claude read as a yes. Claude added the guard on writes
the same day without his answer; he decides whether it stays as it is.

**Limits.** Scalar functions are on no list (814 in duckdb 2.0.0; none was found that writes).
The check relies on `json_serialize_sql` showing every node. A query can still read every file
inside the folder of a table (the temporary files of a merge hold rows of the same table) and
DuckDB's own `.tmp` folder. The layer that doesn't depend on parsing is the operating system: on
the Linux server the query process runs as a user for whom the data folder is read-only
(`deploy/adele-server.service`, a draft that was never tried).

**Rejected.** Moving the logs out of the data folder as the only fix: the state files stay
readable. A list of forbidden words (ANALYZE, COPY): a later DuckDB can add a construct that
writes, and an allow-list refuses what it doesn't hold.

## D25 - A scheduled run starts at the last run that succeeded; a failing stretch is given up after one lookback (2026-11-15)

**Decision.** Four rules for the window of a scheduled run (`fetch --due`, or `fetch <dataset>`
without `--start` and `--end`):

1. The window is [last - lookback, now + horizon), where last is the time of the last scheduled
   run that succeeded (`last_scheduled_at` in `state.json`), and `now` on the first run.
2. A new optional key, `adele.refresh.max_window`: a window longer than it is fetched in pieces
   of that length, oldest first, each one merged before the next starts. Every piece is
   attempted, and the run succeeds only if all of them do.
3. A run that fails keeps last. Once the runs have failed for longer than the lookback
   (`failing_since`), the window is [now - lookback, now + horizon) until a run succeeds, and the
   part that is given up, [last - lookback, now - lookback), is written once to `alerts.log`.
4. A fetch with `--start` or `--end` changes nothing. A backfill sets last to the time at which
   it started, when it reaches the present, starts at or before last - lookback, and has at least
   one window that succeeded. It lists its failed windows.

weathernext3 declares `max_window: PT1H`. Built: `server/src/adele_server/ingest.py`
(`scheduled_window`, `scheduled_fetch`, `backfill`), `catalog.py`, `state.py`, `cli.py`;
`server/tests/test_catch_up.py` (32 tests).

**Why.** The window was always [now - lookback, now + horizon). After a stop longer than the
lookback, the time in between was never fetched again and nothing reported it. A long backfill
is such a stop: it ends at the time at which it was started, and the first scheduled run after
it starts at now - lookback (weathernext3: a lookback of 12 h, a backfill of days). Found by a
subagent on 2026-11-14. Renaud, to "The hole older than the lookback: fix now?": "4 yes. put this
decision also in SPEC.md"; to `max_window`: "3 ok". Rule 3 was added by Claude after the first
build: with rules 1 and 2 alone, a failure that never ends stops a dataset for good. weathernext3
has that case: its `fetch.py` raises for a run without `success` marker from 10 h after its init.
Before, that run left the lookback 2 h later. One lookback of retries is what a failure inside
the usual window got before; it now also holds for the time of a stop. Simulated on a synthetic
dataset: with `max_window: PT1H`, a run that is never written fails 13 hourly runs and only that
run is missing; without the key, nothing is stored during those 13 h and 9 more runs are lost.

**Limits.** A source that fails for longer than the lookback still leaves a hole, as before; the
alert log now names it, and D21 would report it. A source that serves only its latest values
brings nothing for the time of a stop. A usual run of weathernext3 is now 14 pieces; their cost
is not measured, and no real fetch ran with this code yet. An unknown key under `adele.refresh`
is not refused, so a misspelt `max_window` is ignored.

**Rejected.** The last stored value as the start (a source that lags or has stopped would make
every window grow). `last_fetched_at` as the start (each window of a backfill sets it, also one
of 2015). Retrying a failing stretch for ever (stops the dataset). Filling the time of a stop
once, without retry (one network error in a catch-up of 180 pieces leaves a hole).

## D26 - Calendar periods: a date column named after its period, and a time zone per table (2026-11-15)

**Decision.** A table whose rows cover a calendar day, month or year in local time has a date
column in place of `delivery_start`:

- The column is `delivery_date` for a day, `delivery_month` for a month, `delivery_year` for a
  year. All three are of type date. A month and a year are stored as their first day, and the
  server checks that.
- The table declares its zone: `timezone` in its `adele:` block, an IANA name (Europe/Zurich) or
  `UTC`. An abbreviation such as `CET` is refused: DuckDB applies summer time to it.
- Such a table has no `resolution`: the name of the column gives it.
- When the source does not state the zone of its days, the author writes the most likely zone,
  and the description of the column says that it is assumed.
- A fetch keeps a period when it overlaps the window [start, end), not only when its first
  instant falls inside.
- `describe` prints the zone and the expression that joins the table with a table in UTC,
  together with the plain filter that lets DuckDB skip partitions.
- A day of UTC is a fixed duration: such a table keeps `delivery_start` and `P1D`.

With D22, this supersedes "exactly one of `delivery_start` and `valid_at`" in D17. Not built yet
(TODOs.md). A prerequisite: the `adele:` block per table, because `resolution`, `window` and
`partition` are per dataset today.

**Why.** A day of Europe/Zurich lasts 23 to 25 hours and a month has no fixed duration, so
"a start in UTC plus a resolution" is wrong for them: on 2026-03-29, `delivery_start + INTERVAL 1
DAY` joins 96 quarter-hours where the day has 92. Renaud chose the date column on 2026-11-14
("2 c"), over a start with an end and over all three columns. A subagent then tested the details
against the server code, the 9 datasets of docs/datasets-inventory.md with such periods and
duckdb 2.0.0. With one name for the three periods, a join of a table by day with a table by month
returns 12 rows a year instead of 365, without an error; with three names the same join fails.
The catalog refuses `P1M` and `P1Y` on purpose (their length varies), hence no `resolution`. A
table by month with a lookback of 3 days stored 0 rows with the status ok, hence the rule on the
window. Renaud, 2026-11-15: "1 ok" to the three names; on a zone that the source does not state:
"a. write it down, so this is known".

**Limits.** Not covered: a period with its own end (ENTSO-E outages; Swissgrid's reserve
auctions, whose products cover a week, a day or a block of 4 hours) and a state at a date (the
BFE Energie Reporter gives the capacity on the last day of each month). They wait for the first
dataset that needs them. The join needs the zone: a cast without it gives 96 quarter-hours on
every day, without an error, and puts 2,300 of the 35,040 quarter-hours of 2026 on the wrong day.
A DuckDB on a laptop uses the zone of the machine, so a local copy can answer differently from
the server.

**Rejected.** A start and an end (a filter by date then reads the wrong day). All three columns
(Claude's recommendation). One name, `delivery_date`, for the three periods (Claude's first
proposal). A value `unknown` for the zone (`describe` could then print no join).

## D27 - One systemd timer and one service per dataset (2026-11-15)

**Decision.** On the Linux server each dataset has its own pair of units, instances of two
templates: `adele-fetch@<id>.timer` ticks every minute and starts `adele-fetch@<id>.service`,
which runs `adele-server fetch <id> --if-due`. The schedule stays in the descriptor: the timer
only gives the tick. With it:

- `fetch <id> --if-due` exits at once, without output, when the dataset is not due. That path
  reads only the state file and the `every` of that one descriptor.
- A dataset is due when `now` lies in a later period of `every` than its last attempt. The
  periods are counted on the clock, in UTC. A last attempt later than `now` counts as due.
- A new optional key, `adele.refresh.timeout`: the limit of one call of `fetch.py` is the smaller
  of it and the server's `fetch_timeout_s`. An unknown key under `adele.refresh` is an error.
- Each service keeps the six sandbox settings, and reads the secrets of its dataset from
  `/etc/adele/env.d/<id>` (root only). There is no shared file of secrets any more.
- A backfill holds the lock of its dataset from its first window to its final checks.
- One invalid descriptor no longer stops the fetch of the other datasets. `validate` and `serve`
  stay strict.

Built: `deploy/adele-fetch@.service`, `deploy/adele-fetch@.timer` (drafts, not tried on a
server), `server/src/adele_server/` (`cli.py`, `state.py`, `catalog.py`, `ingest.py`),
`server/tests/test_fetch_command.py`. On the Mac, `fetch --due` from cron stays possible.

**Why.** Swissgrid's 5-minute file keeps a value for 15 minutes, and a fetch of weathernext3
lasts minutes. With one timer and one service for all datasets, a prototype on the Mac fetched
the dataset due every minute in 4 of 14 minutes (longest gap 360 s): systemd does not start a
unit again while it runs, and one run fetched the datasets one after the other. Renaud,
2026-11-14: "I insist on sandbox settings", which rules out a plain cron line; 2026-11-15: "3 B"
to one timer per dataset. A subagent compared the candidates with prototypes (each fetched in 14
of 14 minutes, about 0.7 s after the tick, no double fetch), and the claims about systemd were
tested in a container (`deploy/scheduling-poc/`, 27 checks passed): a unit that runs is not
started twice, the sandbox settings hold for children and grandchildren, a file of secrets that
only root reads reaches the unit, and the unit can't read the file. The rule on periods: with
"time since the last attempt", an attempt stamped 12:00:01 made the tick of 12:01:00 "not due".
The cost of a tick that fetches nothing went from 0.36 s to 0.04 s of CPU (measured, one
dataset). The lock: with a tick every minute, a scheduled run would have started between two
windows of a long backfill; the next window then failed on the lock and ended the backfill.

**Limits.** Nothing ran on the server. Root runs one command per dataset (`systemctl enable --now
adele-fetch@<id>.timer`). All timers fire in the same second. A credential that is a file (the
Google credentials) stays readable by every fetch.

**Rejected.** A scheduler that stays running (best numbers in the prototype, but a restart or a
crash stops every fetch in progress: tested, and `KillMode=mixed` does not wait for them; one
journal for all datasets). A tick that starts one unit per due dataset (needs a polkit rule, or
a line that runs as root). Two lanes, fast and slow (the slow lane lost 11 of 14 ticks in the
prototype). cron with `systemd-run` (the sandbox settings would sit in a cron line).

## D28 - `EXPLAIN ANALYZE` of a checked SELECT is allowed (2026-11-15)

**Decision.** A query may be `EXPLAIN ANALYZE <select>`, when the SELECT passes the checks of
D24. The server takes the text after the two words, checks it, and adds `EXPLAIN ANALYZE`
itself. EXPLAIN with options in parentheses stays refused, and so does the spelling `ANALYSE`.
This changes one sentence of D24. Built: `server/src/adele_server/engine.py`.

**Why.** D24 refused `EXPLAIN ANALYZE` because it runs the statement that follows, a COPY
included. Once that statement is a SELECT that only reads, running it is what every query does.
It gives agents the run times of their own queries back. Renaud, 2026-11-15: "2 b", among (a)
the guard as built, (b) with `EXPLAIN ANALYZE` back, (c) a short list of forbidden functions in
place of the list of allowed ones.

**Rejected.** (c): a function that a later DuckDB adds, and that runs SQL from a string, would
pass unchecked.

## D29 - A query is one SELECT: no EXPLAIN (2026-11-15)

**Decision.** The server runs one statement of type SELECT and nothing else. `EXPLAIN` and
`EXPLAIN ANALYZE` are refused, like every other statement. Supersedes D28, and the sentence on
EXPLAIN in D24. Built: `server/src/adele_server/engine.py` (the function `explained` and the
branch for EXPLAIN are removed), `server/tests/test_engine.py`.

**Why.** Renaud, 2026-11-15, an hour after D28: "if we could disallow all `explain` or `explain
analyze`, that would be good enough", then "EXPLAIN: disallow, then". The handling of EXPLAIN was
the most delicate part of the guard against writes: DuckDB gives no parse tree for an EXPLAIN, so
it was the one place where the server took a query apart with the tokenizer and put it together
again. Without it the guard has two parts, the check of the parse tree and the list of table
functions. Nobody used EXPLAIN: 0 of the 36 queries of the real log, and neither the skill nor
the client mentions it.

**Limits.** An agent can't see the plan or the run times of a query. A query that is too slow
gets the message of the time limit, which says to aggregate or to narrow the filter.

## D30 - Revision policy `append-only`: every version, `fetched_at`, two views, `as_of` (2026-11-15)

**Decision.** `revisions: append-only` keeps every version of a row (WP3).

- A version is stored when its key is new, or when a column outside the key differs from the
  latest stored version of that key: compared exactly, a null equal to a null. A fetch that
  brings the same values stores nothing.
- `fetched_at` is the time at which `fetch.py` returned the rows, in UTC with microseconds, the
  same for every table of that call. A run in pieces and a backfill call `fetch.py` once per
  window, so they have one stamp per window. The server adds the column; a descriptor can't
  declare a field of that name. In the files, the key is the primary key plus `fetched_at`.
- A merge whose stamp is not later than every version stored in a partition that it writes (a
  clock that was set back) fails and writes nothing.
- Storage (WP3, design point 4, layout c): one set of files per table, with every version. Each
  row also carries `superseded_at`: the `fetched_at` of the next version of its key, null on the
  latest. The merge fills it in on the version that a new one replaces (it rewrites the whole
  partition anyway, D9); nothing else in a stored row ever changes. The server adds the column,
  and a descriptor can't declare a field of that name either. The checks after a fetch verify
  that each `superseded_at` is the `fetched_at` of the next version.
- `<id>.<table>` is the latest version of each row (`superseded_at IS NULL`), with the declared
  columns only, so a query written for `overwrite` works unchanged. `<id>.<table>_versions`
  holds every version with `fetched_at` and `superseded_at`. A table can't be named
  `<x>_versions` next to a table `<x>`.
- `as_of` (a field of `POST /query`, `adele query --as-of`): the latest view gives the version
  that was the latest at that time (`fetched_at <= as_of AND (superseded_at IS NULL OR
  superseded_at > as_of)`). The versions view keeps the versions fetched at or before it, and
  shows a `superseded_at` later than `as_of` as null, as adele held it then. A query with
  `as_of` that reads a dataset that is not `append-only`, or reads no dataset, is refused.
- `versions_since` (in `state.json`): the time at which `last_scheduled_at` is first set (a
  scheduled run that succeeded, or the end of a backfill that reached the present), written
  once. An `as_of` before it, or before it exists, is refused. `describe` shows it, and so does
  the footer of a query with `as_of` or on a `_versions` view.
- A row that the source no longer sends is kept, as with `overwrite`.
- The files of a table must match the policy (`fetched_at` and `superseded_at` present exactly
  when `append-only`): a fetch and the checks fail otherwise. A view that can't be created
  fails only the queries that read it, not the whole engine.
- The checks run on every stored version (key with `fetched_at`); the published figures and
  the examples run on the latest view.

Built: `server/src/adele_server/` (catalog, storage, ingest, engine, app, checks, render,
state), the client (`--as-of`), `skills/adele`, `skills/add-dataset`,
`server/tests/test_versions.py`.

**Why.** Eight datasets wait for versions (WP3). Renaud accepted design points 1, 2, 3 and 5 of
`docs/work-packages/WP3-versions.md` on 2026-11-15, then, after a review by Fable: "a ok, b ok,
c refuse, try to keep it as simple as possible for now, d yes, not in WP3, and probably not
anytime soon. we first need a V1 running and we'll see then, e defer this usecase to later".
Only changes (point 1): an hourly fetch with a lookback of 3 days would otherwise store each
value 72 times. The stamp after `fetch.py` (a): the start of the run is earlier than the moment
adele had a value, so an `as_of` could see a value that the source published during the run.
Two views (point 3): `as_of` is one time for the whole query; "the forecast as known the day
before delivery" needs a time per row. `versions_since` (point 5, b): rows that were backfilled
all carry the time of the backfill, so an earlier `as_of` would answer about nothing that the
source had published. Layout c (point 4, Renaud on 2026-11-15: "ok, then c is fine"): on a
synthetic table of 22.4 million keys and 1.4 versions per key, a query of one month of all
zones on the latest view takes 1.35 times as long as on the same table without versions (a:
2.9 times), an aggregate over the whole table 2 times (a: 18). Measured with one stamp per
hourly fetch, `fetched_at` takes 0.4 bytes per row, `superseded_at` less (most rows hold a
null). The details are in `docs/work-packages/WP3-versions.md`.

**Limits.**

- `fetched_at` is when adele got a value, not when the source published it: a value may look
  later than it was, never earlier.
- A change of `fetch.py` (a unit) stores a new version of every row in the lookback; a new
  column can't be merged with the stored files. Both are out of WP3 (Renaud, d).
- A withdrawal doesn't show: `as_of` can't tell that the source removed a row (TODOs.md, e).
- A query that reads the files with `read_parquet` bypasses the views and `as_of`.
- A stored dataset can't change its policy.

**Rejected.** A version for every fetched row (1b). A descriptor field that leaves a column out
of the comparison (d: until a dataset needs it). `as_of` over datasets without versions with a
warning in the footer (c: refused instead, simpler). Storage layout a (every version, the
latest picked by a window function at each query): more than 2 times slower on a query
filtered on `delivery_start`, the criterion of WP3. Layout b (the latest values in their own
files, the versions next to them): 2.6 times the disk of a table without versions, and two
writes per fetch that must agree.

## D31 - An example can name a published figure; at most five examples (2026-11-15)

**Decision.** An entry of `adele.examples` is either a question with its SQL (and `verified_at`
once a person has confirmed the result), or `check: <name>`, the name of a check of
`checks.yaml`. For the second, `describe` prints the check's question and SQL, and the published
figure with its source (`published_figure: 513 (RTE, ...)`); when the check fails, the line says
that the data doesn't reproduce the figure now. Such an example isn't run a second time: its
check runs after each fetch. A dataset has at most five examples, and `describe` prints them
all (it printed the first three). `entsoe_day_ahead_prices` has its example plus four checks,
one per trap: a mean weighted by duration across 2025-10-01 (`de_2025_mean`), negative hours as
a sum of durations (`de_2024_negative_hours`), RTE's hours of quarter-hours
(`fr_2025_negative_hours_hourly_mean`), days cut in Europe/Zurich
(`ch_2022_mean_of_daily_means`). Built: `server/src/adele_server/catalog.py`, `checks.py`,
`render.py`, `server/tests/test_published_checks.py`. Numbered D31 because the branch `wp3`
holds D30.

**Why.** Renaud, 2026-11-15: "option b, have the one example plus 4 from checks.yaml". The 82
checks use 7 kinds of query, and the single example of the card showed none of the traps that
the warnings name: its plain `avg(price)` is right for one local day, and wrong when an agent
reuses it over a period that spans the change of resolution. An example taken from a check
keeps its SQL in one place, is tested against a figure published by others after each fetch,
and gives the agent a known answer. This partly reverses D12, which refused `expected` and
`source` on examples for the size of the card: with five examples at most, the card grows by
four lines.

**Rejected.** (a) Copying checks into `adele.examples`: the same SQL in two files. (c) A
command that returns more examples on request (`adele examples <id> --search ...`): agents
follow the steps of the skill and seldom make optional calls, and for this dataset it would
return near-copies of the same seven queries. To reconsider if a run of the questions of `qa/`
shows an agent missing a trap that a check would have taught.

## D32 - The shapes of tables: an `adele:` block per table, format version 2 (2026-11-15)

**Decision.** D22 and D26 are built (WP2).

- A table's `adele:` block holds `resolution`, `partition` and `timezone`; any other key is
  refused. The package-level `resolution` and `partition` are the default of the tables that
  set none, and the package-level `resolution` applies only to tables with `delivery_start`.
  `window` stays per dataset; without it, each table's window is its own time field, which must
  be in its primary key.
- These shapes (a table block, a date column, a table without a time column) need
  `adele.format_version: 2`. A descriptor of version 1 loads as before.
- A zone is `UTC` or a name with a `/` that DuckDB knows; a `timezone` at package level is
  refused. A fetch keeps a calendar period that overlaps the window, its start and end taken
  at midnight in the zone of the table. A month or a year not on its first day fails the fetch
  and is counted by the checks; timestamps returned for a date column are refused, not
  converted.
- A table without a time column is stored as `<table>/table.parquet`, written only when it
  changed, so its time of change is that of the file. In a fetch of several windows, the answer
  of the last window is the table. It is left out of the gaps of `revisions: none`, and can't
  be in an `append-only` dataset yet. `revisions: none` needs one window column of type
  datetime in every table that has a time column.
- No partition `year`. `repartition` leaves a table without a time column as it is. The merged
  descriptor keeps `resolution_periods` on every table, empty when there is none.

Built: `server/src/adele_server/` (catalog, ingest, storage, checks, render, cli),
`server/tests/test_table_shapes.py`, `skills/adele`, `skills/add-dataset`. The 18 choices and
their reasons: `docs/work-packages/WP2-table-shapes.md`.

**Why.** D22 and D26 left these details open; Claude chose them during the build, and Renaud
accepted all 18 on 2026-11-15. Version 2: the server runs code that reads only version 1,
which refuses such a descriptor instead of loading a table block and ignoring it (a resolution
lost without an error). The defaults at package level keep the three descriptors valid without
a change. The time of change from the file: nothing passes between two fetches (D23). A table
without a time column in an `append-only` dataset needs a mark for a withdrawn version, which
D30 left out (`TODOs.md`, V2).

**Rejected.** `window` per table (one call of `fetch()` per dataset). A field in `state.json`
for the time of change of a table (D23). Converting timestamps returned for a date column:
00:00 UTC and local midnight give different dates.

## D33 - Raw answers kept for files that overwrite themselves; Swissgrid's three balance files (2026-11-15)

**Decision.** WP4, points 1 to 8 of `docs/work-packages/WP4-files-overwritten-or-revised.md`.

- `adele.raw: keep` (the only value): `fetch.py` defines `download(start, end)`, which yields
  each answer as `{name, url, body}`, and `parse(answers)`, which returns the tables. The runner
  writes each answer to the work folder as soon as it is yielded, before anything parses it; the
  server moves it into the archive also when the parse, the time limit or the merge fails. A
  failure to keep an answer fails the fetch. `validate` refuses the key with a `fetch()`, and
  `download` and `parse` without the key and without `fetch()`.
- The archive: `<data_dir>/<id>/_raw/<YYYY-MM-DD>/<received_at>_<name>.gz`, one file per kept
  answer, and a `manifest.csv` per day (received_at, name, file, url, bytes, sha256). A table
  name can't start with `_`, so a query can't read it (D24). An answer equal to the last kept
  answer of its name is not kept again. Kept for ever. No ETag and no bookmark (D23 holds).
- G6 needs no code: a lookback that covers the files, P800D for the year files. A fetch keeps
  the rows of its window, and `merge_versions` writes only the partitions with a new version.
- `adele-server import <id> <folder>`: answers kept by another program (the Swissgrid poller's
  layout) or an archive of adele, parsed in time order, each group received at the same time
  merged as a version stamped with its time of reception, with the window that a scheduled run
  at that time would have had. Only for an `append-only` dataset that keeps raw answers, before
  the first scheduled run, and into a dataset without versions fetched by adele (or one whose
  versions all come from an import). A group whose parse fails is kept in the archive, listed,
  and not merged; the others go on. `imported` in `state.json` (first and last time) is written
  before each group is merged; a second run merges again the group of the newest stored
  version, whose partitions a hard stop may have written in part (`merge_versions(resume=True)`
  leaves a partition that holds that version). `versions_since` becomes the time of the first
  imported answer. This extends D30, where `fetched_at` is the time at which `fetch.py`
  returned.
- Three datasets, `append-only`: `swissgrid_tsi` (5-minute TSI, raw kept, every PT1M,
  lookback PT1H, timeout PT50S), `swissgrid_balance_daily` (the last 24 h, raw kept, every
  PT5M, lookback P2D), `swissgrid_balance` (the year files since Nov 2024, no raw answers,
  every PT6H, lookback P800D). The hand-over from the poller is file by file, after 7 days side
  by side, from the end of WP1 on.

Built: `server/src/adele_server/raw.py`, `catalog.py`, `ingest.py` (runner modes, the archive,
`import_answers`), `storage.py` (`resume`), `cli.py`, `render.py` (`raw_answers`, `imported` in
`describe`);
`server/tests/test_raw.py`, `server/tests/test_swissgrid_fetch.py`; `datasets/swissgrid_*`;
`skills/add-dataset`. Numbered D33 because the branch `wp2` holds D32.

**Why.** Renaud, 2026-11-15: "all points 1-8 ok", to the eight recommendations of the WP4 doc.
G4 exists for one case: the parser fails or is wrong after the source has replaced the file, so
the answer must be kept before the parse, and a split `fetch.py` is the shape in which the
server can be sure of that and parse old answers again. The Swissgrid poller's archive (20 days,
copy of 2026-10-17) gave the sizes (0.16 GB a year for the TSI and daily answers), the A --> B
--> A answers (306 of 2,158 for TSI), the revisions of the daily file (34 of 2,029 quarter-hours)
and the agreement of the year and daily files (1 of 1,972 quarter-hours differs). The import
was tried on that copy: 2,158 TSI answers in 24 s, 1,795 daily answers in 34 s, the 34
revisions found again. The year files parsed by `fetch.py` equal SED's table on all 69,696
common quarter-hours, every column.

**Limits.** Nothing ran on the server. The prices are converted from ct/kWh to EUR/MWh at
ingestion, and the 5-minute stamps are read as starts of intervals: both to confirm before the
first fetches on the server (stored versions can't be converted, answer d of WP3). A dataset
whose rows are not near the time of reception can't be imported (the window of a scheduled
run). The checks still run after each fetch, 1,440 times a day for TSI: measured 10 ms each on
the Mac, left as is.

**Rejected.** The server giving `fetch.py` a folder to write answers to (nothing checks that
they are the bytes received). The server downloading the files itself (the URL lookup of the
poller would move into the server). A Parquet table of answers (the 30 MB answers of `afrr_1s`
later). Skipping an answer equal to any answer of the last 24 h (hides that the source served an
older file). `lookback: all` (a key and code for the files with the whole history, WP6). The
year file in the table of the daily file (one refresh per dataset). Keeping the poller as the
downloader. Importing the poller's answers as a backfill (loses the first published values).

## D34 - A check can read another dataset; the server removes the secrets from what fetch.py prints (2026-11-16)

**Decision.**

- A check of `checks.yaml` can read the tables of other datasets of the catalog: its SQL names
  them (`<dataset>.<table>`), as any query does. No new key. The check fails, and its dataset
  turns `failing`, when the other dataset is missing from the catalog or holds other values. A
  comment in `checks.yaml` names the other dataset above such checks.
- The server replaces the values of the secrets that the descriptor declares (`adele.secrets`),
  as they are and URL-encoded, by `***<NAME>***` in what `fetch.py` prints, before the text goes
  to the error of the fetch (`state.json`, `alerts.log`, the console) or to the log
  (`ingest.redact`). Only values of 8 characters or more: a shorter value is a setting, not a
  credential (the tests pass flags such as `env` through `adele.secrets`), and replacing it
  would garble the text.

First use: 14 checks of `entsoe_wind_solar_forecast` join `entsoe_generation.generation` (the
errors of the Swiss day-ahead forecasts and the completeness of 2017, from Zsiborács et al. 2022
and 2023 and Kazmi & Tao 2022). Built: `server/src/adele_server/ingest.py` (`redact`),
`server/tests/test_window_and_runner.py`, `datasets/entsoe_wind_solar_forecast/checks.yaml`.
Numbered D34 because `main` holds D33 (WP4).

**Why.** Renaud, 2026-11-16, to the questions of the WP5.3 report: "good idea" (checks across
datasets) and "fine" (the redaction in the server). Most published figures about a forecast are
its errors, which need the actual values; without such checks they stay in the notes of `qa/`
and nothing runs them again. The engine already runs each check against the whole catalog
(`engine.run`): no code. The redaction: requests writes the URL of a failed request in its
error, and the ENTSO-E token is a parameter of the URL. On 2026-11-15 an answer 599 printed the
token on the console of a backfill. `datasets/entsoe_load/fetch.py` and the prices' `fetch.py`
let such errors through; one fix in the server covers every dataset.

**Limits.** The status of a dataset depends on another's: when `entsoe_generation` is revised
or fails, the checks of the forecast can fail too, and the other dataset's own checks tell which
of the two moved. The checks run after a fetch of their own dataset only, so a change of the
other dataset shows at the next fetch of this one (every hour for the CH forecast). WP5.3 lands
after WP5.2, else `entsoe_wind_solar_forecast` is `failing` in `main` until `entsoe_generation`
is there. The redaction covers only the declared secrets, and only the text that `fetch.py`
prints; a secret written to a file by `fetch.py` (an answer kept with its URL, D33) is not
covered.

**Rejected.** Skipping a check whose other dataset is missing: a misspelt dataset name would
skip the check without a word. A key in `checks.yaml` that lists the other datasets: the SQL
names them already, and nothing would read the key. Redacting in each `fetch.py` only (done in
the two A69 datasets, `_redact`): the next dataset would forget it.

## D35 - Access from outside: HTTPS with the root certificate in the client, limits on all queries together, 1,000 rows (2026-11-23)

**Decision.**

- HTTPS on port 8443 through Caddy with its own authority (`tls internal`, chosen 2026-11-15). The
  root certificate, which is public, is a file of the client package (`adele-ca.pem`). The client
  trusts it beside the authorities of the system, for its own calls only. This replaces the
  setting `ADELE_CA_FILE` of the WP1 doc.
- The client refuses `http://` except for this machine, and follows no redirect.
- At most 2 queries of agents run at once (`max_concurrent`). The others wait, 60 s at most
  (`max_wait_s`), then get a 503 "the server is busy".
- Per query: 1 GB of memory (was 2 GB), 2 GB of temporary files (was 90 % of the free disk),
  1,000 rows (was 100). `adele-server.service`: `MemoryMax=3G`, no swap.
- The checks after a fetch have their own limits (`[checks]`: 2 GB, no cap on temporary files, as
  before).
- A key opens every dataset.

Built: `server/src/adele_server/{config,engine,app,ingest}.py`, `client/src/adele/_api.py`,
`server/tests/test_access.py`, `deploy/access.sh`, `deploy/add-key.sh`, `deploy/adele-caddy.service`,
`deploy/Caddyfile`, `client/README.md`.

**Why.** Renaud, 2026-11-23: a friend must be able to use the server with a URL and a key; "b2",
answers and not whole series, the limit on rows "up", all datasets. With `ADELE_CA_FILE` the friend
would need a third thing, and a person who has trouble with it turns the check off. Limits: each
query has its own DuckDB, so a limit per query doesn't limit their sum. Measured on the Mac: 3
heavy queries at 2 GB took the process to 5.8 GB; 2 at 1 GB to 2.5 GB, the same over 4 rounds. The
server has 7.9 GB, shared. 1,000 rows is a month of hourly values; a row of prices is about 35
characters, so a full result is about 35 KB. `max_temp_directory_size` is set with `SET`: duckdb
2.0.0 shows the value given to `connect()` as the current setting and doesn't apply it (measured: 1.7 GB
written with a cap of 200 MB).

**Limits.** Caddy itself was not run before the deployment: `access.sh` checks it on the server.
The caps can be reached together: 3 GB here and 4.5 GB for the fetches leave little of 7.9 GB for
the other services (swap: 4 GB); the kernel then kills a fetch first, then the query server.
Queries that wait hold a thread of the web server (40): 40 at once would also block `list`. There
is no limit on requests per key. If the authority's key is lost, every client must be updated.

**Rejected.** `ADELE_CA_FILE` (above). Let's Encrypt through DNS: a token on the server that can
change the DNS of the domain. The Ubuntu package of Caddy: it starts a service on port 80.
Refusing a query at once when 2 run: agents send queries in parallel, and a short wait is cheaper
than a retry. One memory limit for agents and checks: a heavy check would turn its dataset
`failing`.

## D36 - Without a key, the server says only that it is up (2026-11-23)

**Decision.**

- `GET /health` without a key answers `{"ok": true}`. With a key it adds the id and the status of each
  dataset, as before. A wrong key gets 401.
- The server has no `/openapi.json`.

Built: `server/src/adele_server/app.py`, `server/tests/test_access.py`.

**Why.** Renaud, 2026-11-23: port 8443 is open to the internet since that day (D35), and the two
addresses answered without a key. The scripts of `deploy/` only need to know that the server is up.

**Limits.** The user `claude` on the server has no key, so agents no longer read the statuses there;
the changes of status are in the journal of each fetch unit (`ALERT`).

**Rejected.** All of `/health` for callers on the machine itself: Caddy calls from there too, so the
server would have to trust a header to tell them apart.

## D37 - The facts of a table are computed per partition file (2026-11-23)

**Decision.** Rows, coverage and resolution periods (`list`, `describe`, the footer of a query) are
computed per partition file, kept in memory until that file changes, and joined per table. One
computation at a time; the connections of `render.py` have 500 MB of memory and 1 GB of temporary
files. Nothing is stored on disk.

Built: `server/src/adele_server/{storage,render}.py`, `server/tests/test_facts.py`.

**Why.** Renaud, 2026-11-23: "c". The limits of D35 covered only the queries of agents. On the server the
first `list` took 21.9 s and 2.6 GB, close to the cap of 3 GB: a second one at the same time, or a heavy
query, could have the server killed. It came back after a restart and after each hourly fetch of
`entsoe_wind_solar_forecast_neighbours` (22.6 million rows, sorted whole for its resolution periods).
Measured on the Mac with that table: 3,082 MB and 3.4 s before, 253 MB and 4.4 s now for the first
`list`; about 0.05 s for a file that a fetch changed. The text of every list, card, descriptor and
footer is the same on the 14 data folders of the Mac.

**Limits.** The first `list` after a restart reads every file. The join of the periods is exact when
the files don't overlap in time: so it is for every table with a `resolution` column today (each is
split by `delivery_start`). In a table split by another column, rows of one series that overlap in
time would give other periods than before; that is an error of the data.

**Rejected.** The limits of `query` for the whole table (a): 7.5 s and 1.2 GB for each computation, still
each hour. A `facts.json` per dataset, written by the fetch (b): a second copy of what the data says,
which can disagree with it.

## D38 - A gap doesn't end a resolution period; the footer groups the series (2026-11-23)

**Decision.**

- A resolution period goes on over missing intervals. The card and `datapackage.json` give its
  number of gaps and the longest one. A row that starts before the previous one ended (an overlap)
  still starts a new period.
- The footer of a query gives the resolution once if all series share it, else per group of series
  with the same resolutions: at most 6 groups, 3 names per group and 4 changes per series.

Built: `server/src/adele_server/render.py`, `server/tests/{test_render,test_facts}.py`.

**Why.** Renaud, 2026-11-23: "fix it". Each gap started a new period, and the footer printed every
period of every series: 603,268 characters after each query on `entsoe_activated_balancing_prices`
(20,064 periods; its prices exist only when a reserve is activated), 146,495 on
`entsoe_wind_solar_forecast_neighbours`; the cards were 2 to 3 times longer. Without the gaps these
are 8 and 168 periods, in 1 and 5 groups. After: the longest footer on the Mac's data has 3,116 characters
(mostly warnings), the longest of the two cards 34,212.

**Limits.** Only the longest gap has dates; the others are a query away. The card still has one line
per period and series (168 for the neighbours). A gap between two resolutions is not counted; its
dates show it.

**Rejected.** No gaps at all on the card: their number tells an agent that rows are missing before it
averages. The periods cut at gaps in `datapackage.json` only: 1.4 MB that nobody reads.

## D39 - A recorder beside adele for a source without history; the OGN feed (2026-12-29)

**Decision.**

- A source that only streams and keeps no history gets a recorder: a service of its own that writes
  closed files, one set per UTC hour. Its dataset reads these files with `fetch(start, end)`, like any
  other source. adele itself does not stream.
- The first one is `ogn_aprs_ch`: the FLARM and FANET positions of the Open Glider Network over
  Switzerland and 50 km around it, with the messages of the ground stations. The recorder is
  `datasets/ogn_aprs_ch/recorder.py`, in the folder of the dataset, because `fetch.py` depends on its
  format (and D18: one repository per dataset later).
- The window column is `received_hour`, the hour of arrival, and the key is (`received_hour`, `seq`),
  `seq` being the line's place in its file. With `revisions: none`, each closed hour is read once.
- One row per reception, not per position. A third table, `recording`, has one row per hour, with the
  seconds of connection.
- Rows that can't be true are kept and marked in the column `suspect`.
- `fetch.py` fails when no hour with a connection was closed in the last 3 hours.
- Before anything is written: positions with the no-tracking or stealth flag and devices that OGN's
  database marks as not tracked are dropped; the address becomes a code from a random key, new
  every UTC day, kept in memory only (`/run`).
- The recorder stops below 5 GB of free disk. Its user reaches only DNS, port 14580 and port 443 (a
  table of nft for its uid).

Built: `datasets/ogn_aprs_ch/`, `deploy/adele-ogn.{service,nft}`, `deploy/ogn-recorder.sh`,
`deploy/ogn-backup.sh`, `server/tests/test_ogn_{recorder,fetch}.py`.

**Why.** Renaud, 2026-11-30: keep every FLARM and FANET position from now on, so that thermals can be
derived per region and hour; 2026-12-29: "let's start recording", the recorder and the dataset
together, the disk and the access to old positions decided later. Measured on 30 minutes of the
feed (2026-11-30): 4,400 lines a minute, 57 % of them ADS-B; a position reaches up to 12 stations,
and even (device, time, station) is not unique, hence `seq`; a line can arrive 2.7 h late, so the
window can't be the time of the position. A window on `valid_at` would also have made adele ask for
every gap between two seconds (D15). `expected_spacing` (D21) is not built, so a stopped recorder
would have left the status ok: hence the check in `fetch.py`. Measured on 2026-12-29: 24
simulated summer hours (3 M lines, 5,000 devices) peak at 32 MB and run at 104,000 lines a second on
the Mac; 10 minutes of the real feed peak at 70 MB, from the download of the device database.

**Limits.** An outage of the recorder is lost for good. A crash loses up to 30 s. After a reboot of the
server, a device gets a second code for the rest of that day. A code has 6 hex digits: at 3,000 devices
a day, two of them share one about every four days. A summer does not fit on the server's disk (about
35 GB for an average of 300 aircraft at once, an assumption; 12 GB were free on 2026-12-29). OGN asks
not to redistribute its data after 24 hours, and a key of adele opens every dataset (D35): open
(TODOs.md). Whether FLARM's licence reaches someone who reads OGN's feed is open too.

**Rejected.** `fetch.py` that listens to the feed for some minutes (loses the rest of the hour). Raw
answers (`adele.raw: keep`, D33): they are answers to a question, and there is none here. One row per
position, with the list of stations (36 % fewer rows, but the signal per station is lost). ADS-B
(airliners, and gliders rarely have it). A list of allowed addresses in the unit (`IPAddressAllow=`):
OGN's servers change theirs.
