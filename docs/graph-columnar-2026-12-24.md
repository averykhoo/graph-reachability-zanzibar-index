# A columnar store for the graph index closure: would it scale? (2026-12-24)

FROZEN 2026-12-24 (session 2026-12-23a): TK-349 closed; below, the plan as it stood

> **ACTIVE-PLAN.** Row for what came out of it: `TK-349`. Related: `docs/tk345-closure-blobs-2026-12-23.md` (NO-GO),
> `docs/tk314-scale-results-2026-12-06.md`, `docs/roaring-build-plan-2026-12-23.md`. Nothing was built and no source changed.
> Labels: RUN (executed, literal numbers), READ, REASONED. No times were measured here.

**Corrected 2026-12-24 after an independent check.** The first version took 99.6% of a team change's statements for work outside the closure.
They are reads OF the closure. The answer is still no, on other grounds (section 1), and our own blocks are judged again (section 4).
Script and raw numbers: `docs/evidence/graph-columnar-measure-2026-12-24.py` and the `.json` beside it.

## 1. Answer

**No, do not build it. Columnar fixes the disk. The slow writes come from how the index re-checks people, and that can be fixed without it.**

- **Disk: solved.** At 4.5 billion pairs, rows need about 283 GB; compressed, 0.2 to 20 GB depending on the format (REASONED from section 3).
- **Slow team changes: swapping the store alone does not help.** The worst of three team adds issued 616,081 SQL statements; 606,853 ask the
  closure about one person and one object at a time (RUN). A columnar store would be asked the same questions.
- **The cheaper cure needs no new store.** Only 882 of those reads are about the person who joined (RUN). Re-checking only that person, or reading
  each object's people in one go, works on today's rows too (REASONED, section 6; neither is built).
- **No product fits the hard rules:** columnar, small updates, and one commit with PostgreSQL or SQLite, with no required extension.
- **Our own compressed blocks in ordinary tables could work (REASONED).** To speed up team changes they need a re-check on whole compressed sets.
  That is what the roaring engine does; blocks add a stored list of every pair to keep right.
- **So the roaring engine stays the plan for a large tenant.** It stores no pairs (READ, `bitmapengine/models.py`). Its speed at that size is not
  measured yet (`TK-334`); if its reads prove too slow, our own blocks are the fallback.

## 2. The owner's guess, part by part

"With a dedicated columnar store it basically is a bit sliced roaring except with different optimizations and more complexity."

| part | verdict | evidence |
|---|---|---|
| "basically a bit sliced roaring" | **Right about the information; right about the size only if roaring is packed the columnar way** | Ids only, bytes per pair, two worlds (RUN): columnar 0.080 and 0.052; roaring glued into 1 MiB pieces and zipped 0.121 and 0.051; **roaring one bitmap per key, the form that can be updated, 0.978 and 0.330** |
| the bit slices | **Right, but they hardly matter here** | 99.7% of pairs have path count 1 (RUN). Count bitmaps are 11,888 of 6,678,209 roaring bytes (RUN) |
| "different optimizations" | **Right, and this is the real difference** | Columnar compresses across neighbouring keys. Roaring keeps each key apart, so it can be changed alone and combined with AND / OR / AND NOT, and pays 6 to 12 times the size for it (RUN) |
| "more complexity" | **Right, but not where one expects** | The format is the vendor's problem. Ours would be a second store, or a table of recent changes, that must never show a stale ALLOW (REASONED) |

**Small size and cheap updates pull against each other.** Compressing each roaring bitmap by itself saves only 25% and 6%; compressing many
keys together saves 88% and 84% (RUN). Small size needs many people's lists in one block, and then one new issue touches every block.

## 3. The numbers

**Size, bytes per closure row** (RUN, 1,000 people, SQLite; everything but the first column holds both directions):

