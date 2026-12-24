# Moving the graph index to DuckDB or ClickHouse: size, speed, safety (2026-12-24)

> **ACTIVE-PLAN.** Row: `TK-350`. Before it: `docs/graph-columnar-2026-12-24.md`, `docs/roaring-build-plan-2026-12-23.md`.
> Prototype `benchmarks/columnar_db_probe.py`, test `tests/test_tk350_columnar_db.py`; scripts and their recorded output
> `docs/evidence/tk350-columnar-database-2026-12-24/`. Nothing in `src/` changed. Labels: RUN, READ, REASONED.
> Corrected the same day after an independent check: DuckLake added, sizes in use beside sizes when fresh, all times taken again with
> the databases in turn, bytes written counted the same way everywhere, output of every safety run recorded.

## 1. Answer

**No, do not move. The size claim is true, and speed is no reason against it. What speaks against it is that the grant and the index
can no longer be saved together.**

- **Is it really so much smaller? Yes** (RUN). Against today's edge rows on SQLite, DuckDB is 14 to 15 times smaller when freshly
  written and **9 to 10 times in use** (7 just before a checkpoint); ClickHouse 77 to 101 times fresh, about 70 in use; DuckLake (DuckDB's form
  for several servers) about 57 fresh, 44 in use, 18 while it cleans up.
- **Is it not much slower? Right, if every write is rewritten as set-based SQL**: a few hundred statements over whole sets instead of up to
  616,079 about one person each. Every database here then beats today's code by far on a new issue and a team join. That gain is the SQL's, not the
  columnar database's: plain SQLite rows with the same SQL are the fastest of all.
- **What a move costs is safety.** Today the grant and the index change in one transaction. With the index in DuckDB, DuckLake or ClickHouse,
  and the grant in PostgreSQL, there is a time when a removed person is still allowed. DuckLake solves the several servers, not this:
  one transaction over both was refused (RUN).
- **What decides it: 0 pairs stored by the roaring engine**, against 283 GB today and about 30 GB on DuckDB at 4.5 billion pairs (REASONED). Size
  is the only thing a columnar database wins here, and roaring wins it too while keeping the single transaction.

## 2. Today, DuckDB, DuckLake, ClickHouse

Jira world, 1,000 people, 1,000 issues, 3,642,500 pairs, unless a line says otherwise. "New SQL" is the prototype's set-based form.
Times are **CPU seconds, median of 5 rounds, all databases in turn in the same minutes** (`turns.txt`, with wall times and spreads).

| | today, SQLite | today, PostgreSQL | new SQL, SQLite | new SQL, PostgreSQL | DuckDB 2.0.1 | DuckLake 1.1 | ClickHouse 26.12 |
|---|---|---|---|---|---|---|---|
| bytes per pair, fresh, both directions, no names | 62.8 | 122.8 | 28.1 | 184 | **4.3** | **1.1** | **0.77** |
| the same in use (c) | not run | not run | 30 | 188 | 6.2 to 6.9 | 1.4 | 0.87 |
| at 4.5 billion pairs, fresh to in use (REASONED) | 283 GB | 553 GB | 127 to 135 GB | 828 to 848 GB | 20 to 31 GB | 5 to 7 GB | 3.5 to 4 GB |
| file after loading, names included | 535.7 MB (a) | 1,004.6 MB (a) | 103.9 MB | 672.7 MB | 18.9 MB | 4.5 MB | 2.9 MB |
| after 200 small writes | not run | not run | 118.1 MB | 740.9 MB | 33.0 to 36.7 MB | 6.5 MB | 3.4 MB |
| after its own checkpoint or merge | | | 118.1 MB | 740.9 MB | 24.4 to 27.0 MB | 13.7 MB (d) | 3.4 MB |
| after rewriting the whole table | | | 112.2 MB | 726.2 MB | 20.5 MB | 5.6 MB | 3.4 MB |
| one check | 0.0013 | 0.0025 | 0.0001 | 0.0006 | 0.0034 | 0.024 | 0.0095 |
| 100 checks in one call | 0.12 | 0.22 | 0.007 | 0.012 | 0.033 | 0.10 | 0.034 |
| 1,000 checks in one call | 0.89 | 1.72 | 0.25 | 0.23 | 0.09 | 0.23 | 0.12 |
| what can X see | 0.006 | 0.013 | 0.005 | 0.010 | 0.008 | 0.048 | 0.022 |
| who can see Y | 0.003 | 0.011 | 0.001 | 0.0004 | 0.005 | 0.028 | 0.012 |
| new issue | 13 to 16 (b) | 18 to 23 (b) | 0.23 | 0.45 | 0.57 | 1.75 | 1.16 |
| person joins a team | 61.3 (b) | 95.0 (b) | 0.07 | 0.49 | 0.51 | 1.52 | 1.07 |
| person leaves a team | 0.011 (b) | 0.007 (b) | 0.002 | 0.012 | 0.027 | 0.099 | 0.051 |
| security level changed | 2.5 (b) | 4.2 (b) | 0.09 | 0.18 | 0.36 | 1.19 | 0.59 |
| written to disk by a new issue: at commit | 67.8 MB (b) | 4.3 MB (b) | 10.0 MB | 7.4 MB | 0.2 MB | 0.1 MB | 0.3 MB |
| and at the next checkpoint or merge | 0 | 10.1 MB (b) | 0 | 9.9 MB | 0.5 MB | 12.3 MB | 3.0 MB |

