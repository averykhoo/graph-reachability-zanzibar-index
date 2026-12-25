import re
def ed(p,*prs):
    s=open(p).read()
    for a,b in prs:
        assert s.count(a)>=1,(p,a[:80]); s=s.replace(a,b,1)
    open(p,'w').write(s)
N="``bulk_backfill.py`` left the tree on 2026-12-25 (TK-28): the bulk build no longer copies the\nprocessor, see ``src/zanzibar/graphindex/closure_stream.py``. What is said of it here was measured before."
ed('tests/test_reg_tk91_live_keys_repair.py',("(!) THE DUPLICATE IS PINNED ELSEWHERE, AND","NOTE 2026-12-25 (TK-28): the duplicate below is gone. "+N+"\n\n(!) THE DUPLICATE IS PINNED ELSEWHERE, AND"),("graphindex/bulk_backfill.py`` carries\nits own mirror.","graphindex/bulk_backfill.py`` carried\nits own mirror."))
ed('tests/test_ttu_tupleset_parent_types.py',("## Sabotage evidence (docs/sabotage-procedure.md",N+"\n\n## Sabotage evidence (docs/sabotage-procedure.md"),("``_stored_userset_subjects`` still carries a","``_stored_userset_subjects`` still carried a"),("exercises the ``bulk_backfill.py`` copies — that gap is now closed\n  elsewhere","exercises the bulk build — that gap is closed\n  elsewhere"))
ed('tests/test_backfill_enumeration.py',("(!) A PREDICTION OF THE TK78",N+"\n\n(!) A PREDICTION OF THE TK78"))
ed('tests/test_hypothesis.py',("(processor _reconcile step 2d +\n# bulk_backfill mirror) makes","(processor _reconcile step 2d,\n# and the bulk build) makes"))
ed('tests/test_bulk_build.py',("#      ⚠ WHY IT HAD TO BE ADDED. This gate was MEASURED BLIND","#      (`bulk_backfill.py` and the crossable loop of `bulk_build.py` were replaced by\n#      `closure_stream.py` on 2026-12-25, TK-28; the corpora stay, and that module's own\n#      sabotages are in `tests/test_tk28_streaming_build.py`.)\n#\n#      ⚠ WHY IT HAD TO BE ADDED. This gate was MEASURED BLIND"),
 ("first that reaches the I14 crossable-middle loop in `src/zanzibar/graphindex/bulk_build.py`.","first that needs crossable middles (I14): today\n#      `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._find_bridged_nodes`."),
 ("created by nothing but `bulk_build.py`'s crossable-shape loop (the","created by nothing but the builder's crossable-shape loop (the"))
ed('tests/test_tk126_ttu_target_name_collision.py',("""        # A recursive schema (TK-312: B_multi, D_self) cannot bulk-build; `build_index`
        # falls back to the incremental constructor for it, by design.
        recursive = bool(parse_openfga_schema(schema).compiled.sccs)
        assert (bulk.constructor, incr.constructor) == (
            'incremental' if recursive else 'bulk', 'incremental')
""","""        assert (bulk.constructor, incr.constructor) == ('bulk', 'incremental')
"""))
ed('formal/conformance/test_conformance_bulk_state.py',("""tuple snapshot to `src/zanzibar/graphindex/bulk_build.py`, which routes every tuple once,
computes closed-form path counts, runs the in-memory boolean backfill
(`bulk_backfill.py`) and bulk-INSERTs the final rows.""","""tuple snapshot to `src/zanzibar/graphindex/bulk_build.py`, which works the closure out
object by object with set operations (`closure_stream.py`, since TK-28, 2026-12-25; before
that an in-memory pass plus `bulk_backfill.py`) and writes the final rows."""),("and `bulk_backfill` must reproduce","and the bulk build must reproduce"))
ed('formal/conformance/test_conformance_remove.py',("""`src/zanzibar/graphindex/bulk_build.py` (one
# in-memory pass, closed-form path counts, `bulk_backfill.py`'s in-memory
# boolean Phase-D backfill, bulk INSERTs) —""","""`src/zanzibar/graphindex/bulk_build.py`
# (`closure_stream.py`: set operations object by object) —"""),
("compares equal, and `bulk_build.py` returns early on an empty node set, so an","compares equal, and `bulk_build.py` writes nothing for no tuples, so an"),
("""WHAT THIS COVERS THAT NOTHING ELSE DID. `bulk_build.py` /
    `bulk_backfill.py` were pinned""","""WHAT THIS COVERS THAT NOTHING ELSE DID (2026-09-20). The bulk build
    was pinned"""),
("which carries\n        `indirect_edge_count`, so Phase P's closed-form path counts ARE","which carries\n        `indirect_edge_count`, so the path counts ARE"),
("* **Six paths the bulk constructor never takes on this input class.**\n","* **Six paths the bulk constructor never takes on this input class**\n        (the constructor until 2026-12-25; the present one's rules are\n        broken one by one in `tests/test_tk28_streaming_build.py`).\n"),
("f'`bulk_build` returns early on an empty node set, so the state '","f'`bulk_build` writes nothing for no tuples, so the state '"),
("f'`bulk_backfill.py` is the half of the bulk constructor this arm '","f'the boolean half of the bulk constructor is what this arm '"))
ed('formal/conformance/backends.py',("(`src/zanzibar/graphindex/bulk_build.py`: one in-memory pass, closed-form path counts,\n    in-memory boolean backfill, bulk INSERTs)","(`src/zanzibar/graphindex/bulk_build.py`: the closure object by object, as sets, then\n    the final rows)"))
ed('src/zanzibar/store/build.py',("""Materializes a graph index for an EXISTING tuple store: capture the log watermark,
bulk-load the ``RelationTuple`` snapshot through the rewrite fan-out, run the delta
processor's ``backfill()`` (the bulk path), and set the cursor to the watermark.
""","""Materializes a graph index for an EXISTING tuple store: capture the log watermark, work the
whole closure of the ``RelationTuple`` snapshot out and write it, and set the cursor to the
watermark.
"""),("""    ``bulk`` (default True) constructs the final pre-backfill state directly via
    ``zanzibar.graphindex.bulk_build`` -- one in-memory pass + bulk INSERTs -- instead of replaying
    every routed triple through the incremental ``widx.add_tuple``. ``bulk=False`` keeps
    that per-tuple loop; it produces the same state, more slowly. Everything else (guards, backfill,
    watermark re-check, cursor) is shared by both paths.
""","""    ``bulk`` (default True) works the final state out with set operations, object by object, and
    then writes it (``zanzibar.graphindex.bulk_build``): on PostgreSQL with ``COPY``, inside
    this transaction. Every schema the index accepts is built this way, recursive ones too. Its
    memory grows with the tuples and the names, not with the pairs; the pairs wait in a temporary
    file (Python's ``tempfile``) until they are written. ``bulk=False`` replays every tuple
    through the incremental ``widx.add_tuple``; it produces the same state, much more slowly.
    Everything else (guards, watermark re-check, cursor) is shared by both paths.
"""))
