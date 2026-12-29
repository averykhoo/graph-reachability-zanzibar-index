"""Every statement a write of the graph index makes on the stored pairs is made by
``graphindex/pairstore.py`` (TK-366), and every read there is corrected by, or preceded by the
sending of, what waits in the write's memory. A read that misses a waiting change lets a
revoked grant go on allowing.

Two censuses, one of the source and one of the statements that run, each with a floor, and a
differential of every overlay read before and after a send.

SABOTAGE, 2026-12-26, each applied to the source, run on SQLite, and reverted; the failing
test and its first ``E`` line. ``reads`` is ``test_every_read_sees_what_waits[rows]``, ``bound``
is ``test_the_largest_count_and_the_path_bound_see_what_waits[rows]``.

In ``overlay.py``, without ``self.send()`` before the database is asked (``reads``):
``AssertionError: ('waiting', 'paths_into', 1)``, ``('waiting', 'paths_out', 1)``,
``('waiting', 'direct_degrees', 50000)``. The correction by what waits left out of
``held_directly``, ``size_into``, ``names_reached``: ``('waiting', 'held_directly', 50000)``,
``('waiting', 'sizes', 50000)``, ``('waiting', 'reached', 50000)``.

``send`` not clearing an answer of the database (``reads``): ``reached``
``('sent, still held', 'reached', 50000)``, ``out_direct`` ``('sent, still held',
'held_directly', 50000)``, the sizes ``('sent, still held', 'sizes', 50000)``.

In ``pairstore.py``: ``direct_touching`` one-ended ``('waiting', 'direct_degrees', 50000)``;
``sizes`` without its later statements ``('waiting', 'sizes', 50000)``; ``direct_sums_out``
summing path counts ``('waiting', 'held_directly', 50000)``; the ``derived`` flag left out of
what ``send_stored`` compares ``('derived', 'sizes', 50000)``; ``largest_paths`` reading one
chunk of objects (``bound``): ``AssertionError: 2`` (the place of the largest pair). ``core.py::_check_path_counts`` asking
``largest_stored`` without ``send`` (``bound``): ``Failed: DID NOT RAISE PathCountExceeded``.

``read_sizes`` counting ``iter_pairs``: ``reads`` with ``('sent to answer', 'sizes', 50000)``
and the holder census with ``assert {'RowPairs', 'iter_pairs'} == {'RowPairs'}``.
``core.py::_remove_node_unsafe`` asking ``m.pairs``: the holder census.

2026-12-27, the same census (``test_only_the_overlay_holds_the_pair_reader``). ``processor.py``
building its own ``RowPairs``: ``AssertionError: ['graphindex/processor.py']``. ``overlay.py``
with ``from .pairstore import iter_pairs``: ``AssertionError: assert {'module', 'names'} ==
{'module'}``. ``processor.py`` calling ``core.reached_names``: ``AssertionError:
['graphindex/processor.py']``.

2026-12-27, reads of many ids together (``reads`` / ``bound``). ``core.rows_by_id`` losing the
last id of a full chunk, or stopping after the first chunk: ``('waiting', 'held_directly',
50000)``; ``rows_of_block`` reading only the last chunk of objects: ``('waiting', 'pair',
50000)``; ``sizes`` ending a chunk early: ``('waiting', 'sizes', 50000)``; ``largest_paths`` keeping only the later
chunk, or skipping the first: ``bound``, ``AssertionError: 0``. ``direct_touching`` or ``direct_sums_out``
counting rows for edges: ``('waiting', 'direct_degrees', 50000)`` and ``('sent, still held',
'held_directly', 50000)``. ``send_new`` dropping the flag of a new pair: ``('derived, new',
'sizes', 50000)``. ``pairstore._edge`` in
the overlay, and ``E2 = Edge`` in ``core.py``: both censuses, ``AssertionError:
['graphindex/core.py::ReachabilityIndex._check_path_counts']`` for the second.

A statement on the table issued by ``Overlay.largest_stored``: both censuses,
``AssertionError: ['graphindex/overlay.py::Overlay.largest_stored']`` and ``AssertionError:
select count(*) from zanzibar_edge``. One in ``change_direct`` with the name spelt in two
halves, which the source census cannot see: ``AssertionError: select 1 from zanzibar_edge
limit 1``. ``nodes_died`` not called: ``born [1, 2, 3, 4, 5] are gone, live [] were never
told``; ``nodes_born`` not called: ``born [] are gone, live [9, 13, 14, 19, 20] were never
told``.
"""
from __future__ import annotations

