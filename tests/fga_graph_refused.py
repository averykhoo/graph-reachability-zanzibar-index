"""Fixtures in ``tests/fga_schemas/`` that the GRAPH index refuses today, by design (TK-311).

Directory-glob consumers (compile snapshot, schema-shape scoring, the boolean compile leg, ...)
compile every ``*.fga`` for the graph index. A fixture listed here is run by them as a POSITIVE
pin instead: it must raise the named error. Never an xfail, never a skip (the gate takes zero
skips).

EMPTY since TK-312 (2026-12-08): the one entry, ``confluence.fga`` (positive recursion through
a derived relation: ``page.can_view`` reads ``can_view from parent`` under ``and``), compiles
now that the delta processor solves a positive SCC as a least fixpoint, and it carries a
compiled-ruleset golden like every other fixture. The registry stays as the seam for the next
fixture that is refused by design; a consumer iterates it inside ONE test, never as an empty
``parametrize`` (an empty parametrize is a skip, and the gate takes zero skips).
"""
from zanzibar.schema import CyclicDerivedDependency  # noqa: F401  (named for the next entry)

GRAPH_REFUSED: dict = {}
