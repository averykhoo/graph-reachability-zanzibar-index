# A columnar store for the graph index closure: would it scale? (2026-12-24)

> **ACTIVE-PLAN.** Row: none yet; the coordinator files one or freezes this. Related: `docs/tk345-closure-blobs-2026-12-23.md` (NO-GO),
> `docs/tk314-scale-results-2026-12-06.md`, `docs/roaring-build-plan-2026-12-23.md`. Nothing was built and no source changed.
> Labels: RUN (executed, literal numbers), READ, REASONED. Corrections are appended dated at the top. No times were measured here.

Script and raw numbers: `docs/evidence/graph-columnar-measure-2026-12-24.py` and the `.json` beside it. Three agents did the work (products,
sizes, the case for); where they disagreed, section 5 says what the source showed.

## 1. Answer

**No. A columnar store fixes the disk and leaves the writes, and the writes are what stop the graph index.**

- **Disk: solved.** At 4.5 billion pairs, rows need about 283 GB; compressed, 0.2 to 20 GB depending on the format (REASONED from section 3).
- **Writes: not solved.** Adding one person to a busy team issued 616,081 SQL statements, and 99.6% of them were outside the closure update
  (RUN, 1,000 people, 200 issues). A closure that cost nothing would remove only the other 0.4%.
- **No product fits the hard rules.** None assessed gives columnar storage, small updates and one commit with PostgreSQL or SQLite without a
  required extension. What is left is blobs we encode ourselves in ordinary tables: a cousin of what `TK-345` rejected.
- **So the roaring engine stays the plan for a large tenant.** It never lists the pairs, and it already lives in the consumer's database (READ, `bitmapengine/models.py`).
- **One cheap idea came out of it**, for today's graph index and not for storage: section 6.

## 2. The owner's guess, part by part

"With a dedicated columnar store it basically is a bit sliced roaring except with different optimizations and more complexity."

| part | verdict | evidence |
|---|---|---|
| "basically a bit sliced roaring" | **Right about the information and the size** | Same closure, ids only, both compressed: columnar 0.080 and 0.052 bytes per pair, roaring 0.121 and 0.051 (RUN, two worlds) |
| the bit slices | **Right, but they hardly matter here** | 99.7% of pairs have path count 1 (RUN). Count bitmaps are 11,888 of 6,678,209 roaring bytes (RUN) |
| "different optimizations" | **Right, and this is the real difference** | Columnar compresses across neighbouring keys. Roaring keeps each key apart, so it can be changed alone and combined with AND / OR / AND NOT (REASONED) |
| "more complexity" | **Right, but not where one expects** | The format is the vendor's problem. Ours would be a second store, or a table of recent changes, that must never show a stale ALLOW (REASONED) |

**The saving and the write problem are the same thing.** Compressing each roaring bitmap by itself saves only 25% and 6%; compressing many
keys together saves 88% and 84% (RUN). Small size needs many people's lists in one block, and then one new issue touches every block.

## 3. The numbers

**Size, bytes per closure row** (RUN, 1,000 people, SQLite; everything but the first column holds both directions):

| world | rows | today, table + indexes | DuckDB | Parquet, defaults | Parquet, delta ids | roaring in a SQLite table |
|---|---|---|---|---|---|---|
| scoped, 100 issues | 429,629 | 61.9 | 5.55 | 0.88 | 0.44 | 2.83 |
| scoped, 1,000 issues | 3,642,500 | 62.8 | 4.47 | 1.80 | 0.33 | 2.84 |
| team, 2,408 issues | 5,737,787 | 63.6 | 4.44 | 1.97 | 0.18 | 1.71 |
| **at 4.5 billion rows (REASONED)** | | **about 283 GB** | about 20 GB | 8 to 9 GB | 0.8 to 1.5 GB | 8 to 13 GB |

- The last row stretches the runs about 800 times. Ids given out in a random order raise delta Parquet to 1.75 and 1.44 (RUN), so 6.5 to 8 GB.
- Ids alone in our own encoding: 0.05 to 0.08 (RUN), so 0.2 to 0.4 GB. That leaves out counts, flags, block index and page overhead.
- The strings stay too: every format here stores numbers, so the name table remains: about 100 bytes per node, 22 nodes per issue (RUN), about 2.2 GB at 1M issues (REASONED).

**What one write touches** (RUN, scoped, 1,000 issues, blocks of 10,240 rows, 356 per direction):

| write | rows changed | blocks touched, by person | blocks touched, by object |
|---|---|---|---|
| add an issue | 3,999 | **356 of 356** | 1 |
| set a security level | 589 | 230 | 3 |
| add a team member | 432 | 1 | 61 |

- Each direction is bad for a different write, and lookups both ways need both. Grouping ids by project cuts 61 to 16 and leaves 356 as it is (RUN).
- At full size, with blocks of 122,880 rows, one new issue would rewrite about 1,015 blocks, 125 million rows for 3,999 changed (REASONED).
- So changes must go to a side table first and be merged later. That table still takes all 3,999 rows, in the write's own transaction.
- DuckDB shows it: a one-row update wrote 170 bytes at commit and 528,444 at the next checkpoint (RUN, 3M rows).

**What the cascade costs whatever the storage** (RUN, 1,000 people, 200 issues, `benchmarks/tk345_closure_blobs.py::open_meter`):