import ast
import random
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import event, select
from sqlmodel import Session

from tests.dbengine import shared_engine
from tests.test_tk349_scope_fuzz import _batch, _draw
from tests.test_tk365_pairstore import _paths
from zanzibar.graphindex import core, overlay, pairstore
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.pairstore import RowPairs
from zanzibar.graphindex.pairwrites import SetWrites
from zanzibar.schema import (AdmissionRejected, PathCountExceeded, UnsupportedByGraphIndex,
                             parse_openfga_schema)
from zanzibar.store import Store

_SRC = Path(pairstore.__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# the source: who names the pair table
# --------------------------------------------------------------------------- #

#: Every function outside ``pairstore.py`` that may name the pair table or its class, and why.
ELSEWHERE = {
    'graphindex/__init__.py::<module>': 'exports the class',
    'graphindex/bulk_build.py::<module>': 'import; the offline builder, no write call',
    'graphindex/invariants.py::<module>': 'import, for the two below',
    'graphindex/processor.py::<module>': 'import, for the one below',
    'graphindex/wildcard.py::<module>': 'import, for the five below',
    'store/build.py::<module>': 'import, for the one below',
    'graphindex/checkreads.py::<module>': 'import, for the two below',
    'graphindex/checkreads.py::_any_row_statement': 'a check outside a write, no write call',
    'graphindex/checkreads.py::_derived_statement': 'likewise',
    'graphindex/bulk_build.py::PairRows': 'the offline builder',
    'graphindex/bulk_build.py::PairRows.write': 'the offline builder',
    'store/build.py::rebuild_index': 'deletes a whole index before a rebuild',
    'graphindex/core.py::<module>': 'import; the classes a savepoint rollback expires',
    'graphindex/core.py::reached_names': "the statement of ``RowPairs.reached``, its only caller",
    'graphindex/core.py::ReachabilityIndex._usersets_from_rows': 'a lookup, no write',
    'graphindex/core.py::ReachabilityIndex._pair_count': 'the rows statement of a check by id, no write',
    'graphindex/core.py::ReachabilityIndex._far_ends': 'the rows statement of a lookup by id, no write',
    'graphindex/core.py::ReachabilityIndex.check_reachable_by_id':
        'reads the overlay inside a write call; the statement is for a check outside one',
    'graphindex/core.py::ReachabilityIndex.direct_edge_exists_by_id': 'likewise',
    'graphindex/core.py::ReachabilityIndex.lookup_reachable': 'likewise',
    'graphindex/core.py::ReachabilityIndex.lookup_reverse': 'likewise',
    'graphindex/processor.py::DeltaProcessor._direct_incoming_rows': 'likewise',
    'graphindex/wildcard.py::WildcardIndex._forward_rows': 'a lookup, no write',
    'graphindex/wildcard.py::WildcardIndex._matching_rows': 'a lookup, no write',
    'graphindex/wildcard.py::WildcardIndex._reached_rows': 'a lookup, no write',
    'graphindex/wildcard.py::WildcardIndex._reverse_rows': 'a lookup, no write',
    'graphindex/invariants.py::ParanoiaGuard._record_edge_flips': 'watches flushes; no statement',
    'graphindex/invariants.py::ParanoiaGuard._watch_edge_writes': 'watches statements; makes none',
}


#: the pair table's class and the module's own handles on the table
_TABLE = ('Edge', '_edge', '_PAIR')


def _naming(path: Path, source: str) -> set[str]:
    """``path::qualified function`` of every mention of the pair table or ``Edge``: by name, as
    an attribute of a module (``pairstore._edge``), in an import, or through another name that
    this module gave to one of these."""
    tree = ast.parse(source)

    def table(node: ast.AST) -> bool:
        if isinstance(node, ast.Attribute):
            return node.attr in _TABLE or (node.attr == '__table__' and table(node.value))
        return isinstance(node, ast.Name) and node.id in names

    names = set(_TABLE)
    for _ in range(3):                                  # a name for a name for the table
        for node in ast.walk(tree):
            if isinstance(node, ast.alias) and node.name in _TABLE and node.asname:
                names.add(node.asname)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None \
                    and table(node.value):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names |= {t.id for t in targets if isinstance(t, ast.Name)}
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                  and isinstance(n.body[0], ast.Expr)}
    found: set[str] = set()

    def walk(node: ast.AST, inside: str) -> None:
        for child in ast.iter_child_nodes(node):
            here = inside
            if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                here = f'{inside}.{child.name}' if inside else child.name
            if ((isinstance(child, (ast.Name, ast.Attribute)) and table(child))
                    or (isinstance(child, ast.alias) and child.name in _TABLE)
                    or (isinstance(child, ast.Constant) and isinstance(child.value, str)
                        and 'zanzibar_edge_v2' in child.value and id(child) not in docstrings)):
                found.add(f'{path.as_posix()}::{inside or "<module>"}')
            walk(child, here)
    walk(tree, '')
    return found


