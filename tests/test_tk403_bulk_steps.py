"""A cost of the block cascade that grew with the square of the keys (``graphindex/overlay.py``;
TK-403): ``Overlay.alike``, the ids a batched read ahead asks about along with the one it needs,
holds the piece in hand, and no answer depends on what it holds.

Measurements and design: the TK-403 task. With ``ZANZIBAR_TEST_DSN`` set,
``..._on_the_database_of_the_run`` runs on that server.
"""

import random
from contextlib import closing

import pytest
from sqlalchemy import event
from sqlmodel import select

from tests import cascade_world as cw
from tests import test_tk349_blocks as tb
from tests import test_tk349_overlay as ov
from tests.cascade_world import World, engine_for
from tests.test_matrix import AdmissionRejected
from zanzibar.graphindex import blocks, core, overlay
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.outbox import outbox_watermark

#: one derived relation, viewed directly: removing a person leaves each key to be asked whether
#: a residue names it
DIRECT = '''model
  schema 1.1
type user
type doc
  relations
    define no: [user]
    define g: [user]
    define view: g but not no
'''

@pytest.fixture
def memory():
    engine, made = cw._memory_engine(None), []

    def make(schema, **kw):
        made.append(World(engine, schema, store_id=f'w{len(made)}', paranoia='off', **kw))
        return made[-1]
    yield make
    for w in made:
        w.close()


def _statements(world, run, wanted):
    """How many statements ``run`` sends that ``wanted(text)``."""
    n = []

    def see(conn, cursor, text, *a):
        if wanted(' '.join(text.split())):
            n.append(1)
    event.listen(world.engine, 'before_cursor_execute', see)
    try:
        run()
    finally:
        event.remove(world.engine, 'before_cursor_execute', see)
    return len(n)


# --------------------------------------------------------------------------- #
# alike
# --------------------------------------------------------------------------- #

def _removal_reads(memory, monkeypatch, docs):
    """Statements that ask who records a node, per key, when ``u`` leaves ``docs`` documents
    that ``keeper`` keeps: pieces of 20 keys, sends in between, 8 ids a statement."""
    monkeypatch.setattr(blocks, 'KEYS_IN_A_PIECE', 20)
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', 40)
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 8)
    w = memory(DIRECT)
    for who in ('keeper', 'u'):
        w.run(*(('add', cw.bare(who, 'g', f'doc:d{i}')) for i in range(docs)))
    n = _statements(
        w, lambda: w.run(*(('remove', cw.bare('u', 'g', f'doc:d{i}')) for i in range(docs))),
        lambda s: s.startswith('SELECT') and 'zanzibar_residue_by_subject_v2' in s)
    assert w.diffs([('...', 'user', p, 'view', 'doc', f'd{docs - 1}')
                    for p in ('u', 'keeper')]) == ([], [])
    return n / docs


def test_removal_reads_grow_with_the_keys_not_their_square(memory, monkeypatch):
    """Four times the keys, the same statements a key.

    Sabotage, 2026-12-30, SQLite: ``m.alike.clear()`` taken out of ``blocks.py::_read`` ->
    ``assert 0.9325 <= (1.25 * 0.31)``."""
    small, big = (_removal_reads(memory, monkeypatch, n) for n in (100, 400))
    assert small > 0, 'the removal asked nothing: this world no longer shows the cost'
    assert big <= 1.25 * small


def test_the_processor_declares_one_group_at_a_time(memory):
    """``DeltaProcessor._declare`` leaves ``alike`` with its own group's nodes.

    Sabotage, 2026-12-30, SQLite: ``m.alike = public | subjects`` back to ``|=`` ->
    ``assert [{1, 6}, {1, 6, 7}] == [{1, 6}, {1, 7}]``."""
    w = memory(DIRECT)
    w.run(*(('add', cw.bare('u', 'g', f'doc:d{i}')) for i in range(2)))
    u = ('...', 'user', 'u')
    with w.proc.idx._write_call() as m:
        seen = []
        for d in ('d0', 'd1'):
            w.proc._declare({('doc', 'view', d): [u]})
            seen.append(set(m.alike))
        ids = {(n.name, n.predicate): n.id for n in w.session.exec(
            select(Node).where(Node.store_id == w.store_id))}
    w.session.rollback()
    user = ids['u', '...']
    assert seen == [{user, ids['d0', 'view']}, {user, ids['d1', 'view']}]


