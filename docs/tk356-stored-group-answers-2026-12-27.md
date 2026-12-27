# TK-356: stored final answers for group subjects

> **ACTIVE-PLAN**, 2026-12-27, row TK-356, owner principle DEC-45. Freeze when the row closes.

Labels: **MEASURED** (run, numbers literal), **READ** (first-hand in code), **REASONED** (argued, not run).
Base commit `bb10407`. Code of the prototype: `docs/evidence/tk356-stored-group-answers-2026-12-27/`.

## Recommendation

Not written yet. Work in progress.

## 1. Start point (READ 2026-12-27)

- A concrete userset subject `T:o#p` on a derived relation is answered by live evaluation:
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived` -> `::_derived_read_eval`.
- `::_self_lookup` asks one `check` for every derived key of every object.
- `::_self_reverse_derived` asks one `check` for every candidate userset.
- The processor stores the answer **without** the self rule (`processor.py::_EvalContext`, `reflexive=False`),
  in `Residue.upos`, or `stars` minus `neg`.
- The rule (tests/oracle.py, `Oracle.check.sat`): `T:o#p` is a member of node `(T, o, p)`, outside the rewrite.