def _census(extra: str = '') -> set[str]:
    found: set[str] = set()
    for path in sorted(_SRC.rglob('*.py')):
        rel = path.relative_to(_SRC)
        if rel.as_posix() in ('graphindex/models.py', 'graphindex/pairstore.py'):
            continue
        source = path.read_text(encoding='utf-8')
        if rel.as_posix() == 'graphindex/overlay.py':
            source += extra
        found |= _naming(rel, source)
    return found


def test_only_the_listed_functions_name_the_pair_table():
    """``ELSEWHERE`` is an upper bound: a new name outside the module is red. The write's own
    modules (``overlay.py``, ``blocks.py``) name it nowhere."""
    found = _census()
    assert not found - set(ELSEWHERE), sorted(found - set(ELSEWHERE))
    assert len(found) >= 8                               # not vacuous: the census finds them
    assert not [f for f in found if f.startswith(('graphindex/overlay', 'graphindex/blocks'))]
    # the census sees each way of naming the table
    for bare in ('def f(m):\n    return pairstore._edge.c.id\n',
                 'from .pairstore import _edge as t\n\n\ndef f(m):\n    return t.c.id\n',
                 'E2 = models.Edge.__table__\nE3 = E2\n\n\ndef f(m):\n    return E3.c.id\n',
                 'def f(m):\n    return Edge.id\n', 'def f(m):\n    return models.Edge\n',
                 'def f(m):\n    return _edge.c.id\n', 'from .models import Edge\n',
                 "def f(c):\n    c.execute('select * from zanzibar_edge_v2')\n"):
        assert _census('\n' + bare) - found, bare
    assert not _census('\ndef f(m):\n    """Counts rows of zanzibar_edge_v2."""\n') - found


#: Who may import ``pairstore``, and why. A new module that reads or writes pairs is added here.
IMPORTERS = {
    'graphindex/overlay.py': 'holds ``RowPairs``; the one way of a write to stored pairs',
    'graphindex/invariants.py': "the audits' reads of all pairs, outside a write's memory",
    'graphindex/__init__.py': 'exports the public read, ``stored_pairs``; makes no write',
}
#: Who may name an attribute ``pairs``. Only the first of them means the reader.
PAIRS_ATTRIBUTE = {
    'graphindex/overlay.py': 'the reader',
    'graphindex/bulk_build.py': 'a count of pairs',
    'graphindex/closure_stream.py': 'tells its sink',
}
#: Who may name ``reached_names``, the one statement of ``RowPairs`` that lives elsewhere.
REACHED_NAMES = {
    'graphindex/core.py': 'defines it',
    'graphindex/pairstore.py': '``RowPairs.reached``',
}


def _attributes(source: str, name: str) -> set[str]:
    """What is taken from the name ``name``; ``*``: what is taken an attribute ``name`` of."""
    return {n.attr if name != '*' else 'pairs' for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Attribute)
            and (n.attr == 'pairs' if name == '*'
                 else isinstance(n.value, ast.Name) and n.value.id == name)}


def _imports_of_pairstore(source: str) -> set[str]:
    """How a module imports ``pairstore``: ``'module'``, or ``'names'`` taken out of it."""
    how: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[-1] == 'pairstore':
            how.add('names')
        elif isinstance(node, (ast.Import, ast.ImportFrom)) and any(
                a.name.split('.')[-1] == 'pairstore' for a in node.names):
            how.add('module')
    return how


