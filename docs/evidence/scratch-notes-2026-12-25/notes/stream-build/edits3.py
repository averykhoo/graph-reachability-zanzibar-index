import re
def ed(p,*prs):
    s=open(p).read()
    for a,b in prs:
        assert s.count(a)>=1,(p,a[:80]); s=s.replace(a,b,1)
    open(p,'w').write(s)
p='formal/CORRESPONDENCE.md'
s=open(p).read()
i=s.index("* **P13 — bulk closure builder for `build_index`"); j=s.index("* **One outbox row for a whole build")
s=s[:i]+"""* **P13, R4-BF, N18 — the bulk constructor of `build_index` is a second, unmodeled constructor of the
  same state. Rewritten 2026-12-25 (`TK-28`):** `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder` works the
  closure out, `src/zanzibar/graphindex/bulk_build.py::bulk_build` writes it. It replaced the in-memory builder
  of 2026-07-15 and its `bulk_backfill.py`. **No Lean definition describes it, before or
  after**, so no Lean change is owed; the modeled algorithms (`pathCount_addEdge`, the reconcile, the
  cascade) still run for every online write. How it relates to what is modeled:
  - *Path counts.* `P(a,b) = m(a,b) + Σ_v m(a,v)·P(v,b)`, T4's closed form, evaluated one object at a
    time over whole sets, the counts in binary (`src/zanzibar/graphindex/closure_stream.py::add_planes`,
    `::times`). READ against the formula, not proved.
  - *Booleans.* The compiled plan tree as union, intersection and difference
    (`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._compile`), not the subject-by-subject reconcile; then the
    canonical split into edges, stars, `neg` and `upos` (`::ClosureBuilder._split`).
  - *Recursion.* Inputs first; a real data cycle as a least fixpoint
    (`::ClosureBuilder._solve_cycle`), in the steps of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_cycle` so that residue versions agree. Until this date
    `build_index` took the tuple-by-tuple load for a recursive schema.
  - *Crossable middles (I14)*: `::ClosureBuilder._find_bridged_nodes`, the counterpart of
    `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles`.
  **The nets.** `tests/test_tk28_streaming_build.py`: random worlds against the tuple-by-tuple load, all
  rows with path counts, versions and reference counts, over both kinds of set, and each rule above
  broken once. `tests/test_bulk_build.py`: the hand-written worlds, with the I1-I13 checker
  and an oracle grid. And the one Lean-anchored net,
  `formal/conformance/test_conformance_bulk_state.py::test_state_bulkbuild_vs_pythongraph` (since 2026-09-06, `P17`):
  the bulk-built DIRECT multigraph, derived flags and residues over the `GRAPH_FRAGMENT` corpora
  against the write-by-write state and the zcli dump. Its projection never reads
  `indirect_edge_count`, so the path counts are pinned by the first two only.
"""+s[j:]
s=s.replace("""with the bulk twin in
  `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill._stored_tupleset_subjects`. Neither""","""with the bulk build's in
  `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._compile_ttu` (since 2026-12-25). Neither""")
s=s.replace("""Both mirrored into
  `src/zanzibar/graphindex/bulk_backfill.py`.""","""The bulk build promotes likewise
  (`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._build_boolean`).""")
s=s.replace("""`src/zanzibar/graphindex/bulk_build.py::bulk_build` applies the
    same bound.""","""`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._refuse_overflow` applies the
    same bound in the bulk build.""")
open(p,'w').write(s)

ed('formal/ARCHITECTURE.md',("""6. **Bulk build / bulk backfill — a second, unmodeled constructor of index state, and it
   is the DEFAULT path.** `src/zanzibar/graphindex/bulk_build.py` (P13/N18) and
   `src/zanzibar/graphindex/bulk_backfill.py` (R4-BF) build the final index state **directly** — one
   in-memory closure pass + bulk INSERTs, T4's closed form evaluated in closed form —
   instead""","""6. **Bulk build — a second, unmodeled constructor of index state, and it
   is the DEFAULT path.** `src/zanzibar/graphindex/closure_stream.py` and
   `src/zanzibar/graphindex/bulk_build.py` (rewritten 2026-12-25, `TK-28`) build the final index state **directly** —
   object by object with set operations, T4's closed form evaluated in closed form —
   instead"""),("""   Its net is the Python-vs-Python differential identity gate
   (`tests/test_bulk_build.py`, every""","""   Its net is the Python-vs-Python differential identity gate
   (`tests/test_tk28_streaming_build.py`, random worlds, and `tests/test_bulk_build.py`, every"""),
("pinned only by `tests/test_bulk_build.py`). The scope","pinned only by those two). The scope"))
p='formal/FINAL_REVIEW.md'; s=open(p).read()
a="""6. **Bulk build / bulk backfill — a second, unmodeled constructor of index
   state, and it is the DEFAULT.** `src/zanzibar/graphindex/bulk_build.py` (P13/N18) and
   `src/zanzibar/graphindex/bulk_backfill.py` (R4-BF) construct the final pre-backfill and
   post-backfill index state **directly** — one in-memory closure pass +
   bulk INSERTs, T4's closed form computed in closed form rather than
   incrementally —"""
