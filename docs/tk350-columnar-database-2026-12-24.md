# Moving the graph index to DuckDB or ClickHouse: size, speed, safety (2026-12-24)

> **ACTIVE-PLAN.** Row: `TK-350`. Before it: `docs/graph-columnar-2026-12-24.md`, `docs/roaring-build-plan-2026-12-23.md`.
> Prototype `benchmarks/columnar_db_probe.py`, test `tests/test_tk350_columnar_db.py`; raw logs and one-off scripts
> `docs/evidence/tk350-columnar-database-2026-12-24/`. Nothing in `src/` changed. Labels: RUN, READ, REASONED.

## 1. Answer

**No, do not move. The size claim is true. The speed-up is real too, but it does not come from the columnar database.**

- **Is it really so much smaller? Yes** (RUN). Against today's edge rows and their indexes on SQLite, DuckDB is 12 to 15 times smaller
  and ClickHouse 76 to 101 times.
- **Is it not much slower? Only if every write is rewritten as set-based SQL**: a few hundred statements over whole sets, instead of
  up to 616,079 about one person each. Then DuckDB and ClickHouse beat today's code by far on the slow writes. **The same SQL on plain
  SQLite rows beats them both** (RUN): a team join takes 0.07 s of CPU on SQLite, 0.31 s on DuckDB, 0.66 s on ClickHouse. PostgreSQL is level with DuckDB.
- **What a move costs is safety.** Today the grant and the index change in one transaction. With the index in another database there is
  a time when a revoked person is still allowed. DuckDB lets one process open the file; ClickHouse replicas answered with old rows and
  no error.
- **The number that decides it: 0.07 s against 0.31 s.** What is slow today is asking per person, and that can be fixed on SQLite and
  PostgreSQL. What is left for a columnar database is disk, and the roaring engine stores no pairs at all.

## 2. Today, DuckDB, ClickHouse

Jira world, 1,000 people, 1,000 issues, 3,642,500 pairs, unless a line says otherwise. "New SQL" is the prototype's set-based form.
Times are **CPU seconds, median** (5 runs for writes, 7 for reads); wall times and spreads are in the evidence folder.

| | today, SQLite | today, PostgreSQL | new SQL, SQLite | new SQL, PostgreSQL | DuckDB 2.0.1 | ClickHouse 26.12 |
|---|---|---|---|---|---|---|
| bytes per pair, both directions, no names | 62.8 | 122.8 | 28.1 | 184 | **4.4** | **0.77** |
| at 4.5 billion pairs (REASONED) | 283 GB | 553 GB | 127 GB | 828 GB | 20 to 23 GB | 3 to 4 GB |
| file after loading (names included) | 535.7 MB (a) | 1,004.6 MB (a) | 103.9 MB | 672.7 MB | 18.9 MB | 2.9 MB |
| before, after 200 small writes, compacted | not run | not run | 109.3, 118.1, 112.2 | 680, 741, 726 | 22.6, 36.7, 20.5 | 2.9, 3.4, 3.4 |
| one check | 0.0020 | 0.0042 | 0.0001 | 0.0006 | 0.0051 | 0.015 |
| 100 checks in one call | 0.14 | 0.43 | 0.006 | 0.022 | 0.045 | 0.033 |
| 1,000 checks in one call | 1.87 | 3.50 | 0.36 | 0.67 | 0.15 | 0.16 |
| what can X see | 0.008 | 0.019 | 0.008 | 0.010 | 0.009 | 0.033 |
| who can see Y | 0.003 | 0.013 | 0.001 | 0.0004 | 0.005 | 0.023 |
| new issue | 16.3 (b) | 22.5 (b) | 0.13 | 0.32 | 0.34 | 0.79 |
| person joins a team | 61.3 (b) | 95.0 (b) | 0.07 | 0.45 | 0.31 | 0.66 |
| person leaves a team | 0.011 (b) | 0.007 (b) | 0.001 | 0.011 | 0.020 | 0.039 |
| security level changed | 2.5 (b) | 4.2 (b) | 0.05 | 0.13 | 0.23 | 0.47 |
| bytes written, new issue (now, and at the next merge) | 67.8 MB (b) | 3.3 MB (b) | 10.8 MB | 1.9 MB | 0.2 and 0.5 MB | 0.3 and 3.2 MB |

(a) The whole database, with the change log the index keeps and never prunes. (b) The smaller world (300 issues, 1,146,632 pairs), which
flatters today's code; once only, except SQLite's level change (5 runs): one team join took 190 s of wall time on SQLite, 120 s on PostgreSQL.

- **How to read the times.** Other agents kept the machine at a load of 4 to 15. Only differences of 3 times or more count. Measured
  minutes apart, not in turn, and the reads on a busier machine than the writes.
- **The widest team join** in an open Jira world of 200 issues (RUN): today 616,079 statements, 246 s CPU, 536 s wall; new SQL on SQLite
  238 statements, 0.047 s CPU, 0.14 s wall; on DuckDB 0.73 s CPU. All 2,098,172 facts equal afterwards.
- **Why DuckDB loses on writes:** about 160 to 260 statements per write, each with a fixed start-up price (REASONED). One big batch would suit it better.
- **First question after reopening the file**, 300 issues (RUN): DuckDB 0.037 s for a check, 0.003 s once warm.
- **Checks are not constant-cost in a columnar database**: it scans a block and sums the changes in it. DuckDB's went from 0.003 s to 0.005 s
  CPU between 1.1 and 3.6 million pairs, under 3 times, so not a proven trend (RUN).