def _mentions(source: str, name: str) -> bool:
    return any((isinstance(n, ast.Name) and n.id == name)
               or (isinstance(n, ast.Attribute) and n.attr == name)
               or (isinstance(n, (ast.alias, ast.FunctionDef)) and n.name == name)
               for n in ast.walk(ast.parse(source)))


def test_only_the_overlay_holds_the_pair_reader():
    """A read through ``m.pairs``, through a ``RowPairs`` of one's own or by a function of
    ``pairstore`` skips the changes that wait."""
    sources = {p.relative_to(_SRC).as_posix(): p.read_text(encoding='utf-8')
               for p in _SRC.rglob('*.py')}
    importers = {f for f, s in sources.items() if _imports_of_pairstore(s)}
    assert importers == set(IMPORTERS), sorted(importers ^ set(IMPORTERS))
    # the module only: ``pairstore.<name>`` is then all there is to look at
    assert _imports_of_pairstore(sources['graphindex/overlay.py']) == {'module'}
    assert _attributes(sources['graphindex/overlay.py'], 'pairstore') == {'RowPairs'}
    holders = {f for f, s in sources.items() if _attributes(s, '*')}
    assert holders == set(PAIRS_ATTRIBUTE), sorted(holders ^ set(PAIRS_ATTRIBUTE))
    naming = {f for f, s in sources.items() if _mentions(s, 'reached_names')}
    assert naming == set(REACHED_NAMES), sorted(naming ^ set(REACHED_NAMES))
    # the instruments see each form
    assert _attributes('def f(m):\n    return m.pairs.paths_into(1)\n', '*') == {'pairs'}
    for text, how in (('from .pairstore import RowPairs', 'names'),
                      ('def f():\n    from zanzibar.graphindex.pairstore import iter_pairs', 'names'),
                      ('from . import pairstore', 'module'),
                      ('import zanzibar.graphindex.pairstore as p', 'module')):
        assert _imports_of_pairstore(text) == {how}, text
    assert _mentions('c.reached_names()', 'reached_names')


# --------------------------------------------------------------------------- #
# the statements that run
# --------------------------------------------------------------------------- #

GRAPH = '''
type user
type group
  relations
    define member: [user, group#member]
'''


def _from_the_module() -> bool:
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code.co_filename == pairstore.__file__:
            return True
        frame = frame.f_back
    return False


def _graph_batch(rng, stored):
    pool = [*(('...', 'user', f'u{i}', 'member', 'group', f'g{i % 6}') for i in range(8)),
            *(('member', 'group', f'g{i}', 'member', 'group', f'g{j}')
              for i in range(6) for j in range(i + 1, 6))]
    ops, now = [], set(stored)
    for _ in range(rng.choice((1, 2, 4, 6))):
        if now and rng.random() < .4:
            raw = rng.choice(sorted(now))
            now.discard(raw)
            ops.append(('remove', raw))
        else:
            raw = rng.choice(pool)
            if raw not in now:
                now.add(raw)
                ops.append(('add', raw))
    return ops


def _histories(engine, record):
    """Writes of random histories at small bounds on waiting pairs, one removed node each."""
    for seed in range(14):
        rng = random.Random(seed)
        if seed % 2:
            text, draw = GRAPH, _graph_batch
        else:
            _, text, pool, _ = _draw('general' if seed % 4 else 'recursive', seed)
            draw = lambda rng, stored, pool=pool: _batch(rng, stored, pool)  # noqa: E731
        try:
            parse_openfga_schema(text)
        except (UnsupportedByGraphIndex, ValueError):
            continue
        overlay.PAIRS_IN_MEMORY = (1, 3, 50_000)[seed % 3]
        with closing(Session(engine)) as session:
            store = Store(session, f's{seed}', schema=text, paranoia='off')
            start_in_rows_form(session, f's{seed}')     # these pin ``RowPairs``
            session.commit()
            stored: set = set()
            with record(store):
                for _ in range(8):
                    for op, raw in draw(rng, stored):
                        (store.add_tuple if op == 'add' else store.remove_tuple)(*raw)
                        (stored.add if op == 'add' else stored.discard)(raw)
                    session.commit()
                if stored:
                    raw = sorted(stored)[0]
                    try:
                        store.widx.remove_node(raw[0], raw[1], raw[2])
                        if store.proc is not None:
                            store.proc.run_cascade(0)
                        session.commit()
                    except AdmissionRejected:            # a schema that rewrites the tuple
                        session.rollback()
            yield store, session