| write | pairs changed | `_reconcile_subject` calls | statements | outside the closure update |
|---|---|---|---|---|
| add an ordinary issue, 3 targets | 4,128 to 6,380 | 5,103 to 6,358 | 53,855 to 85,014 | 36% to 46% |
| add a team member, widest target | 307 | 185,117 | 616,081 | **99.6%** |
| add a team member, scoped world | 65 | 46,734 | 117,636 | 99.3% |

On an idle machine that kind of team write took up to 719 s on SQLite and 1,188 s on PostgreSQL (READ, `benchmarks/results/tk335-report.txt`, 1,000 issues).

## 4. The options

| option | columnar and small updates | commits with the consumer's data | extension required | verdict |
|---|---|---|---|---|
| DuckDB file | yes, block rewrite at checkpoint | **no**: one transaction writes to one database (READ [docs](https://duckdb.org/docs/2.0/sql/statements/attach.html), RUN) | no, a library | out: a second store |
| Parquet files | rewrite the file | **no** | no, a library | good for an export, not for enforcement |
| ClickHouse | yes, merged later | **no**, a server | no, a server | out: summing by key still returned a removed pair with count 0, even with `FINAL` (RUN) |
| Citus columnar | **append only** (READ [README](https://github.com/citusdata/citus/blob/main/src/backend/columnar/README.md)) | yes | **yes**, PostgreSQL only | out |
| Hydra columnar | yes, but not meant for small transactions (READ [README](https://github.com/hydradatabase/columnar)) | yes (REASONED) | **yes**, PostgreSQL only | out |
| Timescale | yes; by default at most 100,000 rows unpacked per transaction (READ `guc.c`) | **yes** | **yes**, PostgreSQL only | the closest product; breaks the rule, no SQLite, same cascade |
| pg_duckdb | yes | **refuses mixed writes** (READ [docs](https://github.com/duckdb/pg_duckdb/blob/main/docs/transactions.md)) | **yes**, PostgreSQL only | out |
| **Our own blocks plus a table of recent changes** | yes | **yes**, both databases | no | the only fit; not worth it while the cascade costs this much |
| "Group G gained person U", one small row | not needed | yes | no | works for plain relations; `and` / `but not` must be worked out at read time, which is the roaring engine (REASONED) |

- **Any separate store** needs a version check that refuses stale reads after every permission removal, until it has caught up (REASONED).
- **Our own blocks, the price (REASONED):** 1,500 to 2,500 lines, both bulk builders, a merger, new Lean statements. A read must take block and
  recent changes in one snapshot: a merge between two reads can hide a removal, which is a stale ALLOW.
- The bulk build would need rewriting too: it peaks at about 480 bytes per pair, or 2 TB at full size (REASONED from 2,337.5 MB for 4,825,706 pairs, READ).

## 5. Where the three reports disagreed

- **"Columnar is 12 times smaller than roaring" against "about equal".** The first compared compressed columnar with uncompressed roaring. RUN on one
  closure, both compressed: 1.5 times smaller in one world, equal in the other. "About equal" stands.
- **0.055 against 0.33 bytes per pair.** Different worlds, and ids alone against ids, counts and flags. RUN on the scoped 1,000-issue closure:
  0.080 against 0.33, of which ids are 0.28; byte-aligned deltas simply compress better than Parquet's bit-packed ones.
- **"No option fits" against "ordinary tables fit".** Both true: no product fits; blocks we encode ourselves do.
- **"`TK-345` already rejected that shape".** Only in part. It measured bitmaps rewritten in place, not a table of recent changes. Its third
  test, statements outside the closure update, applies to both, and it said that test settles it alone (READ, section 1 there).
- Synthetic data put roaring at 2 to 3 bytes per pair when sparse. The real closures are far more regular, so this file uses the real ones.

## 6. Cheap ideas that turned up

1. **Graph index: tell dependents which person changed.** Today one new member re-derives every person on every affected object. RUN: the
   185,117 calls are 185 object-and-relation pairs times 1,000 people, plus 117. READ: `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out` only schedules whole
   objects. About 187 answers really change (RUN), so the calls could fall by hundreds of times (REASONED, not built).
   - This is lead A10, row `TK-26`, closed for lack of a measurement; this is one. Its sketch covers dependents on the same object only: 93 of
     the 185. The other 92 come through a `from`, so a fix must cover both to help this write.
   - It changes the modelled algorithm, so Lean must follow. Star and userset changes must stay whole-object. It would not cut an issue add much (REASONED).
2. **Roaring engine: do not compress bitmaps one by one.** It saves 6% to 25% on closure bitmaps (RUN). The engine's own bitmaps were not measured.
3. **Store equal bitmaps once.** The object side of the closure shrinks 5.4 and 17.8 times (RUN, 1,741,334 to 324,154 and 1,376,195 to 77,528 bytes). But a
   later write can split a shared one, which needs its own counting. Not measured on the engine's tables; not needed at its size today.

## 7. What would change the answer

- **The cascade gets cheap.** If at most 20% of the statements of the worst routine write are outside the closure update (the `TK-345` threshold; today
  99.6%), our own blocks deserve a prototype. They must then still beat the roaring engine.
- **The rules change**: a required PostgreSQL extension becomes acceptable and SQLite is dropped. Then try Timescale, with the same cascade problem.
- **The need changes**: a nightly report of who can see what, not used to grant access. Then a Parquet export is the cheap, right tool.

**Not known:** PostgreSQL bytes per row; any Confluence closure; ratios past 5.7 million rows; read cost of blocks; Timescale and the other
extensions on this data (read about, not installed); team writes above 200 issues, counted in statements.