(a) The whole database, with the change log the index keeps and never prunes. (b) The smaller world (300 issues, 1,146,632 pairs), which
flatters today's code; once only, except SQLite's level change (5 runs), and not in turn with the rest. (c) After 200 small writes and a
checkpoint or merge, names included, for the 3,932,163 pairs there are then; DuckLake after the rewrite. (d) Old and new files together: a merged file is deleted one clean-up later.

- **How to read the times.** Other agents kept the load between 4 and 10. Only differences of 3 times or more count.
- **Bytes written** are what all processes of the database sent to disk (`write_bytes`), the same count for each. An earlier version gave
  PostgreSQL's log alone (3.3 MB).
- **Speed does not decide.** For a team join SQLite with the new SQL leads (wall 0.18 s; PostgreSQL 0.80, DuckDB 0.75, ClickHouse 2.2,
  DuckLake 3.3), but all of them are at least 40 times faster than today. DuckDB is level with PostgreSQL.
- **The widest team join** in an open Jira world of 200 issues (RUN): today 616,079 statements, 246 s CPU, 536 s wall; new SQL on SQLite
  238 statements, 0.047 s CPU; on DuckDB 0.73 s CPU. All 2,098,172 facts equal afterwards.
- **Why the columnar ones lose on writes:** about 160 to 260 statements per write, each with a fixed start-up price; DuckLake also asks its
  catalog (REASONED). 200 small writes took DuckLake 5 to 6 minutes, DuckDB 1 to 1.7, SQLite 18 s, not in turn (RUN).
- **First question after reopening the file**, 300 issues (RUN): DuckDB 0.037 s for a check, 0.003 s once warm.
- **PostgreSQL's 184 bytes** are the prototype's wide row, not a floor. `TK-350`'s own row work is the place for a slim one.
- **Three sizes agree** (RUN, fresh bytes per pair at 1.1, 3.6 and 5.7 million pairs): DuckDB 4.6, 4.3, 4.3; ClickHouse 0.81, 0.77, 0.63;
  DuckLake 1.1 at the last two. The 4.5 billion figures stretch them about 800 times, and the "in use" ones assume the overhead of 200
  writes grows with the file. Names add about 2.2 GB in rows (REASONED).

## 3. Are the prototype's answers right?

It keeps path counts, both directions, and `and` / `but not` (excluded people and stars too), all in one table.

- RUN, every stored fact against the shipped index after random histories: DuckDB 3, SQLite 3, PostgreSQL, ClickHouse and DuckLake 2 each
  (recorded in `safety.txt`); on Jira worlds one write with 4,609,400 facts compared and four with about 2.1 million each. **0 differ.**
  The test also compares it with the oracle, and four planted bugs each turn it red.
- **Not evaluated, refused by the prototype:** relations that recurse through `but not` (Confluence pages, so **no Confluence number
  here**), wildcard usersets and object wildcards, `[T#P]` on a boolean relation, stars as stored parents.
- **Left out, so its writes are a little too cheap:** admission checks, the change log, deleting unused names.

## 4. Several servers, crashes, stale answers

| | DuckDB, one file | DuckLake, catalog in PostgreSQL | ClickHouse |
|---|---|---|---|
| a second process | RUN: while one process writes, others cannot open the file, not even to read. Over the network through Quack: RUN, 100 transactions from 2 clients, 0 torn; READ (a): "not yet" production-ready, beta | works; READ (a): "intended for production use" | it is a server |
| several tables in one transaction | yes | yes | READ (b): experimental, not in ClickHouse Cloud. RUN: refused on replicated tables |
| one insert into one table | atomic | atomic | RUN: 0 of 115 reads torn; an insert of 3,000,000 rows: 19 of 85 torn |
| two writers at once | not possible | RUN: **the index goes wrong for good, 10 of 10, unless we add a lock** (below) | no lock of its own; ours to add |
| another process or replica asks just after a write | no replicas | RUN: 0 of 40 old | RUN: **old rows in 40 of 40** at once, 13 of 40 after 20 ms, 0 of 40 after 100 ms; with a write quorum of 2, 0 of 40, at 14 to 17 ms per write against 7 |
| a replica cut off from the others | no replicas | no replicas; no catalog, no answer (REASONED) | RUN: **old rows, no error**, even with sequential reads on, if the write had no quorum |
| `kill -9` during writes | RUN: 30 kills, 0 of 801,716 facts wrong | RUN: 40 kills, 0 of 1,027,740 wrong | RUN: 18 kills, 0 of 444,234 wrong, with fsync turned on (off by default, READ b) |