def test_a_write_reaches_the_pair_table_only_through_the_module(tmp_path, monkeypatch):
    """Every statement on the table while a write runs comes from ``pairstore.py``; every
    method of ``RowPairs`` is used; and the module hears of every node born and dead."""
    engine = shared_engine(tmp_path, 'path.db')
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', overlay.PAIRS_IN_MEMORY)
    seen: Counter = Counter()
    bad: list[str] = []
    born: set[int] = set()
    died: set[int] = set()
    calls: Counter = Counter()

    def statement(conn, cursor, sql, *rest):
        if 'zanzibar_edge_v2' in sql:
            seen['statements'] += 1
            if not _from_the_module():
                bad.append(sql)

    for name, method in list(vars(RowPairs).items()):
        if not name.startswith('__'):
            def counted(*a, _method=method, _name=name, **k):
                calls[_name] += 1
                if _name == 'nodes_born':
                    born.update(n.id for n in a[1])
                elif _name == 'nodes_died':
                    a = a[0], list(a[1])
                    died.update(n.id for n in a[1])
                return _method(*a, **k)
            monkeypatch.setattr(RowPairs, name, counted)

    class record:
        def __init__(self, store):
            born.clear()
            died.clear()

        def __enter__(self):
            event.listen(engine, 'before_cursor_execute', statement)

        def __exit__(self, *exc):
            event.remove(engine, 'before_cursor_execute', statement)

    stores = 0
    for store, session in _histories(engine, record):
        stores += 1
        live = set(session.execute(select(Node.id).where(Node.store_id == store.store_id))
                   .scalars())
        assert born - died == live, f'born {sorted(born - died - live)[:5]} are gone, ' \
                                    f'live {sorted(live - born)[:5]} were never told'
        seen['died'] += len(died)
        session.commit()
    assert not bad, bad[0]
    # not vacuous (measured on SQLite 2026-12-26: 14 stores, 3,000 statements, 400 deaths)
    assert stores >= 10 and seen['statements'] > 1000 and seen['died'] > 100, (stores, seen)
    every = {name for name in vars(RowPairs) if not name.startswith('__')}
    # asked for only by the states the next test builds
    assert every - set(calls) <= {'direct_sums_out', 'direct_touching', 'sizes', 'paths_into',
                                  'paths_out_of', 'largest_paths',
                                  # no write asks it yet (TK-370: ``held_directly``)
                                  'direct_counts_into'}, every - set(calls)


# --------------------------------------------------------------------------- #
# a read never skips what waits
# --------------------------------------------------------------------------- #

#: What can stand behind the overlay, and whether it keeps the ``derived`` flag of a pair. A new
#: storage form is added here and must answer the same model.
IMPLEMENTATIONS = [pytest.param(RowPairs, True, id='rows'),
                   pytest.param(SetWrites, False, id='sets')]        # TK-370

#: ``(subject, object)`` of the direct edges written first. ``u`` users, the rest groups.
#: ``p r`` is direct and also goes by ``q``: more paths than direct edges on a direct pair of a
#: node that is itself held.
WRITTEN = [('u0', 'a'), ('u1', 'a'), ('u2', 'a'), ('a', 'b'), ('b', 'c'), ('u0', 'c'),
           ('u2', 'c'), ('u3', 'p'), ('p', 'q'), ('q', 'r'), ('p', 'r'), ('r', 's')]


