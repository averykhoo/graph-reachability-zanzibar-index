# The streaming bulk builder (TK-28, row 1 of the full-size plan)

FROZEN 2026-12-25 (session 2026-12-23a): TK-28 closed

> **ACTIVE-PLAN**, session 2026-12-23a, freeze at the merge. Plan: `docs/tk350-full-size-plan-2026-12-25.md` on branch
> `wt/scale`, the build list. Labels: **RUN** (executed for this note, 2026-12-25), **READ**, **REASONED**. Corrections go on
> top, dated. Scripts and raw figures: `docs/evidence/tk28-streaming-builder-2026-12-25/`.

> **Correction, 2026-12-25, after an independent check. The first version (86a508b) could write a WRONG ALLOW**, on both databases.
> It took the boolean relations of one object in the order the compiler lists them. Relations that are recursive together
> (`inherited: can_view from parent`, `can_view: (owner or inherited) but not banned`) are one stratum, listed by name, not by
> need. So `can_view` could be worked out while `inherited` still read as empty: the viewer from above was lost, and a relation
> `but not can_view` let that person in (RUN: three tuples, 3 of 6 pairs of names). It was never released or pushed.
>
> - **Repair:** `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._boolean_relations` puts them in order, once per type,
>   so it costs nothing per object (RUN: `count.py` before and after, no difference beyond noise). And a relation read too early now
>   stops the build instead of reading as empty.
> - **Why no test saw it:** no world had two relations of one page that are recursive together, listed in the wrong order. New: the
>   family `helpers`, with drawn names, and `test_a_helper_relation_is_worked_out_before_its_reader`, all six pairs of names against
>   the oracle. On the first version 8 of these tests are red.
> - **Four more sabotages.** The check found two rules that no test noticed: the key of the shared-audience cache, and the reference
>   counts once more than 4,096 different sets are in use. The sabotage tests now run with that limit at 2.
> - **947 more worlds, none different** (RUN, `campaign.txt`): 737 on SQLite and 210 on PostgreSQL, 477 of them from the check's
>   own generator.
> - The measurements below are of the first version. Pairs, nodes and residues of Jira and Confluence at f = 0.03 are the same
>   after the repair (RUN, `count.py`); their names happened to sort well.

## What changed

`build_index`, `rebuild_index` and `Store.adopt` with `bulk=True` (the default) have a new builder. It writes today's tables, and
the rows are those of the tuple-by-tuple load, but for their ids.

- `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder` works out who reaches what, one object at a time, with set
  operations. No SQL. Its docstring says how: numbers for names, objects in dependency order, one set per object, path counts in
  binary over sets, `and` / `or` / `but not` on whole sets, a fixpoint only for objects that really form a cycle.
- `src/zanzibar/graphindex/bulk_build.py::bulk_build` feeds it and writes. What the builder says waits as SETS in a temporary file
  until the nodes are written, because a node's reference count is known last and a pair points at two nodes.
- `src/zanzibar/graphindex/bulk_build.py::PairRows` is the only writer of pairs: one class, one method, a batch of objects at a
  time. The compressed form of the plan is another class with that method.
- `src/zanzibar/graphindex/core.py::reserve_node_ids` and `::load_rows` hold all that depends on the database, beside `is_sqlite`,
  where `CLAUDE.md` wants it. No new place was needed.

**Recursive schemas build in bulk now**, Confluence among them. Until now `build_index` took the tuple-by-tuple load for them.

**The old modules are gone.** `bulk_backfill.py` is deleted and `bulk_build.py` rewritten. They could have stayed as a second
referee, but they refuse every recursive schema and hold 500 bytes per pair, and the tuple-by-tuple load is a better referee: it
shares nothing with the builder but the compiled schema, it takes every schema, and it has to be maintained anyway
(`bulk=False`). Decision of the agent, PROVISIONAL.

## What holds, and how it is checked

