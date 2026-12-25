def ed(p,*prs):
    s=open(p).read()
    for a,b in prs:
        assert s.count(a)>=1,(p,a[:80]); s=s.replace(a,b,1)
    open(p,'w').write(s)
ed('formal/conformance/test_conformance_nary_strata.py',("""That is the only shape under which the leading `rel`
          term of `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill._live_keys_of` enumerates a
          name nothing else does""","""That is the only shape under which the public family
          itself names an object nothing else does: the leading `rel` term of
          `src/zanzibar/graphindex/processor.py::DeltaProcessor._live_keys_of`, and until 2026-12-25 of
          the bulk build's copy of it; the bulk build now goes through every object"""),
 ("""f"-- the bulk mirror's leading `rel` term is REACHED but never exclusive, so "
        f"this corpus does not discriminate it (TK92).""","""f"-- a builder that skips an object without tuples of its own would pass, so "
        f"this corpus does not discriminate it (TK92)."""))
ed('CLAUDE.md',("`Residue`). Offline bulk bootstrap for `build_index`: `bulk_build.py` + `bulk_backfill.py`.","`Residue`). Offline bulk bootstrap for `build_index`: `closure_stream.py` + `bulk_build.py`."))
ed('benchmarks/probe_r6_19_dup_eval.py',('"""R6-19 step (1)','"""HISTORICAL since 2026-12-25 (TK-28): it measures `bulk_backfill.py`, which is gone. To run it,\ncheck out a0832ad.\n\nR6-19 step (1)'))
p='benchmarks/profile_r6_write.py'; s=open(p).read()
i=s.index("    inst_n, inst_t, inst_c = _find(rows, func='_instances_of_type', file_frag='src/zanzibar/graphindex/bulk_backfill.py')"); j=s.index("# ---------------------------------------------------------------------------\n# Target: space")
s=s[:i]+"""    print(f'\\n  wall (profiled)       : {wall:.2f} s, constructor {report.constructor}')
    print('\\n' + table)
    return {'wall': wall}


"""+s[j:]
s=s.replace("        _cur, widx, _rs = build_index(session, 'src', index_store_id='idx', bulk=True)\n        return widx, nrows\n\n    (widx, ntup), stats, table","        return build_index(session, 'src', index_store_id='idx', bulk=True)\n\n    report, stats, table")
s=s.replace("""R6-13/14/15 live in `src/zanzibar/graphindex/bulk_build.py` + `bulk_backfill.py`, which are
    reached ONLY through `store.build_index(..., bulk=True)`.""","""The bulk build (`src/zanzibar/graphindex/bulk_build.py`), reached ONLY through
    `store.build_index(..., bulk=True)`. R6-13/14/15 were about functions of the builder that
    TK-28 replaced on 2026-12-25 (`docs/perf-round6-audit-2026-08.md` has their numbers), so this
    target prints the profile and gives no verdict.""")
s=s.replace("via build_index(bulk=True), scale={scale}   '\n            f'[R6-13, R6-14, R6-15]')","via build_index(bulk=True), scale={scale}')")
open(p,'w').write(s)