class Model:
    """The pairs as ``[direct count, path count, derived]``, kept without any storage."""

    def __init__(self, ids):
        self.ids = ids                                   # name -> node id
        self.names = {i: n for n, i in ids.items()}
        direct, paths = _paths(WRITTEN)
        self.pairs = {(ids[s], ids[o]): [direct[s, o], n, False] for (s, o), n in paths.items()}

    def change(self, s, o, direct, paths, derived=False):
        p = self.pairs.setdefault((self.ids[s], self.ids[o]), [0, 0, False])
        p[0] += direct
        p[1] += paths
        p[2] = p[0] > 0 and (p[2] or derived)
        if not p[1]:
            del self.pairs[self.ids[s], self.ids[o]]

    def into(self, o):
        return sorted((s, d, n) for (s, x), (d, n, _) in self.pairs.items() if x == o)

    def out(self, s):
        return sorted((o, d, n) for (x, o), (d, n, _) in self.pairs.items() if x == s)

    def answer(self, ask, i):
        if ask == 'sizes':
            return len(self.into(i)), len(self.out(i))
        if ask == 'held_directly':
            return any(d for _, d, _n in self.into(i))
        if ask == 'reached':
            return [self.names[o] for o, _d, _n in self.out(i) if self.names[o][0] != 'u']
        if ask == 'paths_into':
            return [(s, n) for s, _d, n in self.into(i)]
        if ask == 'paths_out':
            return [(o, n) for o, _d, n in self.out(i)]
        if ask == 'direct_degrees':
            degrees: Counter = Counter()
            for o, d, _n in self.out(i):
                degrees[o] += d
            for s, d, _n in self.into(i):
                degrees[s] += d
            return dict(+degrees)
        if ask == 'into_and_out':
            return (self.into(i), self.out(i), [(s, d) for s, d, _n in self.into(i) if d])
        return [tuple(self.pairs[i, o][:2]) if (i, o) in self.pairs else None
                for o in self.ids.values()]


def _said(m, ids, ask):
    """What one overlay read says of every node, in an order free of row ids."""
    if ask == 'sizes':                                    # all together, over several statements
        first = next(iter(ids.values()))
        m.read_sizes([first], ids.values())
        m.sizes_o.clear()
        m.read_sizes(ids.values(), ())
    every = list(ids.values())                            # many together: several statements
    if ask == 'held_directly':
        m.alike = set(every)
    elif ask == 'reached':
        m.reach(every, 'group', 'member')
    elif ask == 'into_and_out':
        m.read_direct(every)
        m.read_into(every)
        m.read_out(every)
    elif ask == 'pair':
        m.read_block(every, every)
    out = {}
    for name, i in ids.items():
        if ask == 'sizes':
            out[name] = m.size_into(i), m.size_out(i)
        elif ask == 'held_directly':
            out[name] = m.held_directly(m.node(i))
        elif ask == 'reached':
            out[name] = m.names_reached(i, 'group', 'member')
        elif ask == 'paths_into':
            out[name] = sorted(m.paths_into(i))
        elif ask == 'paths_out':
            out[name] = m.paths_out(i)
        elif ask == 'direct_degrees':
            out[name] = m.direct_degrees(i)
        elif ask == 'into_and_out':
            out[name] = (sorted((p.s, p.d, p.n) for p in m.into(i)),
                         [(p.o, p.d, p.n) for p in m.out(i)],
                         sorted((p.s, p.d) for p in m.direct(i)))
        else:
            out[name] = [(p.d, p.n) if (p := m.pair(i, o)) else None for o in ids.values()]
    return out


ASKS = ('sizes', 'held_directly', 'reached', 'paths_into', 'paths_out', 'direct_degrees',
        'into_and_out', 'pair')
#: the reads that correct the database's answer by what waits, and so send nothing
CORRECTED = {'sizes', 'held_directly', 'reached', 'into_and_out', 'pair'}


def _changes(m, model):
    """The same changes to the overlay and to the model; they all wait."""
    ids = model.ids
    for s, o, by in (('u0', 'c', -1), ('u1', 'b', 1)):
        m.change_direct(ids[s], ids[o], by, False)
        model.change(s, o, by, by)
        for name in (s, o):
            m.set_node(m.node(ids[name]), by)
    m.change_direct(ids['u1'], ids['a'], 2, False)              # three direct edges on one pair
    model.change('u1', 'a', 2, 2)
    m.set_node(m.node(ids['a']), 2)
    m.set_node(m.node(ids['u1']), 2)
    m.change_direct(ids['p'], ids['c'], 2, True)                # a new pair, derived
    model.change('p', 'c', 2, 2, True)
    m.set_node(m.node(ids['p']), 2)
    m.set_node(m.node(ids['c']), 2)
    for by in (-1, 1):                    # the same counts again, the second time derived
        m.change_direct(ids['u2'], ids['c'], by, by > 0)
        model.change('u2', 'c', by, by, by > 0)
    for s, o, paths in (('u1', 'c', 1), ('a', 'c', -1), ('u3', 's', 4)):
        m.change_block([(ids[s], 1)], [(ids[o], abs(paths))], 1 if paths > 0 else -1)
        model.change(s, o, 0, paths)                        # ``a c``: a grant taken away


