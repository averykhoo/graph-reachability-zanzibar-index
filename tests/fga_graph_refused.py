"""Fixtures in ``tests/fga_schemas/`` that the GRAPH index refuses today, by design (TK-311).

Directory-glob consumers (compile snapshot, schema-shape scoring, the boolean compile leg, ...)
compile every ``*.fga`` for the graph index. A fixture listed here is run by them as a POSITIVE
pin instead: it must raise the named error. Never an xfail, never a skip (the gate takes zero
skips).

``confluence.fga``: positive recursion through a derived relation (``page.can_view`` reads
``can_view from parent`` under ``and``): ``CyclicDerivedDependency`` from
``schema/boolean.py::_stratify``. TK-312 lifts the refusal; when it does, delete the entry (the
derived-partition test ``tests/test_tk311_atlassian_fixtures.py::
test_graph_refused_registry_is_exactly_the_refused_fixtures`` goes red until you do).
"""
from zanzibar.schema import CyclicDerivedDependency

GRAPH_REFUSED = {'confluence.fga': CyclicDerivedDependency}
