"""The cascade reads its own flips back a chunk at a time, as plain rows (TK-383,
``graphindex/overlay.py::Overlay.hear``): the rows and the outbox are the same whatever the chunk,
no chunk is longer than asked, and every flip of the write is mapped.
"""
from __future__ import annotations

import random
from contextlib import closing
from types import SimpleNamespace

import pytest
from sqlmodel import Session

from tests import cascade_world as cw
from tests import test_tk349_ordered_solve as worlds
from tests.cascade_world import World
from tests.dbengine import rdbms_dsn, rdbms_required
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import overlay
from zanzibar.graphindex.models import DeltaOutbox
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.store import Store, build_index, save_schema

WHOLE = 10 ** 9                      # a chunk longer than any write here
SCHEMAS = {'view': worlds.VIEW, 'gated': worlds.GATED, 'mixed': worlds.MIXED,
           'nest': worlds.NEST}
PAGES, USERS = [f'p{i}' for i in range(5)], [f'u{i}' for i in range(3)]


class _Stored:
    """One composed store, with its pairs as rows or as sets, applied at once or later."""

    def __init__(self, engine, schema, name, *, sets, sync, chunk, shapes=frozenset()):
        self.chunk, self.sync, self.store_id = chunk, sync, name
        self.session = Session(engine)
        save_schema(self.session, name, schema, shapes)
        self.session.commit()
        build_index(self.session, name)
        (start_in_set_form if sets else start_in_rows_form)(self.session, name)
        self.session.commit()
        self.store = Store(self.session, name, sync=sync)
        self.built = outbox_watermark(self.session, name)   # the build lists no pair
        self.session.rollback()

    def apply(self, op, raw):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(overlay, 'OUTBOX_ROWS_AT_A_TIME', self.chunk)
            try:
                getattr(self.store, f'{op}_tuple')(*raw)
                if not self.sync:
                    self.store.catch_up()
            except Exception as exc:
                self.session.rollback()
                return type(exc).__name__
        return 'ok'

    def state(self):
        me = SimpleNamespace(session=self.session, store_id=self.store_id)
        got = World.rows(me), World.outbox(me, self.built)
        self.session.rollback()
        return got


def _history(schema, seed, steps, start=worlds.start):
    """``(op, tuple)`` pairs: a start, then adds, removals and moved pages."""
    rng = random.Random(seed)
    pool = worlds.candidates(schema, PAGES, USERS)
    have: list = []
    for t in start(schema, PAGES, USERS, rng):
        have.append(t)
        yield 'add', t, have
    for _ in range(steps):
        if have and rng.random() < 0.35:
            t = rng.choice(have)
            have.remove(t)
            yield 'remove', t, have
        else:
            t = rng.choice(pool)
            if t not in have:
                have.append(t)
                yield 'add', t, have


def _compare(engine, schema, seed, *, sets, steps):
    """Three stores, one history: chunks of 3 and of everything on the sync road, chunks of 3
    on the async road. Same outcomes, rows and outbox; the answers of the oracle."""
    stores = [_Stored(engine, schema, f'{name}{seed}', sets=sets, sync=sync, chunk=chunk)
              for name, sync, chunk in (('whole', True, WHOLE), ('three', True, 3),
                                        ('later', False, 3))]
    queries = [q for q in worlds.grid(schema, PAGES, USERS) if q[0] == '...']
    done, accepted = 0, []
    try:
        for op, raw, have in _history(schema, seed, steps):
            got = [s.apply(op, raw) for s in stores]
            assert len(set(got)) == 1, (seed, done, op, raw, got)
            if got[0] != 'ok':
                (have.remove if op == 'add' else have.append)(raw)
                continue
            done += 1
            accepted = list(have)
            states = [s.state() for s in stores]
            assert states[1] == states[0], (seed, done, op, raw)
            assert states[2][0] == states[0][0], (seed, done, op, raw)
            oracle = Oracle(schema, [OracleTuple(*t) for t in accepted])
            wrong = [q for q in queries
                     if stores[1].store.check(*q) != oracle.check(*q)]
            stores[1].session.rollback()
            assert not wrong, (seed, done, op, raw, wrong[:5])
        return done
    finally:
        for s in stores:
            s.session.close()


@pytest.mark.parametrize('sets', [False, True], ids=['rows', 'sets'])
@pytest.mark.parametrize('name', SCHEMAS)
def test_the_chunk_length_changes_nothing(name, sets):
    engine = cw._memory_engine(None)
    assert _compare(engine, SCHEMAS[name], 1, sets=sets, steps=25) >= 20


def test_the_chunk_length_changes_nothing_on_the_database_of_the_run(tmp_path):
    engine = cw.engine_for(tmp_path)
    assert _compare(engine, worlds.VIEW, 2, sets=True, steps=10) >= 10


# --------------------------------------------------------------------------- #
# How long a chunk is, and that none is lost
# --------------------------------------------------------------------------- #