| world | rows | today, table + indexes | DuckDB | Parquet, defaults | Parquet, delta ids | roaring in a SQLite table |
|---|---|---|---|---|---|---|
| scoped, 1,000 issues | 3,642,500 | 62.8 | 4.47 | 1.80 | 0.33 | 2.84 |
| team, 2,408 issues | 5,737,787 | 63.6 | 4.44 | 1.97 | 0.18 | 1.71 |
| **at 4.5 billion rows (REASONED)** | | **about 283 GB** | about 20 GB | 8 to 9 GB | 0.8 to 1.5 GB | 8 to 13 GB |

- The last row stretches the runs about 800 times. Ids given out in a random order raise delta Parquet to 1.75 and 1.44 (RUN), so 6.5 to 8 GB.
- Ids alone in our own encoding: 0.05 to 0.08 (RUN), so 0.2 to 0.4 GB, without counts, flags, block index and page overhead.
- The strings stay in a name table: about 100 bytes per node, 22 nodes per issue (RUN), about 2.2 GB at 1M issues (REASONED).

**What one write touches** (RUN, scoped, 1,000 issues, blocks of 10,240 rows, 356 per direction):

| write | rows changed | blocks touched, by person | blocks touched, by object |
|---|---|---|---|
| add an issue | 3,999 | **356 of 356** | 1 |
| set a security level | 589 | 230 | 3 |
| add a team member | 432 | 1 | 61 |

- Each direction is bad for a different write, and lookups both ways need both. At full size, with blocks of 122,880 rows, one new issue
  would rewrite about 1,015 blocks, 125 million rows for 3,999 changed (REASONED).
- So changes must go to a side table first and be merged later. **That table can stay small:** every measured write is narrow on one side, at most 22
  people or objects (RUN). One compressed record per narrow key makes an issue add 20 to 22 records, 0.7 to 2.5 KB together, instead of about
  4,000 rows, and the widest team add 1 record of 643 bytes (RUN, 200 issues, without key or page overhead). Sharing a project with a team was not measured.
- The price is on reads (REASONED): a check looks up two records, but "what can Ann see" must look through every unmerged issue record, and "who can
  see this" through every unmerged person record. The merge must also run often, and it rewrites the wide side, 356 of 356 blocks.

**What the statements of a write are** (RUN, 1,000 people, 200 issues, evidence script `reads`; three targets per write, in order):

| write, world | pairs changed | statements | of them on the closure table | left if the closure cost no statement |
|---|---|---|---|---|
| add an ordinary issue, open | 4,128 / 6,380 / 4,304 | 53,855 / 85,014 / 54,135 | 34,917 / 50,655 / 34,157 | 35% to 40% |
| add a team member, open | 1 / 26 / 307 | 24 / 239 / **616,081** | 8 / 95 / 609,655 | widest: 1% |
| add a team member, scoped | 65 / 1 / 81 | 117,636 / 24 / 104,586 | 115,297 / 8 / 102,235 | wide ones: 2% |

- **A team add is either tiny or huge:** 24 statements is as normal as 616,081. The widest one's 606,853 single reads name 1,047 different objects
  (RUN), so one read per object would be about a thousand (REASONED).
- On an idle machine three team adds took 0.04, 5 and 719 s on SQLite; the widest took 1,188 s on PostgreSQL (READ,
  `benchmarks/results/tk335-report.txt`, 1,000 issues).

## 4. The options

