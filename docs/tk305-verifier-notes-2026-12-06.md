# TK-305 -- TK-185 verifier notes: five small honest cleanups

FROZEN 2026-12-06 (session 2026-12-05c): TK-305, TK-185 closed; below, the plan as it stood

**ACTIVE-PLAN, opened 2026-12-06 -- the body is provenance, not a living status.** Live state is
the task row (`context-engine task show TK-305`). Corrections append dated at the top; freeze when
TK-305 closes. Labels: READ = first-hand in this tree, REASONED = inferred, UNVERIFIED = not run.
Rulings: arbiter (claude-fable-5) 2026-12-06, PROVISIONAL. Builder: claude-code/claude-sonnet-5-5.

## Correction to the batch plan (READ)
The batch plan's "the `wildcard.py` content pin is moved on purpose" is MOOT. The pin
(`formal/correspondence_anchor_pin.txt`, `WildcardIndex.check`) hashes `ast.unparse` of the def
with its docstring stripped (`formal/conformance/claim_rot.py::_py_body` / `_strip_docstring`), so a
`#` comment never reaches it; `tests/test_claim_rot_gate.py::test_B_comment_and_docstring_edits_do_not_move_the_pin`
pins that. After the item-2 edit `claim_rot --check` is rc=0 ("554/554 bodies match") with NO
`--generate`. No pin file changed.

## Item 1 -- `'...'` lookup-filter asymmetry: (B) document + pin (READ)
- `Store.lookup(relation='...')` is refused (`refuse_undeclared_filter(..., bare=False)`, pinned by
  `tests/test_tk185_read_refusals.py::test_lookup_filter_messages`); `SetEngine.filter_result` admits
  `'...'` (`bare=True`) because it filters `lookup_reverse` results too. `WildcardIndex.filter_result`
  stays lenient by design.
- Change: one paragraph in `SetEngine.filter_result`'s docstring (no task ids, no paths); a pin in
  `test_legal_lookups_still_answer`: forward `filter_result(lookup('...','user','alice'),'doc','...')`
  has empty `node_ids`, `markers`, `excluded_node_ids`, `implicit_keys`. 0 new collected tests.
  `Store.lookup`'s docstring not touched (optional in the brief).
- Sabotage (READ, run): `bare=True` -> `bare=False` in `SetEngine.filter_result`:
  `test_legal_lookups_still_answer` RED, rc=1, `zanzibar.schema.errors.UndeclaredTypeOrRelation:
  filter_result(): predicate='...' names an undeclared relation user#...: type 'user' declares no
  relations`, at test line 421 (the pre-existing reverse assertion, which fires first). The new
  forward assertion sits after it, so it is NOT independently shown red by this single flip; it
  guards the "empty, not refused" half (a future change that made forward `'...'` raise or match
  something would fail it). Independent sabotage READ by the verifier 2026-12-06 (.scratch/2026-12-05c/b305/verdict.md): with a mutant that skips the filter for the bare predicate, only the new line fails ("assert not ({1, 3, 5, 6})").
- Equivalence: refusal-only difference, no permission answer differs.

## Item 2 -- stale `WildcardIndex.check` comment (READ)
`#` comment in `WildcardIndex.check` now says: matches the oracle on undeclared names (False); the
set engine and Store refuse them since TK185 (`UndeclaredTypeOrRelation`); this index stays lenient
(pinned by `tests/test_tk185_read_refusals.py::test_wildcard_index_stays_lenient`). No test (a grep
on comment text is the weakest durability). Evidence: `claim_rot --check` rc=0.

## Item 3 -- `result_keys` check-order sentence (READ)
Added to `SetEngine.result_keys` and `Store.result_keys` docstrings: a key is `(type, name,
predicate)` but `check` takes `(subject_predicate, subject_type, subject_name, ...)`; for key
`(t, n, p)` call `check(p, t, n, ...)`. Same words as the runtime hint in
`schema/readcheck.py::refuse_undeclared_subject`. No new test; docstring scanners
(`test_tk123_no_internal_refs`, `test_tk169_public_docstrings`) pass. Neither method is an anchor.

## Item 4 -- `ensure_schema` ran no `require_shapes` on an existing row (READ)
- Fix: first statement of `store/schema_io.py::ensure_schema` is
  `object_wildcard_shapes = require_shapes('ensure_schema', object_wildcard_shapes)`.
- Test: `tests/test_tk147_owc_shape_refusal.py::test_ensure_schema_checks_the_callers_shapes_on_an_existing_row`,
  3 params (`triple`, `bare-string`, `dict`): the class on an existing row equals the class on a fresh
  store and is not `SchemaMismatch`. +3 collected (105 -> 108 in that module).
- Observed classes (READ, run 2026-12-06; the row's "TypeError for dict" was wrong):
  `triple` -> `TypeError` ("ensure_schema(): object_wildcard_shapes entry ['doc','viewer','x'] is not a
  (type, relation) pair of strings ..."); `bare-string` -> `TypeError` ("... must be a set of (type,
  relation) pairs ... not str 'doc'"); `dict` -> `ShapeNoLongerAccepted` ("entry 'doc' is not a (type,
  relation) pair of strings"). The fresh path message names `ensure_schema()` (TypeError) or the compiler pair message (dict); the class matches. `save_schema()` appears only when the new line is removed.
- Sabotage (READ, run): delete the new line -> rc=1; `bare-string` and `dict` RED (output truncated to
  first lines; `triple` also seen RED by the verifier): `assert <class SchemaMismatch> is <class
  TypeError>` with `SchemaMismatch("explicit schema for store 'ok' disagrees with its persisted
  schema: object_wildcard_shapes [('c',), ('d',), ('o',)] != [('doc', 'viewer')]; ...")`, and for dict
  `... is <class ShapeNoLongerAccepted>` with `[('d', 'o', 'c')] != ...`. Line restored.
- Interaction: the persisted-shape paths (`test_reopening_a_0_0_5_store...`) still pass (the module and
  `test_tk137`, `test_connectedstore_schema`, `test_tk136`, `test_tk153`, `test_tk123_top_level` all green).

## Item 5 -- `expand` names `o_type`/`o_name`: (5c) no code change (READ)
`SetEngine.expand(self, relation, o_type, o_name, memo=None)` calls `require_parts('expand',
('relation','o_type','o_name'), ...)`, so "expand(): o_type must be a str" names the method's OWN
parameters, correct for that signature. 5a (`_REVERSE_LONG`) would name `object_type`, a keyword
`SetEngine.expand` refuses; 5b buys wording for a content-pin regen (`SetEngine.expand`) and a lean
rerun. The user-facing `Store.expand` already parses through `lookup_reverse_args('expand', ...)` and
so already says `object_type` / `object_name` (READ in the plan; not re-run). The wildcard.py pin does
not move (see correction above); no pin moves anywhere.

## Fast checks (2026-12-06, interpreter of the repo env)
10 modules named in the brief: 356 passed rc=0; `claim_rot --check` rc=0. Full gate NOT run. Not
committed. Records owed: PROVISIONAL decisions for items 1 and 5; row comment correcting the
acceptance line (items 2/3 "documented, no pin"; pin move moot).
