# TK-356 step 1: a group as the subject reads the stored answer

FROZEN 2026-12-27 (session 2026-12-26a): TK-356 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-356. Freeze when the row closes.

**2026-12-27, after the independent check** (corrections; the text below is already corrected):
`_usersets_to_decide` checked every entity of a moved type, so "who can see this" grew with the store (the check:
1,005 checks and 1.6 to 2.7 s for a 5-page cycle among 1,000 pages, against 0.02 to 0.05 s before). The walk down
the object's plan is back, as a stack and not a recursion, and only its finds of a moved shape are checked.

Labels: **RUN** (executed, literal numbers), **READ** (first-hand in the code), **REASONED** (argued, not run).
The design is `docs/tk356-stored-group-answers-2026-12-27.md`; its section 1 is wrong as written, and the build
follows the repair in `docs/evidence/tk356-stored-group-answers-2026-12-27/check/README.md`.

## What was built (READ)

Reads only: no table, no stored row and no write path changed.

- `schema/selfmoves.py::UsersetMoves`: from the AST, per userset shape `(T, p)`, the keys on which "`T:o#p` is a
  member of itself" can change the answer: on the subject's own object, or on any object. Each shape is worked out
  once, on first use. `compile_ruleset` puts it on `SchemaInfo.userset_moves`.
- When unsure it says "moved": a shape the schema does not declare, and a `SchemaInfo` without the analysis, are
  evaluated as before.
- `graphindex/wildcard.py`: `::WildcardIndex._check_derived` reads the residue for a userset except on moved keys.
  `::_self_lookup` lists the stored answers and corrects them by `check` on its own object and on moved keys;
  a refused key is removed. `::_self_reverse_derived` decides `::_usersets_to_decide` only.
- `::_userset_candidates` (REASONED superset): the usersets the object's operands are reached by, under the
  self-relation, recursing through derived operands, stored usersets and parents with a stack. A userset whose
  answer differs from the stored one is reached by some operand or is one of the walked keys. It runs only when a
  shape can move on other objects for the key asked. It replaces the recursive `_derived_reverse_candidates`.
- What it cannot bound: a grant to every group (`[g:*#m]`) and a parent that is every folder (`[folder:*]`) make
  every such entity a candidate; there the answer itself covers them all. The forward `lookup` of a moved shape
  still checks every entity of the moved types, as before this change.
- `::_residues_that_can_grant` and `pairreads.py::_grants`: a userset needs the rows with a star and those
  `ResidueRef` says record it, not every row with a `upos`. A missing `ResidueRef` row could only deny.
- `lookup_bitmap` of a userset numbers node ids like a person's (`::_forward_ordinals`), and falls back to the names
  path when it is allowed on an object that has no node.

## Why the answer is the same (REASONED, from the check's proof; RUN by the tests)

The rule adds one fact. Another key can differ only if it reads a differing key, and a grant or parent that names
the subject itself is true with and without it. The analysis is the closure of that, forgetting names. The stored
residue is the answer without the rule. **Not proven in Lean**; `formal/CORRESPONDENCE.md` section 7.5 item 5.

## Tests (RUN)

`tests/test_tk356_group_reads.py`; the sabotage runs are in its docstrings.

- The check's counterexamples (A, B, C, the second fault) on rows and sets: check, both lookups, filtered, names.
- The exhaustive two-type family, every tuple set of up to 2 tuples, with the old exemption planted as a
  permanent test. Bound 3 was NOT run here; the check ran it (its README).
- Random schemas, soundness of the analysis; random worlds on the index against the oracle, rows and sets.
- The stored residue against the oracle with the rule switched off, over adds, removes and a rebuild.
- The pinned pairs of the shipped schemas (equal to the check's `vlib.py::Mine`, RUN once by script).
- Confluence: a page chain 1,000 long and 8 pages that are all parents of each other. Statement pins.
- A recursive moved key: 40 deep answers, 400 deep raises `RecursionError` (TK-384).

- Who a listing must decide, one world per way the walk finds a userset, and a check and statement count that is
  the same at 8 and at 60 pages (RUN). Each way broken once goes red.
- A soak outside the gate (RUN 2026-12-27, SQLite): `lookup_reverse` of every userset against the oracle on random
  worlds; the counts are on the row's report.

## Measurements

Full-size Jira, sets form, `/var/tmp/tk367full/jira.sets` opened `mode=ro&immutable=1`, SQLite, 4 shared cores
(load about 4), one run each (RUN). MB is peak RSS over the process before the call. Before this change the same
lookups for a group asked one `check` per derived object, at least 2,000,000 of them (hours; TK-379's run, not
repeated).

| subject `#member` | call | seconds | statements | MB | answers |
|---|---|---|---|---|---|
| `group:g19` | `Store.lookup` whole | 0.8 | 5 | 120 | 1,268 |
| `group:g19` | `Store.lookup`, `ticket` `can_view` | 2.3 | 3 | 50 | 0 |
| `group:g0` | whole | 0.8 | 5 | 119 | 736 |
| `organization:J` | whole | 7.3 (+12 names) | 5 | 1,061 | 2,329,571 |
| `organization:J` | `ticket` `can_view` | 6.7 (+5 names) | 3 | 475 | 904,371 |
| `organization:J` | `lookup_bitmap`, `ticket` `can_view` | 11.1 | 5 | 475 | 904,371 |

With the earlier condition (every row with a `upos`) a small group's lookup took 5 to 6 s and 510 MB to 1 GB.
"Who can see" one ticket: 0.1 to 0.2 s, 12 statements, 1,005 answers; the organisation's `check` on it 2 ms,
3 statements.

The `ticket` filter is slower than the whole lookup for a small group: its statement walks the residues of the
type to find the starred ones (REASONED, not profiled).

## Left, and what is uncertain

- Wrong ALLOW: the analysis is argued and tested, not proven. It is the one thing to attack.
- A recursive moved key still recurses through data, and exponentially on a dense cycle, as before (TK-384). No
  shipped schema was run into it; Confluence's moved keys are on spaces and page restrictions.
- A moved key's forward `lookup` is still one `check` per entity, and its `lookup_reverse` one per candidate
  userset (step 3, stored cross answers, not built).
- Full-size Confluence was not built or measured.
- `lookup_reverse_bitmap` of a userset still goes through `lookup_reverse`.
- `lookup` of a userset still has up to two unverified-on-third-try reads (`::_read_once`, TK-355), as before.