No confirmed write was lost in any kill. (a) duckdb.org/quack/faq and duckdb.org/docs/2.0/connect/concurrency. (b) clickhouse.com/docs,
"Transactional (ACID) support". Fetched 2026-12-24.

**DuckLake is DuckDB's answer to several servers, and it works.** The pairs sit in Parquet files every server can reach, PostgreSQL keeps the
list of files. RUN with the prototype's own writes (`lake.py`). Three limits:

- **Two inserts never count as a conflict.** A person left a group while the group got a project, in two processes at once: 10 of 10 times both
  commits passed and **the person kept access**; no ordinary later write repairs that (REASONED). With one row that every write must
  update, one commit fails and starts again: 0 of 10 wrong. Then two busy writers made 40 writes with 22 restarts, median 2.4 to 3.1 s each, 0 of 28,596 facts wrong.
- **It is the slowest here**: a check takes 19 times today's CPU, "what can X see" 8 times.
- **It cannot commit together with the consumer's tables**, although its catalog may be in the same PostgreSQL. DuckDB refused:
  "a single transaction can only write to a single attached database".

**Layout A, everything in the columnar database.** One transaction again on DuckDB, for one process; on DuckLake for several servers,
with the lock above. ClickHouse has no production transaction over tuples, log and index, so it is out. A consumer's app data stays
in its own PostgreSQL, so "create the issue and its permissions together" is lost on all three. Size only (RUN, 166,368 tuples): SQLite 21.3 MB
without a log; DuckDB 3.2 MB with a log, but 29.1 MB once a unique index refuses duplicates; ClickHouse 2.4 MB, with nothing that refuses
duplicates. No writes or reads were timed for this layout.

**Layout B, tuples and log in PostgreSQL, only the index elsewhere.** This is today's async `Store` with a remote index. READ in
`src/zanzibar/store/_store.py`:

- A check that carries the token of a write falls back to the set engine when the index is behind. **Covered.**
- A lookup with a token refuses (`LookupNotFresh`). Safe, but the page is empty until the index catches up.
- **A read without a token is not covered: it can still allow a person whose access was just removed**, for as long as the index lags.
  Today's default (`sync=True`) has no such gap.
- New work: the position in the log must be saved with the index rows (the prototype does), on DuckLake the write lock, and on ClickHouse a quorum for every write.
- The fallback holds all tuples in memory on each server. All of this is the same for DuckDB, DuckLake and ClickHouse.

## 5. What a move would mean

- **Code:** `graphindex/` is about 8,600 lines written around one row per edge and per-row SQL; `core.py`, `wildcard.py`, `processor.py`,
  `outbox.py`, `bulk_*.py` and `invariants.py` would be rewritten, and part of `store/` (REASONED from a read).
- **Tests:** 153 of 233 test files name SQLite, the engine helper or the parity engine (a grep, so rough). DuckDB can run in-process
  the way SQLite does; ClickHouse needs a server for every run.
- **Users of the package:** it runs inside their session and database. They would need a second store, a rebuild and new operations.
- **Lean:** `formal/` models per-edge closure updates and the per-pair cascade. A set-based write is another algorithm, so those parts need
  new statements, **on any database** (REASONED).

## 6. Recommendation

**Stay on SQLite and PostgreSQL. Do not start on DuckDB, DuckLake, ClickHouse or a swappable store.**

- **Large tenants: finish the roaring engine.** It stores no pairs, so there is no 283, 30 or 4 GB of pairs, and it keeps the grant and the
  answer in one transaction. Its predicted lookups are 0.02 to 0.04 s for Jira and 0.52 s at worst for Confluence (READ, its plan).
- **If the graph index stays in use, take the set-based write, not the database.** It could follow the
  smaller fix, `TK-349`. Still open: recursion through `but not`, admission, and the Lean statements.
- **What would change this answer:** a tenant that must have stored pairs, too big for rows (over about 100 GB), that accepts tokens on
  every read. Then layout B: DuckDB inside one index service (faster), or DuckLake where several servers must write (smaller, slower,
  needs the lock). Not ClickHouse.

**Not run:** Confluence; an idle machine; more than 5.7 million pairs; ClickHouse replicas under the prototype itself (their tests used small
tables); DuckLake over the network or on object storage; the shipped index's 200 small writes; layout A's writes.
