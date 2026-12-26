"""Every statement a write of the graph index makes on the stored pairs is made by
``graphindex/pairstore.py`` (TK-366), and every read there is corrected by, or preceded by the
sending of, what waits in the write's memory. A read that misses a waiting change lets a
revoked grant go on allowing.

Two censuses, one of the source and one of the statements that run, each with a floor, and a
differential of every overlay read before and after a send.

SABOTAGE, 2026-12-26, each applied to the source, run on SQLite, and reverted; the failing
test and its first ``E`` line. In ``overlay.py``, without ``self.send()`` before the database
is asked (``test_every_read_sees_what_waits``):

* in ``paths_into``: ``AssertionError: ('paths_into', 1)``;
* in ``paths_out``: ``AssertionError: ('paths_out', 1)``;
* in ``direct_degrees``: ``AssertionError: ('direct_degrees', 50000)``.

The correction by what waits left out, the same test: ``held_directly``
``('held_directly', 50000)``, ``size_into`` ``('sizes', 50000)``, ``names_reached``
``('reached', 50000)``.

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

from sqlalchemy import event, select
from sqlmodel import Session

from tests.dbengine import shared_engine
from tests.test_tk349_scope_fuzz import _batch, _draw
from zanzibar.graphindex import overlay, pairstore
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.pairstore import RowPairs
from zanzibar.schema import AdmissionRejected, UnsupportedByGraphIndex, parse_openfga_schema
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
    'graphindex/wildcard.py::<module>': 'import, for the three below',
    'store/build.py::<module>': 'import, for the one below',
    'graphindex/bulk_build.py::PairRows': 'the offline builder',
    'graphindex/bulk_build.py::PairRows.write': 'the offline builder',
    'store/build.py::rebuild_index': 'deletes a whole index before a rebuild',
    'graphindex/core.py::<module>': 'import; the classes a savepoint rollback expires',
    'graphindex/core.py::reached_names': "the statement of ``RowPairs.reached``, its only caller",
    'graphindex/core.py::ReachabilityIndex._usersets_reaching': 'a lookup, no write',
    'graphindex/core.py::ReachabilityIndex.check_reachable_by_id':
        'reads the overlay inside a write call; the statement is for a check outside one',
    'graphindex/core.py::ReachabilityIndex.direct_edge_exists_by_id': 'likewise',
    'graphindex/core.py::ReachabilityIndex.lookup_reachable': 'likewise',
    'graphindex/core.py::ReachabilityIndex.lookup_reverse': 'likewise',
    'graphindex/processor.py::DeltaProcessor._direct_incoming': 'likewise',
    'graphindex/wildcard.py::WildcardIndex._check_internal': 'likewise',
    'graphindex/wildcard.py::WildcardIndex._forward_names': 'a lookup, no write',
    'graphindex/wildcard.py::WildcardIndex._reverse_names': 'a lookup, no write',
    'graphindex/invariants.py::ParanoiaGuard._record_edge_flips': 'watches flushes; no statement',
    'graphindex/invariants.py::ParanoiaGuard._watch_edge_writes': 'watches statements; makes none',
}


def _naming(path: Path, source: str) -> set[str]:
    """``path::qualified function`` of every mention of the pair table or ``Edge``."""
    found: set[str] = set()

    def walk(node: ast.AST, inside: str) -> None:
        for child in ast.iter_child_nodes(node):
            here = inside
            if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                here = f'{inside}.{child.name}' if inside else child.name
            if ((isinstance(child, ast.Name) and child.id in ('Edge', '_edge'))
                    or (isinstance(child, ast.Attribute) and child.attr == 'Edge')
                    or (isinstance(child, ast.alias) and child.name == 'Edge')
                    or (isinstance(child, ast.Constant) and isinstance(child.value, str)
                        and 'zanzibar_edge' in child.value)):
                found.add(f'{path.as_posix()}::{inside or "<module>"}')
            walk(child, here)
    walk(ast.parse(source), '')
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
    for bare in ('def f(m):\n    return Edge.id\n', 'def f(m):\n    return models.Edge\n',
                 'def f(m):\n    return _edge.c.id\n', 'from .models import Edge\n',
                 "def f(c):\n    c.execute('select * from zanzibar_edge')\n"):
        assert _census('\n' + bare) - found, bare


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
        if 'zanzibar_edge' in sql:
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

def _said(m, nodes, ask):
    """What one overlay read says of every node, in an order free of row ids."""
    out = {}
    for name, i in nodes.items():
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
            out[name] = [(p.d, p.n) if (p := m.pair(i, o)) else None for o in nodes.values()]
    return out


ASKS = ('sizes', 'held_directly', 'reached', 'paths_into', 'paths_out', 'direct_degrees',
        'into_and_out', 'pair')


def test_every_read_sees_what_waits(tmp_path, monkeypatch):
    """A pair comes, a pair goes; each read is asked while they wait and again after they were
    sent and forgotten. With little read beforehand and with a bound of 1, where a whole side
    is asked of the database."""
    engine = shared_engine(tmp_path, 'wait.db')
    sent_first: Counter = Counter()
    for bound in (50_000, 1):
        monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
        for ask in ASKS:
            with closing(Session(engine)) as session:
                store = Store(session, f'{ask}-{bound}', schema=GRAPH, paranoia='off')
                for i in range(3):
                    store.add_tuple('...', 'user', f'u{i}', 'member', 'group', 'a')
                store.add_tuple('member', 'group', 'a', 'member', 'group', 'b')
                store.add_tuple('member', 'group', 'b', 'member', 'group', 'c')
                store.add_tuple('...', 'user', 'u0', 'member', 'group', 'c')
                session.commit()
                nodes = {(n.predicate, n.name): n.id for n in session.execute(
                    select(Node).where(Node.store_id == store.store_id)).scalars()}
                a, b, c = (nodes['member', x] for x in 'abc')
                u0, u1 = nodes['...', 'u0'], nodes['...', 'u1']
                with store.widx.idx._write_call() as m:
                    for s, o, by in ((u0, c, -1), (u1, b, 1)):
                        m.change_direct(s, o, by, False)
                        for i in (s, o):
                            m.set_node(m.node(i), by)
                    m.change_block([(u1, 1)], [(c, 1)], 1)
                    m.change_block([(a, 1)], [(c, 1)], -1)      # a grant taken away
                    assert m.changed
                    before = m.sends
                    waiting = _said(m, nodes, ask)
                    sent_first[ask] += m.sends - before
                    m.send()
                    m.forget()
                    assert waiting == _said(m, nodes, ask), (ask, bound)
                session.rollback()
    # at a bound of 1 whole sides are not kept: sent first, then asked of the database
    assert sent_first['paths_into'] and sent_first['paths_out'] and sent_first['direct_degrees']