| rule | check, in `tests/test_tk28_streaming_build.py` unless named |
|---|---|
| same nodes, reference counts, `implicit`; pairs, direct and path counts, `derived`; residues with version; the reverse index | eight families of random worlds on SQLite and PostgreSQL, and page graphs with cycles that need many rounds; 2,540 more worlds on SQLite before the first commit, 947 on both databases after the repair, no difference (RUN, `campaign.txt`) |
| same refusals | a tuple past the admission, an undeclared `*`, a cycle of plain usersets; the path-count bound: `tests/test_tk111_path_count_bound.py` |
| one `SNAPSHOT` row, generation, cursor | `tests/test_outbox_snapshot.py`, `tests/test_bulk_build.py` |
| a node id never goes to a second name | two stores, a rebuild from other tuples, a rebuild of nothing, a build rolled back, two builders beside a writer |
| one transaction | a build broken off after its last pair changes no row of any table; another connection sees the old index after every batch |
| the index goes on living | 12 adds and removes after a build under the paranoia guard, each against the oracle, and at the end the rows of a fresh load |
| the paranoia guard hears of it | `src/zanzibar/graphindex/invariants.py::note_bulk_load`: rows loaded with `COPY` pass by the session's listeners |

**Each rule of the builder is broken once, for good** (`test_sabotage`, 21 of them, and two for ids and transactions). Two things
came out of that. A first version of the loop passed all of them for a wrong reason (every build failed with `IndexExists`); its
control, the unbroken builder, was red and showed it. And three rules had no test: one got a new family of worlds (folders that
only an `owner` tuple names), and two were guards that nothing could reach, which are deleted, with the reason at the place.

**One line moved in the processor.** `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_cycle` starts from the keys of a
data cycle in sorted order. A residue's `version` counts its changes on the way, so both builders must take the same way. No answer
depends on it.

## Without `pyroaring`

`pyproject.toml` lists it as a required dependency, so a normal install has it. `src/zanzibar/setengine/setops.py` still works
without, and so does the builder: it takes the pluggable set type and uses only operations that both types have. The random worlds
run over builtin sets too, with the same rows. Slower, and with far more memory: a builtin set needs tens of bytes per member
where a bitmap needs a fraction of one (REASONED; not measured at size).

## Measured

RUN, 2026-12-25, one shared 4-core machine, PostgreSQL 16 on it, `benchmarks/atlassian_scale_gen.py`, 1,000 people. Process CPU of
the client, plus the server's own CPU. "Peak" is the most memory the client process ever had; 57 to 64 MB of it are Python and the
libraries. "Before" is a0832ad.

SQLite:

| world | pairs | before: s, peak | after: s, peak | after, per pair |
|---|---|---|---|---|
| Jira, f = 0.0003 | 1,520,106 | 54.2 s, 849 MB | 5.4 s, 70 MB | 3.5 us |
| Jira, f = 0.001 | 4,825,706 | 265.4 s, 2,324 MB | 24.3 s, 73 MB | 5.0 us |
| Jira, f = 0.003 | 14,272,733 | not run (over 3 GB) | 86.0 s, 80 MB | 6.0 us |
| Jira, f = 0.01 | 47,300,107 | not run | 253.7 s, 100 MB | 5.3 us |
| Jira scoped, f = 0.001 | 3,642,500 | not run | 16.5 s, 74 MB | 4.5 us |
| Confluence, f = 0.001 | 217,746 | 121.5 s, 87 MB (tuple by tuple) | 0.7 s, 73 MB | 3.2 us |
| Confluence, f = 0.003 | 527,988 | not run | 1.9 s, 77 MB | 3.6 us |
| Confluence, f = 0.01 | 1,385,856 | not run | 7.9 s, 87 MB | 5.7 us |

PostgreSQL:

| world | before: s; client CPU + server CPU; peak | after |
|---|---|---|
| Jira, f = 0.0003 | 76.4 s; 49.8 + 25.6; 865 MB | 31.7 s; 1.6 + 29.9; 77 MB |
| Jira, f = 0.001 | not run | 93.5 s; 4.6 + 88.3; 81 MB |
| Jira, f = 0.003 | not run | 316.5 s; 14.2 + 300.8; 90 MB |
| Confluence, f = 0.001 | 211.7 s; 120.1 + 85.8; 92 MB (tuple by tuple) | 3.9 s; 0.4 + 3.4; 80 MB |
| Confluence, f = 0.003 | not run | 9.5 s; 0.9 + 8.6; 86 MB |
| Confluence, f = 0.01 | not run | 28.7 s; 2.6 + 25.8; 96 MB |