assert a in s
s=s.replace(a,"""6. **Bulk build — a second, unmodeled constructor of index
   state, and it is the DEFAULT.** `src/zanzibar/graphindex/closure_stream.py` and
   `src/zanzibar/graphindex/bulk_build.py` (rewritten 2026-12-25, `TK-28`) construct the final
   index state **directly** — object by object with set operations, T4's closed
   form computed in closed form rather than incrementally —""")
i=s.index("   bulk builder's materialized closure (Phase-P path counts"); j=s.index("   The Python-vs-Python identity gate remains as a second net")
s=s[:i]+"""   bulk builder's materialized closure (path counts, pure-indirect rows)
   is outside that module's reach and is pinned by `tests/test_tk28_streaming_build.py`
   (random worlds, both databases, each rule of the builder broken once) and
   `tests/test_bulk_build.py`. What the conformance module does not cover: remove
   histories, the outbox (one `SNAPSHOT` row per build; the Lean dump has no outbox
   channel), and bridges and I14 crossable middles, which no `GRAPH_FRAGMENT` corpus
   reaches; the two test modules above cover those against the tuple-by-tuple load.
"""+s[j:]
open(p,'w').write(s)
ed('formal/SEMANTICS.md',("""- **No Lean model of the bulk build / bulk backfill constructor**
  (`src/zanzibar/graphindex/bulk_build.py` + `src/zanzibar/graphindex/bulk_backfill.py`)""","""- **No Lean model of the bulk build constructor**
  (`src/zanzibar/graphindex/closure_stream.py` + `src/zanzibar/graphindex/bulk_build.py`)"""),("(`tests/test_bulk_build.py`).","(`tests/test_tk28_streaming_build.py`, `tests/test_bulk_build.py`)."))
ed('docs/architecture/overview.md',("""  bulk_build.py          P13/N18 bulk closure builder for build_index (offline
                         bootstrap fast path): direct in-memory closure construction
  bulk_backfill.py       R4-BF in-memory Phase-D boolean backfill used by bulk_build
""","""  closure_stream.py      ClosureBuilder: the whole closure from the tuples, object by
                         object, with set operations (no SQL)
  bulk_build.py          build_index's bulk path: feeds ClosureBuilder and writes the rows
"""))
ed('docs/spec-deviations.md',("an in-memory SCC solve for the bulk path is a later row.","an in-memory SCC solve for the bulk path is a later row."),("""---

## 2026-12-25 — `TK-349`: a recursive component""","""---

## 2026-12-25 — `TK-28`: the bulk build is one builder over sets, and takes recursive schemas

`src/zanzibar/graphindex/closure_stream.py` and a new `src/zanzibar/graphindex/bulk_build.py` replace the in-memory builder (P13, N18) and
`bulk_backfill.py` (R4-BF). Same rows as the tuple-by-tuple load, `bulk=False`, which stays as the reference. **Two entries of
2026-12-08 below no longer hold:** `build_index` does not fall back for a recursive schema, and `bulk_build` does not refuse one.
One line moved in the processor: `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_cycle` starts from the keys of a data cycle in
sorted order, so that a residue's `version` (how often it changed on the way) is the same whichever builder made it; answers do not
depend on it. Design, measurements, limits: `docs/tk28-streaming-builder-2026-12-25.md`.

---

## 2026-12-25 — `TK-349`: a recursive component"""),
("`tests/test_tk312_scc_cascade.py::test_bulk_build_refuses_a_recursive_schema_called_directly`.\n","`tests/test_tk312_scc_cascade.py::test_bulk_build_refuses_a_recursive_schema_called_directly`.\n> **2026-12-25 (`TK-28`):** no longer: it builds one. See the entry of that date.\n"))
ed('userdocs/reference/api/store.md',("""   ``bulk=True`` (the default) builds the index state in one in-memory pass and writes it
   with bulk inserts. ``bulk=False`` replays the tuples one at a time through the
   incremental write path. The resulting index is the same either way.
""","""   ``bulk=True`` (the default) works the whole index out first and then writes it, on
   PostgreSQL with ``COPY``. It takes every schema the graph index supports. Its memory grows
   with the number of tuples and names, not with the size of the index, but it needs room for a
   temporary file (Python's ``tempfile`` picks the place; it is deleted when the build ends).
   ``bulk=False`` replays the tuples one at a time through the incremental write path. The
   resulting index is the same either way.
"""))
ed('userdocs/how-to/bulk-load-adopt.md',("""(the default, one in-memory pass
and bulk inserts)""","""(the default: the whole index is
worked out first, then written)"""))
ed('userdocs/explanation/assurance.md',("construct the index in one pass by default rather\n  than write by write.","work the whole index out at once by default rather\n  than write by write."))