#: a person who joins a group gains every page at once, and every page's ``view`` flips
JOIN = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type page
  relations
    define no: [user]
    define g: [group#member]
    define view: g but not no
    define final: view but not no
'''


def _join(monkeypatch, *, chunk):
    """One person joins a group that 40 pages are granted to, through ``Store`` (so that the
    flips of the raw write are heard from memory) and through ``World`` (from the outbox).
    ``(chunk lengths, the classes of what was mapped, mapped subjects, outbox rows)`` of each."""
    monkeypatch.setattr(overlay, 'OUTBOX_ROWS_AT_A_TIME', chunk)
    out = []
    real = DeltaProcessor._map_deltas_to_keys
    engine = cw._memory_engine(None)
    grants = [('member', 'group', 'g', 'g', 'page', f'p{i}') for i in range(40)]
    join = ('...', 'user', 'a', 'member', 'group', 'g')
    with closing(World(engine, JOIN, store_id='w', paranoia='off')) as w:
        w.run(*[('add', t) for t in grants])
        stored = _Stored(engine, JOIN, 's', sets=False, sync=True, chunk=chunk)
        for t in grants:
            assert stored.apply('add', t) == 'ok'
        for session, store_id, write in (
                (w.session, 'w', lambda: w.run(('add', join))),
                (stored.session, 's', lambda: stored.apply('add', join))):
            lengths, kinds, subjects = [], set(), []

            def spy(self, rows, lengths=lengths, kinds=kinds, subjects=subjects):
                lengths.append(len(rows))
                kinds.update(type(r) for r in rows)
                subjects.extend((r.action, r.subject_name, r.object_type, r.object_name,
                                 r.object_predicate) for r in rows)
                return real(self, rows)

            me = SimpleNamespace(session=session, store_id=store_id)
            start = outbox_watermark(session, store_id)
            session.rollback()
            with monkeypatch.context() as mp:
                mp.setattr(DeltaProcessor, '_map_deltas_to_keys', spy)
                write()
            new = World.outbox(me, start)
            session.rollback()
            out.append((lengths, kinds, subjects, new))
        stored.session.close()
    return out


def test_no_chunk_is_longer_than_asked_and_every_flip_is_mapped(monkeypatch):
    """SABOTAGE, RUN 2026-12-28, each one line of the shipped code changed in a copy of the tree:

        no chunking (``overlay.py`` size = 10 ** 9)      here: ``81 <= 7``; and ..._fixed_by_the
                                                        _call: ['b'] == ['b', 'c']
        a chunk replaces the scope instead of the union  ..._changes_nothing: rows differ at
                                                        (seed 1, write 28)
        the last short chunk is not yielded              ..._changes_nothing: rows differ at
                                                        (1, 23, 'remove' of a parent)
        no upper bound on the outbox range               ..._fixed_by_the_call: 'b' heard twice
        the lower bound is ``>=``                        here: 14 flips mapped twice
        names overwrite "everyone" in the merge          ..._are_merged: p0 is {b}, not None; no
                                                        history of this module showed it
        ORM objects read back                            here: DeltaOutbox among the types
    """
    for lengths, kinds, subjects, new in _join(monkeypatch, chunk=7):
        assert sum(new.values()) > 100                       # the write is longer than a chunk
        assert max(lengths) <= 7, max(lengths)
        assert DeltaOutbox not in kinds, kinds               # plain rows, no ORM objects
        mapped = sorted((action, name, o_type, o_name, o_pred)
                        for action, name, o_type, o_name, o_pred in subjects)
        flipped = sorted((r[0], r[2], r[4], r[5], r[6]) for r in new.elements())
        assert mapped == flipped

def test_what_is_heard_is_fixed_by_the_call_and_not_by_the_loop(monkeypatch):
    """Rows sent between ``hear`` and the loop over it, or during the loop, are the next
    ``hear``'s: the outbox range of one call has both ends."""
    monkeypatch.setattr(overlay, 'OUTBOX_ROWS_AT_A_TIME', 2)
    with closing(World(cw._memory_engine(None), JOIN, store_id='h', paranoia='off')) as w:
        add = w.widx.add_tuple
        with w.widx.idx._write_call() as m:
            start = m.watermark()
            for i in range(5):
                add('...', 'user', f'a{i}', 'member', 'group', 'g')
            m.send()
            m.listen(start)
            first = m.hear()
            add('...', 'user', 'b', 'member', 'group', 'g')
            m.send()
            heard = []
            for rows in first:
                heard += [r.subject_name for r in rows]
                if len(heard) == 2:
                    add('...', 'user', 'c', 'member', 'group', 'g')
                    m.send()
            later = [r.subject_name for rows in m.hear() for r in rows]
            m.deaf()
        w.session.rollback()
    assert heard == [f'a{i}' for i in range(5)]
    assert later == ['b', 'c']

def test_the_maps_of_the_chunks_are_merged(monkeypatch):
    """Everyone wins over names in either order, names are unioned, and two keys with one union
    hold one set."""
    a, b = ('...', 'user', 'a'), ('...', 'user', 'b')
    one, two, three, four = (('page', 'view', f'p{i}') for i in range(4))
    maps = [{one: None, two: {a}, three: {a}, four: {a}},
            {one: {b}, two: {b}, three: {b}, four: None}]
    proc = DeltaProcessor.__new__(DeltaProcessor)
    monkeypatch.setattr(proc, '_map_deltas_to_keys', lambda rows: maps[rows], raising=False)
    got = proc._keys_heard(SimpleNamespace(hear=lambda: [0, 1]))
    assert got == {one: None, two: {a, b}, three: {a, b}, four: None}
    assert got[two] is got[three]


if rdbms_dsn() is None and not rdbms_required():
    del test_the_chunk_length_changes_nothing_on_the_database_of_the_run