- **Memory does not grow with the pairs.** Jira from 1.5 to 47 million pairs: 13 MB more above the libraries at the start, 43 MB at
  the end. It grows with tuples and nodes. The figures without a database, up to a tenth of the full size, are below.
- **On PostgreSQL the server is the whole cost now**, about 20 us per pair: three indexes and two foreign keys per row. `COPY` saves
  the client's work, not that. Dropping the indexes first would be faster and is not safe: it locks the table for every other
  store. The server's CPU per pair is no better than before.
- Working the closure out is 0.05 us per pair on Jira and 0.3 to 0.4 on Confluence. Nearly all the time is rows.

The builder alone, no database (RUN, `count.py`):

| world | tuples | nodes | pairs | build | peak |
|---|---|---|---|---|---|
| Jira, f = 0.03 | 95,924 | 630,293 | 135,697,091 | 6.9 s | 78 MB |
| Jira, f = 0.1 | 311,487 | 2,103,349 | 452,296,844 | 23.6 s | 131 MB |
| Confluence, f = 0.03 | 114,769 | 256,428 | 3,715,058 | 1.6 s | 79 MB |
| Confluence, f = 0.1 | 372,514 | 840,909 | 9,879,071 | 5.2 s | 137 MB |

## Full size, in rows

REASONED from the figures above (5.5 us per pair on SQLite, 20 us on PostgreSQL; 140 bytes per pair for table and indexes there) and
the plan's pair counts (READ). At best: an index costs more per row as it outgrows memory.

| tenant | pairs | SQLite | PostgreSQL |
|---|---|---|---|
| Confluence | 87,406,978 | 8 minutes, 5 GB | half an hour, 12 GB |
| Jira, team profile | 515,221,356 | 50 minutes, 28 GB | 3 hours, 72 GB |
| Jira, scoped | 3,444,316,657 | 5 hours, 190 GB | does not fit |
| Jira, open | 4,527,357,990 | 7 hours, 250 GB | does not fit |

**"Does not fit": `zanzibar_edge.id` is 32-bit on PostgreSQL**, at most 2,147,483,647 pairs ever written in one database, all stores
and rebuilds together (READ, `src/zanzibar/graphindex/models.py::Edge`). A build past it fails and changes nothing (REASONED). It was
so before; the old builder could not get near it. At this size the rows are the problem, which is what the plan's compressed form is
for. PostgreSQL's write-ahead log comes on top, about twice the table (READ, the prototype's report).

## Limits

- **Found by the check, older than this and not fixed:** asking whether a USERSET is a member (`page:p0#can_view` of a page 100 levels
  below) raises `RecursionError` in the read path. The same with either builder, over equal rows (RUN, 100 and 600 levels); a person
  at that depth is answered.

- The temporary file goes where Python's `tempfile` puts it. It holds names' numbers, never names, and has no name in the file
  system on Linux. It is small on these worlds (sets, not pairs); a world whose audiences are all different needs more.
- More than 2**32 possible node numbers in one build is refused with `OverflowError` before anything is written (the bitmaps are 32-bit).
- PostgreSQL drivers other than psycopg2 get `INSERT` of many rows instead of `COPY`: tested through psycopg2 with `COPY` hidden,
  not with another driver.
- A rebuild on PostgreSQL uses up new node ids each time, as before, and some more when a build is rolled back.
- **Found on the way, older than this and not fixed:** the `full` paranoia tier can refuse a correct write on SQLite with "I7: residue
  version regressed". A write that deletes a residue in a data cycle and makes it again gets the same row number, and the check takes the
  two for one. 7 of 20 worlds, the same 7 with either builder (RUN, `i7.py`). PostgreSQL never reuses the number.
- `tasks/TK-237` and `tasks/TK-273` ask about functions of the deleted module. They want closing on the board.