def _behind(monkeypatch, pairs) -> bool:
    """Put ``pairs`` behind the overlay. True for ``SetWrites``, which the overlay takes by
    itself for a store in the set form; any other class takes the place of ``RowPairs``."""
    if pairs is SetWrites:
        return True
    monkeypatch.setattr(pairstore, 'RowPairs', pairs)
    return False


def _built(session, store_name, sets=False):
    store = Store(session, store_name, schema=GRAPH, paranoia='off')
    (start_in_set_form if sets else start_in_rows_form)(session, store_name)
    session.commit()
    for s, o in WRITTEN:
        store.add_tuple(*(('...', 'user', s) if s[0] == 'u' else ('member', 'group', s)),
                        'member', 'group', o)
    session.commit()
    ids = {n.name: n.id for n in session.execute(
        select(Node).where(Node.store_id == store.store_id)).scalars()}
    return store, ids


@pytest.mark.parametrize('pairs, keeps_derived', IMPLEMENTATIONS)
def test_every_read_sees_what_waits(tmp_path, monkeypatch, pairs, keeps_derived):
    """Changes wait; each read is asked, asked again when they were sent and what was read is
    still held, and once more after it was forgotten. Every answer is the model's. With little
    read beforehand and with a bound of 1, where a whole side is asked of the database; four
    ids a statement, so that every read of many takes several."""
    sets = _behind(monkeypatch, pairs)
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 4)
    engine = shared_engine(tmp_path, 'wait.db')
    sent_first: Counter = Counter()
    for bound in (50_000, 1):
        monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
        for ask in ASKS:
            with closing(Session(engine)) as session:
                store, ids = _built(session, f'{ask}-{bound}', sets)
                model = Model(ids)
                where = ask, bound
                with store.widx.idx._write_call() as m:
                    _changes(m, model)
                    want = {name: model.answer(ask, i) for name, i in ids.items()}
                    before = m.sends
                    assert _said(m, ids, ask) == want, ('waiting', *where)
                    sent_first[ask] += m.sends - before
                    if bound > 1 and ask in CORRECTED:
                        assert m.changed and m.sends == before, ('sent to answer', *where)
                    m.send()
                    assert _said(m, ids, ask) == want, ('sent, still held', *where)
                    m.forget()
                    assert _said(m, ids, ask) == want, ('read again', *where)
                    if keeps_derived:
                        assert m.pair(ids['u2'], ids['c']).v, ('derived', *where)
                        assert m.pair(ids['p'], ids['c']).v, ('derived, new', *where)
                session.rollback()
    # at a bound of 1 whole sides are not kept: sent first, then asked of the database
    assert sent_first['paths_into'] and sent_first['paths_out'] and sent_first['direct_degrees']


@pytest.mark.parametrize('pairs, keeps_derived', IMPLEMENTATIONS)
def test_the_largest_count_and_the_path_bound_see_what_waits(tmp_path, monkeypatch, pairs,
                                                             keeps_derived):
    """``largest_stored`` finds the largest of a block taken over several statements, wherever
    it is. And the path bound, which asks it for a block too large to read, counts a change
    that still waits."""
    sets = _behind(monkeypatch, pairs)
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 4)
    with closing(Session(shared_engine(tmp_path, 'bound.db'))) as session:
        store, ids = _built(session, 's', sets)
        model = Model(ids)
        idx = store.widx.idx
        with idx._write_call() as m:
            _changes(m, model)
            u3, u1, s = ids['u3'], ids['u1'], ids['s']
            assert model.pairs[u3, s][1] == 6 == max(n for _, n, _ in model.pairs.values())
            # one more path to (u3, s) passes a bound of 6; the other row of the block is new
            monkeypatch.setattr(core, 'MAX_PATH_COUNT', 6)
            assert m.changed
            m.bound = 1
            with pytest.raises(PathCountExceeded):
                idx._check_path_counts(m, [([(u3, 1), (u1, 1)], [(s, 1)])])
            m.send()
            others = [i for i in ids.values() if i not in (u3, s)]
            for at in range(len(others) + 1):              # in the first chunk, in the last, between
                assert m.largest_stored([*others[:at], u3, *others[at:]],
                                        [*others[:at], s, *others[at:]]) == 6, at
        session.rollback()
