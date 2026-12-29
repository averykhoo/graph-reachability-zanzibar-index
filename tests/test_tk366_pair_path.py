"""Every statement a write of the graph index makes on the stored pairs is made by
``graphindex/pairfacts.py`` or ``pairsets.py`` (TK-366), and every read there is corrected by, or
preceded by the sending of, what waits in the write's memory. A read that misses a waiting change
lets a revoked grant go on allowing.

Two censuses, one of the source and one of the statements that run, each with a floor, and a
differential of every overlay read before and after a send. Sabotage runs of the edge-row form:
docs/tk366-pair-path-2026-12-26.md and git history.

SABOTAGE, 2026-12-29, each applied to the source, run on SQLite and reverted:

SABOTAGE, 2026-12-29, each alone in ``overlay.py``:
* ``paths_into`` without ``self.send()``: ``('waiting', 'paths_into', 1)``, ``1 failed, 4 passed``
* ``paths_out`` without it: ``('waiting', 'paths_out', 1)``, ``1 failed, 4 passed``
* ``held_directly`` not corrected by what waits: ``('waiting', 'held_directly', 50000)``,
  ``1 failed, 4 passed``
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
from zanzibar.graphindex import core, overlay, pairfacts, pairsets
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.pairfacts import SetPairs
from zanzibar.graphindex.pairwrites import SetWrites
from zanzibar.schema import (AdmissionRejected, PathCountExceeded, UnsupportedByGraphIndex,
                             parse_openfga_schema)
from zanzibar.store import Store

_SRC = Path(core.__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# the source: who names the pair tables
# --------------------------------------------------------------------------- #

#: Every module outside ``pairsets.py`` that may name a pair table or its class, and why.
ELSEWHERE = {
    'graphindex/pairfacts.py': "a write's reads, behind the overlay",
    'graphindex/pairreads.py': 'reads outside a write call',
    'graphindex/checkreads.py': 'a check outside a write call',
    'graphindex/pairstore.py': 'the public read and the look for a missing table',
    'graphindex/pairaudit.py': "the audits' reads of everything",
    'graphindex/bulk_build.py': 'the offline builder, no write call',
}
#: the pair classes, and ``pairsets``' own handles on their tables
_TABLE = ('ReachOut', 'ReachIn', 'ReachFamily', 'ReachWhere', '_IN', '_OUT', '_FAMILY', '_WHERE')


def _naming(source: str) -> bool:
    """Whether a module names a pair table: by class or handle, in an import, or by its name
    in a string that is no docstring."""
    tree = ast.parse(source)
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                  and isinstance(n.body[0], ast.Expr)}
    return any((isinstance(n, ast.Name) and n.id in _TABLE)
               or (isinstance(n, ast.Attribute) and n.attr in _TABLE)
               or (isinstance(n, ast.alias) and n.name in _TABLE)
               or (isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and 'zanzibar_reach' in n.value and id(n) not in docstrings)
               for n in ast.walk(tree))


def _sources() -> dict[str, str]:
    return {p.relative_to(_SRC).as_posix(): p.read_text(encoding='utf-8')
            for p in _SRC.rglob('*.py')}


def test_only_the_listed_modules_name_the_pair_tables():
    """``ELSEWHERE`` is exact. The write's own modules (``overlay.py``, ``blocks.py``,
    ``core.py``, ``processor.py``) name no pair table."""
    found = {f for f, s in _sources().items()
             if f not in ('graphindex/models.py', 'graphindex/pairsets.py') and _naming(s)}
    assert found == set(ELSEWHERE), sorted(found ^ set(ELSEWHERE))
    for bare in ('x = ReachIn.object_id', 'from .models import ReachOut',
                 'x = pairsets._WHERE.name', "c.execute('select * from zanzibar_reach_in_v2')"):
        assert _naming(bare), bare
    assert not _naming('def f():\n    """Counts rows of zanzibar_reach_in_v2."""\n')


#: Who may import ``pairwrites``, the changes of a write. Reads through it skip what waits.
IMPORTERS = {'graphindex/overlay.py': 'the one way of a write to stored pairs'}
#: Who may name an attribute ``pairs``. Only the first of them means the writer.
PAIRS_ATTRIBUTE = {
    'graphindex/overlay.py': 'the writer',
    'graphindex/bulk_build.py': 'a count of pairs',
    'graphindex/closure_stream.py': 'tells its sink',
}


def test_only_the_overlay_holds_the_pair_writer():
    """A read or write through ``m.pairs`` or through a ``SetWrites`` of one's own skips the
    changes that wait."""
    sources = _sources()
    importers = {f for f, s in sources.items() if any(
        isinstance(n, (ast.Import, ast.ImportFrom))
        and ('pairwrites' in (getattr(n, 'module', None) or '')
             or any('pairwrites' in a.name for a in n.names))
        for n in ast.walk(ast.parse(s)))}
    assert importers == set(IMPORTERS), sorted(importers ^ set(IMPORTERS))
    holders = {f for f, s in sources.items() if any(
        isinstance(n, ast.Attribute) and n.attr == 'pairs' for n in ast.walk(ast.parse(s)))}
    assert holders == set(PAIRS_ATTRIBUTE), sorted(holders ^ set(PAIRS_ATTRIBUTE))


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
        if frame.f_code.co_filename in (pairfacts.__file__, pairsets.__file__):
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


def test_a_write_reaches_the_pair_tables_only_through_the_modules(tmp_path, monkeypatch):
    """Every statement on the tables while a write runs comes from ``pairfacts.py`` or
    ``pairsets.py``; the reads of ``SetWrites`` are used; and it hears of every node born and
    dead."""
    engine = shared_engine(tmp_path, 'path.db')
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', overlay.PAIRS_IN_MEMORY)
    seen: Counter = Counter()
    bad: list[str] = []
    born: set[int] = set()
    died: set[int] = set()
    calls: Counter = Counter()

    def statement(conn, cursor, sql, *rest):
        if 'zanzibar_reach' in sql:
            seen['statements'] += 1
            if not _from_the_module():
                bad.append(sql)

    methods = {name: method for cls in (SetPairs, SetWrites)
               for name, method in vars(cls).items()
               if not name.startswith('_') and callable(method)}
    for name, method in methods.items():
        def counted(*a, _method=method, _name=name, **k):
            calls[_name] += 1
            if _name == 'nodes_born':
                born.update(n.id for n in a[1])
            elif _name == 'nodes_died':
                a = a[0], list(a[1])
                died.update(n.id for n in a[1])
            return _method(*a, **k)
        monkeypatch.setattr(SetWrites, name, counted)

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
    # not vacuous
    assert stores >= 10 and seen['statements'] > 1000 and seen['died'] > 100, (stores, seen)
    # asked for only by the states the next test builds, or by no write
    assert set(methods) - set(calls) <= UNASKED, sorted(set(methods) - set(calls))


# --------------------------------------------------------------------------- #
# a read never skips what waits
# --------------------------------------------------------------------------- #

#: ``(subject, object)`` of the direct edges written first. ``u`` users, the rest groups.
#: ``p r`` is direct and also goes by ``q``: more paths than direct edges on a direct pair of a
#: node that is itself held.
WRITTEN = [('u0', 'a'), ('u1', 'a'), ('u2', 'a'), ('a', 'b'), ('b', 'c'), ('u0', 'c'),
           ('u2', 'c'), ('u3', 'p'), ('p', 'q'), ('q', 'r'), ('p', 'r'), ('r', 's')]


class Model:
    """The pairs as ``[direct count, path count]``, kept without any storage."""

    def __init__(self, ids):
        self.ids = ids                                   # name -> node id
        self.names = {i: n for n, i in ids.items()}
        direct, paths = _paths(WRITTEN)
        self.pairs = {(ids[s], ids[o]): [direct[s, o], n] for (s, o), n in paths.items()}

    def change(self, s, o, direct, paths):
        p = self.pairs.setdefault((self.ids[s], self.ids[o]), [0, 0])
        p[0] += direct
        p[1] += paths
        if not p[1]:
            del self.pairs[self.ids[s], self.ids[o]]

    def into(self, o):
        return sorted((s, d, n) for (s, x), (d, n) in self.pairs.items() if x == o)

    def out(self, s):
        return sorted((o, d, n) for (x, o), (d, n) in self.pairs.items() if x == s)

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
        return [tuple(self.pairs[i, o]) if (i, o) in self.pairs else None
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
#: the public reads of ``SetPairs`` no write of the histories asks
UNASKED = {'direct_sums_out', 'direct_touching', 'sizes', 'paths_into', 'paths_out_of',
           'largest_paths', 'direct_counts_into'}
#: the reads that correct the database's answer by what waits, and so send nothing
CORRECTED = {'sizes', 'held_directly', 'reached', 'into_and_out', 'pair'}


def _changes(m, model):
    """The same changes to the overlay and to the model; they all wait."""
    ids = model.ids
    # u3 p is the only direct pair that ends on p
    for s, o, by in (('u0', 'c', -1), ('u1', 'b', 1), ('p', 'q', -1)):
        m.change_direct(ids[s], ids[o], by)
        model.change(s, o, by, by)
        for name in (s, o):
            m.set_node(m.node(ids[name]), by)
    m.change_direct(ids['u1'], ids['a'], 2)                     # three direct edges on one pair
    model.change('u1', 'a', 2, 2)
    m.set_node(m.node(ids['a']), 2)
    m.set_node(m.node(ids['u1']), 2)
    m.change_direct(ids['p'], ids['c'], 2)                      # a new pair
    model.change('p', 'c', 2, 2)
    m.set_node(m.node(ids['p']), 2)
    m.set_node(m.node(ids['c']), 2)
    for by in (-1, 1):                    # down and back to the same counts
        m.change_direct(ids['u2'], ids['c'], by)
        model.change('u2', 'c', by, by)
    for s, o, paths in (('u1', 'c', 1), ('a', 'c', -1), ('u3', 's', 4)):
        m.change_block([(ids[s], 1)], [(ids[o], abs(paths))], 1 if paths > 0 else -1)
        model.change(s, o, 0, paths)                        # ``a c``: a grant taken away


def _built(session, store_name):
    store = Store(session, store_name, schema=GRAPH, paranoia='off')
    session.commit()
    for s, o in WRITTEN:
        store.add_tuple(*(('...', 'user', s) if s[0] == 'u' else ('member', 'group', s)),
                        'member', 'group', o)
    session.commit()
    ids = {n.name: n.id for n in session.execute(
        select(Node).where(Node.store_id == store.store_id)).scalars()}
    return store, ids


def test_every_read_sees_what_waits(tmp_path, monkeypatch):
    """Changes wait; each read is asked, asked again when they were sent and what was read is
    still held, and once more after it was forgotten. Every answer is the model's. With little
    read beforehand and with a bound of 1, where a whole side is asked of the database; four
    ids a statement, so that every read of many takes several."""
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 4)
    engine = shared_engine(tmp_path, 'wait.db')
    sent_first: Counter = Counter()
    for bound in (50_000, 1):
        monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
        for ask in ASKS:
            with closing(Session(engine)) as session:
                store, ids = _built(session, f'{ask}-{bound}')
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
                session.rollback()
    # at a bound of 1 whole sides are not kept: sent first, then asked of the database
    assert sent_first['paths_into'] and sent_first['paths_out'] and sent_first['direct_degrees']


def test_the_largest_count_and_the_path_bound_see_what_waits(tmp_path, monkeypatch):
    """``largest_stored`` finds the largest of a block taken over several statements, wherever
    it is. And the path bound, which asks it for a block too large to read, counts a change
    that still waits."""
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 4)
    with closing(Session(shared_engine(tmp_path, 'bound.db'))) as session:
        store, ids = _built(session, 's')
        model = Model(ids)
        idx = store.widx.idx
        with idx._write_call() as m:
            _changes(m, model)
            u3, u1, s = ids['u3'], ids['u1'], ids['s']
            assert model.pairs[u3, s][1] == 6 == max(n for _, n in model.pairs.values())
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