| option | columnar and small updates | commits with the consumer's data | extension required | verdict |
|---|---|---|---|---|
| DuckDB file | yes, block rewrite at checkpoint: a one-row update wrote 528,444 bytes (RUN) | **no**: one transaction writes to one database (READ [docs](https://duckdb.org/docs/2.0/sql/statements/attach.html), RUN) | no, a library | out: a second store |
| Parquet files | rewrite the file | **no** | no, a library | good for an export, not for enforcement |
| ClickHouse | yes, merged later | **no**, a server | no, a server | out: summing by key still returned a removed pair with count 0, even with `FINAL` (RUN) |
| Citus columnar | **append only** (READ [README](https://github.com/citusdata/citus/blob/main/src/backend/columnar/README.md)) | yes | **yes**, PostgreSQL only | out |
| Hydra columnar | yes, but not meant for small transactions (READ [README](https://github.com/hydradatabase/columnar)) | yes (REASONED) | **yes**, PostgreSQL only | out |
| Timescale | yes; by default at most 100,000 rows unpacked per transaction (READ `guc.c`) | **yes** | **yes**, PostgreSQL only | the closest product; breaks the rule, no SQLite, same re-check |
| pg_duckdb | yes | **refuses mixed writes** (READ [docs](https://github.com/duckdb/pg_duckdb/blob/main/docs/transactions.md)) | **yes**, PostgreSQL only | out |
| **Our own blocks plus a table of recent changes** | yes | **yes**, both databases | no | the only fit, and workable on paper; not worth it, see below |
| "Group G gained person U", one small row | not needed | yes | no | works for plain relations; `and` / `but not` must be worked out at read time, which is the roaring engine (REASONED) |

- **Any separate store** must refuse reads after EVERY write until it has caught up, not only after a removal: an add under `but not` also takes
  access away, and the write path cannot cheaply tell which adds do (READ, `CLAUDE.md`, `ZANZIBAR_MAX_CLOSURE_FANOUT`).
- **Why not our own blocks:** the disk is their only sure gain. The team-change gain comes from the new re-check, which rows can have too. An issue add
  would write about 21 records instead of 4,000 rows, but only with set-based closure code that is not written (REASONED).
- **Their price (REASONED):** 1,500 to 2,500 lines, a merger, new Lean statements, and new bulk builders: today's peaks at about 480 bytes per pair,
  2 TB at full size (from 2,337.5 MB for 4,825,706 pairs, READ). A merge between two reads can hide a removal, a stale ALLOW, so a read needs one snapshot.

## 5. Where the three reports behind this disagreed

- **"Columnar is 12 times smaller than roaring" against "about equal".** The first compared compressed columnar with uncompressed roaring. RUN on one
  closure, both glued and zipped: 1.5 times smaller in one world, equal in the other. Kept updatable, roaring does pay: 2.84 and 1.71 in a SQLite
  table against 0.33 and 0.18 for delta Parquet, which cannot be updated in place, about 9 times (RUN, counts and flags included).
- **"`TK-345` already rejected that shape".** Only in part. It measured bitmaps rewritten in place, not a table of recent changes. It also said its
  third test, statements outside the closure update, settles it alone, with the same misreading as here. Its NO-GO stands on its other two tests (READ).

## 6. Cheap ideas that turned up

1. **Graph index: tell dependents which person changed.** Today one new member re-derives every person on every affected object: the 185,117 calls are
   185 object-and-relation pairs times 1,000 people, plus 117 (RUN); `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out` only schedules
   whole objects (READ). About 187 answers really change (RUN), so the calls could fall by hundreds of times (REASONED, not built).
   - RUN, single reads about the person who joined: 882 of 606,853 there; 147 of 114,609 and 195 of 101,576 in the scoped world.
   - This is lead A10, row `TK-26`, closed for lack of a measurement; this is one. Its sketch covers dependents on the same object only: 93 of
     the 185. The other 92 come through a `from`, so a fix must cover both. Lean must follow; star and userset changes must stay whole-object.
2. **Roaring engine, not measured on its own tables:** zipping bitmaps one by one saves only 6% to 25% on closure bitmaps; storing equal ones once
   shrinks the object side 5.4 and 17.8 times (RUN), but a write can split a shared one.

## 7. What would change the answer

- **The roaring engine's reads prove too slow at tenant size** (`TK-334`, not run yet). Then fix the re-check (section 6) and prototype our own blocks.
- **The rules change**: a required PostgreSQL extension becomes acceptable and SQLite is dropped. Then try Timescale; the re-check needs the same fix.
- **The need changes**: a nightly report of who can see what, not used to grant access. Then a Parquet export is the cheap, right tool.
- **Not known:** PostgreSQL bytes per row; any Confluence closure; ratios past 5.7 million rows; read cost of blocks and of unmerged records; the speed
  of a set-based re-check; the extensions on this data (read about, not installed); team writes above 200 issues, counted in statements.
