"""Two costs of the block cascade that grew with the number of keys (``graphindex/blocks.py``,
``overlay.py``; TK-403 steps 1 and 2), and what must not change with them:

* ``Overlay.alike`` holds the piece in hand, so a batched read ahead asks about each key a
  bounded number of times; no answer depends on what it holds;
* the object nodes a piece is about to fill are created in one call; the rows, the outbox and
  the answers are those of one ``idx.node`` a key, and nothing is left that was not before.

Measurements and design: the TK-403 task. With ``ZANZIBAR_TEST_DSN`` set,
``..._on_the_database_of_the_run`` run on that server.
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
from zanzibar.graphindex.models import Node, Residue
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple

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
#: a grant on one folder makes a derived node on every document in it
FOLDER = '''model
  schema 1.1
type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder]
    define no: [user]
    define view: viewer from parent but not no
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


# --------------------------------------------------------------------------- #
# Nodes created together
# --------------------------------------------------------------------------- #

def _written(w, user, docs):
    """``user`` g each of ``docs`` documents, with the cascade still to run."""
    wm = outbox_watermark(w.session, w.store_id)
    for i in range(docs):
        for d in w.rs.apply(RelationalTriple(Entity('user', user), 'g', Entity('doc', f'd{i}'),
                                             Ellipsis)):
            w.widx.add_tuple('...', d.subject.type, d.subject.name, d.relation, d.object.type,
                             d.object.name)
    return wm


def _cascade_inserts(memory, docs):
    """Statements of one cascade that insert nodes and what comes with them, when it makes
    ``docs`` derived nodes."""
    w = memory(DIRECT)
    wm = _written(w, 'u', docs)
    wanted = ('INSERT INTO zanzibar_node_v2', 'INSERT INTO zanzibar_reach_family_v2',
              'INSERT INTO zanzibar_index_entity_v2')
    n = _statements(w, lambda: w.proc.run_cascade(wm), lambda s: s.startswith(wanted))
    w.session.commit()
    w.stored = {cw.bare('u', 'g', f'doc:d{i}') for i in range(docs)}
    assert w.diffs([('...', 'user', p, 'view', 'doc', f'd{docs - 1}')
                    for p in ('u', 'x')]) == ([], [])
    return n


def test_creating_a_pieces_nodes_costs_the_same_for_any_number_of_them(memory):
    """A cascade that makes 20 or 200 derived nodes sends the same statements that insert them.

    Sabotage, 2026-12-30, SQLite: ``_create_objects`` not called -> ``AssertionError:
    (40, 400)  assert 400 == 40``; ``sort_by_parameter_order=True`` back in
    ``Overlay.create`` -> ``AssertionError: (21, 201)  assert 201 == 21``."""
    small, big = (_cascade_inserts(memory, n) for n in (20, 200))
    assert big == small, (small, big)


def test_create_answers_in_the_order_asked(memory):
    """Sabotage, 2026-12-30, SQLite: ``made = list(got.values())[::-1]`` ->
    ``At index 0 diff: ('view', 'doc', '7', '') != ('view', 'doc', '5', '')``."""
    w = memory(FOLDER)
    keys = [('view', 'doc', str(i), '') for i in (5, 1, 9, 3, 7)]
    with overlay.write_call(w.session, w.store_id) as m:
        made = m.create(keys, False)
        assert [(n.predicate, n.type, n.name, n.wildcard) for n in made] == keys
        assert len({n.id for n in made}) == len(keys)
    w.session.rollback()


#: each batch creates object nodes a different way: by edges, by a star alone, by an exception
#: under a star, by a userset that is recorded; and then takes them away
STARRY = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [user, user:*, group#member]
type doc
  relations
    define parent: [folder]
    define no: [user]
    define view: viewer from parent but not no
'''


def _starry_batches():
    docs = [f'd{i}' for i in range(5)]
    seed = [('add', ('...', 'folder', 'f', 'parent', 'doc', d)) for d in docs]
    seed += [('add', cw.bare('a', 'member', 'group:g'))]
    batches = [seed]
    for raw in (cw.bare('u', 'viewer', 'folder:f'), cw.bare('*', 'viewer', 'folder:f'),
                ('member', 'group', 'g', 'viewer', 'folder', 'f')):
        batches += [[('add', raw)], [('add', cw.bare('b', 'no', 'doc:d1'))],
                    [('remove', cw.bare('b', 'no', 'doc:d1'))], [('remove', raw)]]
    return batches


def _starry(engine, mp, together, tag):
    w = World(engine, STARRY, store_id=f'{tag}{together}', paranoia='off')
    with closing(w), mp.context() as m:
        if not together:
            m.setattr(blocks, '_create_objects', lambda *a: None)
        seen = []
        for ops in _starry_batches():
            last = outbox_watermark(w.session, w.store_id)
            ov.send(w, ops)
            grid = [(*s, 'view', 'doc', d) for d in ('d0', 'd1', 'd4')
                    for s in (('...', 'user', 'a'), ('...', 'user', 'b'), ('...', 'user', 'u'),
                              ('...', 'user', '*'), ('member', 'group', 'g'))]
            assert w.diffs(grid) == ([], [])
            assert _unheld(w) == set()
            seen.append((w.rows(), w.outbox(last)))
        return seen


def _unheld(w):
    """Object nodes of the derived relation with neither an edge nor a residue."""
    held = {r.object_node_id for r in w.session.exec(
        select(Residue).where(Residue.store_id == w.store_id))}
    return {(n.type, n.name) for n in w.session.exec(
        select(Node).where(Node.store_id == w.store_id, Node.predicate == 'view'))
        if not n.reference_count and n.id not in held}


def test_nodes_created_together_leave_what_one_at_a_time_leaves(monkeypatch):
    """Rows and outbox after each batch, and no derived node without an edge or a residue.

    Sabotage, 2026-12-30, SQLite: a second node created beside each one ->
    ``assert {('doc', 'd0x...'doc', 'd4x')} == set()``. (Creating them ``implicit`` stays
    green: every filler then asks for ``implicit=False``.)"""
    engine = cw._memory_engine(None)
    assert _starry(engine, monkeypatch, True, 'm') == _starry(engine, monkeypatch, False, 'm')


def test_nodes_created_together_on_the_database_of_the_run(tmp_path, monkeypatch):
    engine = engine_for(tmp_path)
    assert _starry(engine, monkeypatch, True, 's') == _starry(engine, monkeypatch, False, 's')


class _Cut(Exception):
    pass


def test_a_call_cut_after_the_nodes_were_created_commits_none_of_them(memory, monkeypatch):
    """The people of the second key are never written: the commit is refused, and after the
    rollback the store is as it was.

    Sabotage, 2026-12-30, SQLite: ``_create_objects`` not called -> ``assert 0 == 3``;
    ``run_cascade`` without ``_refused_if_cut`` and with its debt cleared at the start ->
    ``Failed: DID NOT RAISE Exception`` (either guard alone still refuses)."""
    w = memory(DIRECT)
    w.run(('add', cw.bare('v', 'g', 'doc:d9')))
    before = w.rows()
    real, calls = DeltaProcessor._write_derived_people, []

    def cut(self, people, key, add):
        calls.append(key)
        if len(calls) > 1:
            raise _Cut
        return real(self, people, key, add)
    monkeypatch.setattr(DeltaProcessor, '_write_derived_people', cut)
    wm = _written(w, 'u', 4)
    with pytest.raises(_Cut):
        w.proc.run_cascade(wm)
    assert len(_unheld(w)) == 3, 'the nodes were not created ahead: this cut shows nothing'
    with pytest.raises(Exception, match=r'(?i)cascade|did not finish'):
        w.session.commit()
    w.session.rollback()
    assert w.rows() == before
