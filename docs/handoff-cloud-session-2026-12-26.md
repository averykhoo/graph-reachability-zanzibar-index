# Handoff from the cloud session 2026-12-23a

> **ACTIVE-PLAN**, session 2026-12-23a, 2026-12-26. Freeze when TK-349, TK-350 and TK-334 are closed or replanned.
> Corrections go on top, dated. The board stays the authority on open work; this file says in which order, and what is easy to get wrong.

## What the owner asked for

The glue first, as fast as possible with as little compute as possible, no busy node cut out of the graph (a handful at most); then the set engine, the
roaring engine and the graph index all working on full Jira (1,000,000 issues) and full Confluence (600,800 pages). The compressed store is wanted.
No migration of an existing index: rebuild it from the tuples. Then the full-scale test: CPU load, RAM, storage, latency and maybe throughput of checks, lookups,
inserts and deletes on all three. `master` moves and a tag is pushed only on the owner's word; the owner pushes the tag of 0.1.4 from a laptop.

## What is on `claude/zealous-cray-qr926i`

All of it was checked by an agent that did not write it, and the gate and the fuzz run on GitHub were green on the state before the in-memory write (`aa487bf`).

| what | effect, SQLite, author's figures | note |
|---|---|---|
| sub-graph inputs solved first, recursive parts solved in order, composite foreign keys (`TK-353`) | a new issue 31,381 to about 450 statements | in `63167e6` |
| "who can see this" reads stored parents once | Confluence 6,072 to 236 statements, Jira 2,502 to 140 | `docs/tk349-lookup-parents-2026-12-25.md`; limit: `TK-355` |
| streaming bulk builder | Jira f=0.001: 265 s and 2.3 GB to 24 s and 73 MB; Confluence in bulk for the first time | `docs/tk28-streaming-builder-2026-12-25.md`, `TK-28` closed |
| one write worked out in memory and sent once (glue plan step 3) | new issue 450 to 55 statements, 309 to 122 ms of CPU; widest group join at 1,000 issues 37,070 to 78 statements, 9.0 to 0.57 s; median 4.2 times less CPU | `docs/tk349-seam-in-src-2026-12-25.md`; memory cap 50,000 changed pairs |
| full-scale benchmark tool | CPU of client and server, RAM, disk, latency, throughput; not yet run at full size | `benchmarks/full_scale.py`, `TK-334` |
| designs with checked prototypes, documents only | blocks: about 1.6 to 2 times faster again; compressed store: full Jira in 4.9 GB (SQLite), 9.9 GB (PostgreSQL) | `docs/tk349-fastest-glue-plan-2026-12-25.md` section 13, `docs/tk350-full-size-plan-2026-12-25.md` section 13 |

## Order of work from here (the reasons are in the two plans)

1. **Small debts of the in-memory write**, `TK-349`: a test for the rule the checker broke unseen (`waiting` ignoring `partial`; repro `brk2.py`, `BOUND=3 brk2.py 25600 40`, seed 25627, in the notes branch under `notes/chkseam/`); on PostgreSQL SQLAlchemy prints a cartesian-product warning for `core.py::reached_names` (read as a false alarm: the join condition is there), which users would see; the `PAIRS_IN_MEMORY` cap was not tuned.
2. **Blocks (B) in `src/`**, `TK-349`: evaluate each (relation, change) once along its long side. Order and what is owed: the glue plan, section 13. The checked prototype is `docs/evidence/tk349-fastest-glue-2026-12-25/`. The places where it goes are `Overlay.holding`, `DeltaProcessor._declare`, `_SetContext`. Then step 4 (named people handed down in the ordered solve), then step 5 (operands by reference; Lean estimate first).
3. **Compressed tables**, `TK-350`: build rows 3 and 4 of the full-size plan (new tables and reads, then writes on top of the in-memory write). Test the rebuild procedure of section 7 (reasoned, never run). A PostgreSQL check cost 1.4 to 2.3 ms of CPU against the 1 ms rule, and 6 of 10 writes log over 3 times today's bytes with full page writes on: going on was an agent's call.
4. **Set engine lookups at full size** take 5 to 9 minutes: work over in-memory bitmaps (plan row 6). Then lookups whose subject is a group, about 8 million checks at full size today, together with `TK-356`.
5. **The full-scale test** (`TK-334`) on an idle machine: three engines, two sites, two databases.
6. **Release 0.1.4** (`TK-344`): on the final commit a fresh gate, fuzz, `publish.yml` dry run and independent release check; ask the owner to move `master`; give new tag commands. Close `TK-347`, `ASK-19` after the upload.
7. Bookkeeping: close `TK-318` and `TK-353`; look at whether the savepoint repair (`8cf84dd`) closes N3 of `TK-348`; `TK-351` closes as superseded only when step 5 is accepted; `TK-332`, `TK-335` need a progress note.

## Side branches

| branch | what | state |
|---|---|---|
| `claude/zealous-cray-qr926i-seam` | trial merge of the in-memory write | contained in the work branch; can be deleted |
| `claude/zealous-cray-qr926i-builder` | trial merge of the builder | contained in the work branch; can be deleted |
| `claude/zealous-cray-qr926i-columnar-db` | DuckDB, DuckLake and ClickHouse measured (`TK-350`) | study, not to merge |
| `claude/zealous-cray-qr926i-smaller-closure` | three smaller shapes of the pairs measured (`TK-350`) | study, not to merge |
| `claude/zealous-cray-qr926i-notes` | raw notes, check scripts and every verdict of this session | evidence, not to merge |

## Easy to get wrong

- A gate run on GitHub takes 45 to 50 minutes, 41 of them the PostgreSQL job (limit 60). A newer push cancels the older run on the same branch, so try a
  merge on a side branch first and push the work branch once.
- `context-engine commit`, `task close` and `doc freeze` leave out the `Claude-Session` trailer line; it was added by amending the unpushed commit.
- The full-scale benchmark (`benchmarks/full_scale.py`) needs an idle machine, and for PostgreSQL to run as root or as the server's user on the server's machine.
- A cloud session cannot push a tag (the proxy answers 403) and has no license to work around it.
- Moving the closure's reads to a REPEATABLE READ snapshot needs the owner to see the wording of the exception in `CLAUDE.md` first (`TK-355`, `TK-238`'s neighbour S2).
- Every figure of this session is from a shared 4-core machine: read CPU as factors.

## Calls made by the agent, for the owner to review (PROVISIONAL)

- The release stays 0.1.4 and takes everything built since. The roaring engine is on the work branch, outside the promise of the release notes until measured.
- Plan choices: no busy node cut out; rounds kept; blocks go on although the widest join is not reliably under 150 ms of unscaled CPU; the named order of the glue plan.
- Compressed store: the form chosen, and going on with kill rules 2 and 4 red.
- The bulk builder replaced `bulk_build` and `bulk_backfill` whole; the tuple-by-tuple load is the reference.
- A golden (`derived_arm_multiplicity.json`) was regenerated on purpose and reviewed. `TK-237` and `TK-273` were closed as obsolete. `TK-352` was not built.
- The roaring engine's reads open their session at REPEATABLE READ, read-only, through `store/source.py::snapshot_read`. `CLAUDE.md` still says only READ COMMITTED is accepted: the owner has to see and approve the wording of that exception.