- **PostgreSQL's 184 bytes** are the prototype's wide row, not a floor. `TK-350`'s own row work is the place for a slim one.
- **Three sizes agree** (RUN, bytes per pair at 1.1, 3.6 and 5.7 million pairs): DuckDB 5.0, 4.4, 4.3; ClickHouse 0.81, 0.77, 0.63.
  The 4.5 billion figure stretches them about 800 times. Names add about 2.2 GB in rows (REASONED).

## 3. Are the prototype's answers right?

It keeps path counts, both directions, and `and` / `but not` (excluded people and stars too), all in one table.

- RUN, every stored fact against the shipped index after random histories: SQLite 12 histories, DuckDB 4, PostgreSQL 3, ClickHouse 3;
  Jira worlds up to 4,609,400 facts. **0 differ.** The test also compares it with the oracle, and four planted bugs each turn it red.
- **Not evaluated, refused by the prototype:** relations that recurse through `but not` (Confluence pages, so **no Confluence number
  here**), wildcard usersets and object wildcards, `[T#P]` on a boolean relation, stars as stored parents.
- **Left out, so its writes are a little too cheap:** admission checks, the change log, deleting unused names.

## 4. Several servers, crashes, stale answers

| | DuckDB | ClickHouse |
|---|---|---|
| a second process | RUN: while one process writes, others cannot open the file, not even to read | fine, it is a server |
| over the network | Quack server: RUN, 100 transactions from 2 clients, 0 torn. READ (a): "not yet" production-ready, beta | built in |
| several tables in one transaction | yes | READ (b): experimental, not for replicated tables, not in ClickHouse Cloud. RUN: refused on replicated tables |
| one insert into one table | atomic | RUN: 0 of 103 reads torn. An insert of 3,000,000 rows: 12 of 67 torn |
| read on another replica just after a write | no replicas | RUN: **old rows in 40 of 40**; with a write quorum of 2, 0 of 40, at 77 to 94 ms per write against 21 ms |
| a replica cut off from the others | no replicas | RUN: **old rows, no error**, even with sequential reads on, if the write had no quorum |
| `kill -9` during writes | RUN: 40 kills, 0 of 1,031,294 facts wrong, no confirmed write lost | RUN: 8 kills, 0 of 170,218 wrong, none lost, with fsync turned on (off by default, READ b) |

(a) duckdb.org/quack/faq and duckdb.org/docs/2.0/connect/concurrency. (b) clickhouse.com/docs, "Transactional (ACID) support". Fetched 2026-12-24.

**Layout A, everything in the columnar database.** One transaction again on DuckDB, but one process owns it, so several app servers need
Quack or a service of ours. ClickHouse has no production transaction over tuples, log and index, so it is out. A consumer's app data stays
in its own PostgreSQL, so "create the issue and its permissions together" is lost either way. Size only (RUN, 166,368 tuples): SQLite 21.3 MB
without a log; DuckDB 3.2 MB with a log, but 29.1 MB once a unique index refuses duplicates; ClickHouse 2.4 MB, with nothing that refuses
duplicates. No writes or reads were timed for this layout.

**Layout B, tuples and log in PostgreSQL, only the index elsewhere.** This is today's async `Store` with a remote index. READ in
`src/zanzibar/store/_store.py`:

- A check that carries the token of a write falls back to the set engine when the index is behind. **Covered.**
- A lookup with a token refuses (`LookupNotFresh`). Safe, but the page is empty until the index catches up.
- **A read without a token is not covered: it can still allow a person whose access was just removed**, for as long as the index lags.
  Today's default (`sync=True`) has no such gap.
- New work: the position in the log must be saved with the index rows (the prototype does), and on ClickHouse every read needs a quorum setup.
- The fallback holds all tuples in memory on each server.

## 5. What a move would mean

- **Code:** `graphindex/` is about 8,600 lines written around one row per edge and per-row SQL; `core.py`, `wildcard.py`, `processor.py`,
  `outbox.py`, `bulk_*.py` and `invariants.py` would be rewritten, and part of `store/` (REASONED from a read).
- **Tests:** 153 of 233 test files name SQLite, the engine helper or the parity engine (a grep, so rough). DuckDB can run in-process
  the way SQLite does; ClickHouse needs a server for every run.
- **Users of the package:** it runs inside their session and database. They would need a second store, a rebuild and new operations.
- **Lean:** `formal/` models per-edge closure updates and the per-pair cascade. A set-based write is another algorithm, so those parts need
  new statements, **on any database** (REASONED).

## 6. Recommendation

**Stay on SQLite and PostgreSQL. Do not start on DuckDB, ClickHouse or a swappable store.**

- **Large tenants: finish the roaring engine.** It stores no pairs, so there is no 283, 23 or 3 GB of pairs, and it keeps the grant and the
  answer in one transaction. Its predicted lookups are 0.02 to 0.04 s for Jira and 0.52 s at worst for Confluence (READ, its plan).
- **If the graph index stays in use, take the set-based write, not the database.** It could follow the
  smaller fix, `TK-349`. Still open: recursion through `but not`, admission, and the Lean statements.
- **What would change this answer:** a tenant that must have stored pairs, too big for rows (over about 100 GB), that accepts tokens on
  every read. Then layout B on DuckDB in one index service, not ClickHouse.

**Not run:** Confluence; an idle machine; more than 5.7 million pairs; ClickHouse replicas under the prototype itself (their tests used small
tables); the shipped index's 200 small writes; layout A's writes.