def _ids_of(w):
    return [i for i, in w.session.connection().execute(
        select(Node.id).where(Node.store_id == w.store_id))]


ALIKE = {'nothing': lambda ids, i: set(),
         'everything': lambda ids, i: {*ids, 10 ** 9},
         'others': lambda ids, i: set(random.Random(i).sample(ids, len(ids) // 2)) - {i}}


def _three_answers(w, i, alike):
    with overlay.write_call(w.session, w.store_id) as m:
        node = m.node(i)
        m.alike = alike
        got = (m.held_directly(node), m.recorded(i, live=True), m.recorded(i, live=False),
               m.records_dead_id(i))
    w.session.rollback()
    return got


def test_no_answer_of_a_read_ahead_depends_on_alike(memory):
    """``held_directly``, ``recorded`` and ``records_dead_id`` of every node of a world with
    userset records, asked with ``alike`` empty, full and wrong.

    Sabotage, 2026-12-30, SQLite, the node asked about left to ``alike`` alone: in
    ``held_directly`` -> ``AssertionError: 0  assert {False} == {False, True}``; in
    ``recorded`` -> ``AssertionError: 1  assert {False} == {False, True}``; in
    ``records_dead_id`` -> ``KeyError: 1``."""
    w = memory(tb.MANY.replace('g: [group#member]', 'g: [user, group#member]'))
    w.run(('add', ('member', 'group', 'g', 'g', 'doc', 'd0')),
          ('add', ('member', 'group', 'g', 'g', 'doc', 'd1')),
          ('add', cw.bare('u', 'member', 'group:g')),
          ('add', cw.bare('v', 'g', 'doc:d2')),
          ('add', cw.bare('v', 'no', 'doc:d0')))
    want = {i: _three_answers(w, i, set()) for i in _ids_of(w)}
    for column in range(3):
        assert {v[column] for v in want.values()} == {True, False}, column
    for name, alike in ALIKE.items():
        for i, expected in want.items():
            assert _three_answers(w, i, alike(sorted(want), i)) == expected, (name, i)


def _run_history(engine, seed, mp, mode, tag):
    """A random schema and history, ``alike`` replaced: what is stored and reported."""
    r = random.Random(seed * 104729 + 77)
    group_excludes, sch, text = tb._schema(r)
    try:
        w = World(engine, text, store_id=f'{tag}{mode}{seed}', paranoia='off')
    except (ValueError, NotImplementedError):
        return None
    with closing(w), mp.context() as m:
        if mode != 'as written':
            def get(self, mode=mode):               # ``|=`` and ``clear`` hit a passing copy
                if mode == 'nothing':
                    return set()
                return {i for i, in self.session.connection().execute(
                    select(Node.id).where(Node.store_id == self.store_id))}
            m.setattr(overlay.Overlay, 'alike', property(get, lambda self, v: None),
                      raising=False)
        m.setattr(overlay, 'PAIRS_IN_MEMORY', r.choice([overlay.PAIRS_IN_MEMORY, 60, 3]))
        m.setattr(blocks, 'KEYS_IN_A_PIECE', 3)
        batches, people, keys = tb._history(r, group_excludes, sch, False, steps=6)
        seen = []
        for ops in batches:
            last = outbox_watermark(w.session, w.store_id)
            try:
                ov.send(w, ops)
            except AdmissionRejected:
                seen.append('refused')
                break
            grid = [('...', 'user', p, rel, t, o) for t, rel, o in keys[::3]
                    for p in (*people[:3], '*')]
            seen.append((w.rows(), w.outbox(last), w.diffs(grid)))
            assert seen[-1][2] == ([], []), (seed, mode)
        return seen


def test_random_histories_do_not_depend_on_alike(monkeypatch):
    engine = cw._memory_engine(None)
    ran = 0
    for seed in range(8):
        got = {mode: _run_history(engine, seed, monkeypatch, mode, 'h')
               for mode in ('as written', 'nothing', 'everything')}
        ran += got['as written'] is not None
        assert got['nothing'] == got['as written'], seed
        assert got['everything'] == got['as written'], seed
    assert ran >= 4, ran


def test_histories_do_not_depend_on_alike_on_the_database_of_the_run(tmp_path, monkeypatch):
    engine = engine_for(tmp_path)
    got = [_run_history(engine, 1, monkeypatch, mode, 's')
           for mode in ('as written', 'nothing', 'everything')]
    assert got[0] is not None and got[0] == got[1] == got[2]
