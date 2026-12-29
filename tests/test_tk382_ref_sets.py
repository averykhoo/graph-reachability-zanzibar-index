"""A set store keeps the reverse index over its residues as sets (``graphindex/residuesets.py``),
not as ``zanzibar_residue_ref_v2`` rows: the two set tables say what the ``zanzibar_residue_v2`` rows
say after every write and build, the self-checks refuse every way they can differ, and every
read that uses them answers as the rows store and ``tests/oracle.py`` do.

A bit too many in either table is a wrong ALLOW: an exclusion that was not written, or a star
left behind. The histories are those of ``tests/test_tk370_pair_writes.py`` (two stores, one
history). Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``.

Row: TK-382. Sizes and times: docs/tk382-ref-sets-2026-12-27.md. Sabotage runs are in the
docstrings of the tests that went red.
"""
from __future__ import annotations

import json
import random
import re
import threading
import tracemalloc
import warnings
from collections import Counter

import pytest
from sqlalchemy import delete, event, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from tests import test_tk370_pair_writes as t370
from tests.dbengine import (another_engine, rdbms_dsn, rdbms_required,
                            requires_rdbms, shared_engine)
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import pairaudit, pairreads, pairsets, residuesets
from zanzibar.graphindex.invariants import InvariantViolation, check_residue_hygiene
from zanzibar.graphindex.models import (Node, Residue, ResidueBySubject, ResidueRef,
                                        ResidueStar)
from zanzibar.graphindex.pairform import (SETS_FORM, set_form, start_in_rows_form,
                                       start_in_set_form)
from zanzibar.graphindex.cascade_mark import CascadeNotRun
from zanzibar.schema.errors import InterruptedWrite
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.store import Store, rebuild_index

pytestmark = pytest.mark.filterwarnings('ignore')

BY_SUBJECT, STAR = ResidueBySubject.__table__, ResidueStar.__table__
DERIVED = ('can_view', 'can_edit')
ALL_STAR = ('...', 'user', '*')


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk382.db')
    yield e
    e.dispose()


def _quiet(make, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return make(*args, **kwargs)


# --------------------------------------------------------------------------- #
# The answers
# --------------------------------------------------------------------------- #

def _docs(store, res, relation) -> set[str]:
    return {n for t, n, p in store.result_keys(res) if t == 'doc' and p == relation}


def answers(twins: t370.Twins, seen: Counter, subjects=(*t370.SUBJECTS, ALL_STAR)) -> None:
    """Every read that takes a residue: filtered and unfiltered lookups, the bitmap's names
    and ids, and "who can see Y", on both stores; the oracle referees the forward ones."""
    oracle = _quiet(Oracle, t370.DSL, [OracleTuple(*t) for t in twins.stored])
    for sp, st, sn in subjects:
        said = {}
        for name, store in twins.stores.items():
            everything = store.lookup(sp, st, sn)
            got = []
            for rel in DERIVED:
                one = _docs(store, store.lookup(sp, st, sn, object_type='doc', relation=rel), rel)
                assert one == _docs(store, everything, rel), (name, sp, st, sn, rel)
                names, _ = store.widx._forward_names(sp, st, sn, 'doc', rel)
                assert names == one, (name, sp, st, sn, rel, names, one)
                bitmap = store.lookup_bitmap(sp, st, sn, object_type='doc', relation=rel)
                assert len(bitmap.bitmap()) + len(bitmap.unmapped) == len(names)
                got.append(one)
            of_type = _docs(store, store.lookup(sp, st, sn, object_type='doc'), 'can_view')
            assert of_type == got[0], (name, sp, st, sn)
            said[name] = got
        assert said['rows'] == said['sets'], (sp, st, sn, said)
        if sn != '*':
            for rel, got in zip(DERIVED, said['sets'], strict=True):
                want = {d for d in t370.DOCS if oracle.check(sp, st, sn, rel, 'doc', d)}
                assert got == want, (sp, st, sn, rel, got, want)
                seen['listed'] += len(got)
    for rel in DERIVED:
        for d in t370.DOCS:
            for st, sp in (('user', '...'), ('group', 'member')):
                both = [store.widx._reverse_names(rel, 'doc', d, st, sp)
                        for store in twins.stores.values()]
                assert both[0] == both[1], (rel, d, st, both)
                seen['excluded'] += len(both[1][2])


def _held(session) -> Counter:
    """What the two tables of the set store hold, for the coverage floors."""
    out: Counter = Counter()
    for row in session.connection().execute(select(BY_SUBJECT)):
        out['neg rows'] += bool(pairsets.decode_bits(row.neg))
        out['upos rows'] += bool(pairsets.decode_bits(row.upos))
    out['star rows'] += len(session.connection().execute(select(STAR)).all())
    return out


@pytest.mark.parametrize('bound, sync', [(3, True), (50_000, False)])
def test_histories_keep_the_sets_and_the_answers(engine, monkeypatch, bound, sync):
    """After every write of a random history on both forms: the set tables say what the rows
    say (``t370.state``, by ``pairaudit.check_residue_sets``), the reverse index names the same
    pairs as ``residue_ref`` does, and every read agrees. Emptied, the tables hold nothing.

    SABOTAGE, 2026-12-27, each alone: ``residuesets.apply`` never sets a ``neg`` bit; never
    clears a star bit; ``pairreads._Grants.into`` leaves out ``& ~self.neg``. Red each time:
    ``neg of subject 12 (doc#can_view) lacks objects [30]``, ``the star set ('group',
    'member', 'doc', 'can_view') lacks objects [] and has too many [38]``, and
    ``assert [set(), set()] == [{'2'}, set()]``."""
    t370._small(monkeypatch, bound=bound)
    seen: Counter = Counter()
    r = random.Random(bound)
    with Session(engine) as s:
        twins = t370.Twins(s, sync=sync, start=t370.CHAINS)
        for step in range(36):
            # every few steps a grant to everyone or a ban, so that there are exclusions
            often = [t for t in t370.POOL if t not in twins.stored
                     and (t[2] == '*' if step % 3 == 0 else t[3] == 'banned')]
            if twins.stored and r.random() < 0.35:
                op, tup = 'remove', r.choice(sorted(twins.stored))
            else:
                op = 'add'
                tup = r.choice(often if often and step % 3 != 2 else
                               [t for t in t370.POOL if t not in twins.stored])
            twins.write(op, tup)
            twins.same(seen)
            if step % 4 == 3:
                answers(twins, seen)
                seen.update(_held(s))
        for tup in sorted(twins.stored):
            twins.write('remove', tup)
        twins.same(seen)
        assert not _held(s)['star rows'] + len(s.connection().execute(select(BY_SUBJECT)).all())
    floors = {'neg rows': 10, 'upos rows': 10, 'star rows': 10, 'listed': 40, 'excluded': 10}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}, seen


# --------------------------------------------------------------------------- #
# Builds
# --------------------------------------------------------------------------- #

def _source(session, tuples) -> None:
    source = _quiet(Store, session, 'src', schema=t370.DSL, object_wildcard_shapes=t370.OWC)
    for tup in tuples:
        source.add_tuple(*t370._user(tup))


#: residues with a star, an exclusion and a userset member
RICH = [('...', 'user', '*', 'viewer', 'doc', '1'), ('...', 'user', 'u1', 'banned', 'doc', '1'),
        ('member', 'group', 'a', 'viewer', 'doc', '2'),
        ('...', 'user', 'u0', 'member', 'group', 'a'), ('...', 'user', '*', 'viewer', 'doc', '3'),
        ('member', 'group', 'b', 'banned', 'doc', '3'),
        ('...', 'user', 'u2', 'member', 'group', 'b')]


def _ref_tables(session, store) -> tuple[int, int, int]:
    """Rows of ``residue_ref``, of the star table and of the table by subject, of a store."""
    nodes = select(Node.id).where(Node.store_id == store)
    conn = session.connection()
    return (len(conn.execute(select(ResidueRef.__table__)
                             .where(ResidueRef.__table__.c.store_id == store)).all()),
            len(conn.execute(select(STAR).where(STAR.c.store_id == store)).all()),
            len(conn.execute(select(BY_SUBJECT).where(BY_SUBJECT.c.subject_id.in_(nodes))).all()))


def test_a_bulk_build_and_a_rebuild(engine, monkeypatch):
    """A bulk build of a set store writes the two tables and no ``residue_ref`` row;
    ``rebuild_index`` of one builds its sets again, and of one marked for rows leaves every set
    of it gone. Another set store's are left alone.

    SABOTAGE, 2026-12-27: ``bulk_build._write_residues`` without ``sets.write`` --
    ``InvariantViolation: pair sets: residue sets: neg of subject 24 (doc#can_view) lacks
    objects [23] and has too many []``."""
    t370._small(monkeypatch, bound=3)
    with Session(engine) as s:
        _source(s, RICH)
        for name in ('one', 'two'):
            start_index = t370._build(s, 'src', name, sets=True)
            del start_index
            pairaudit.check_residue_sets(s, name)
            refs, stars, subjects = _ref_tables(s, name)
            assert refs == 0 and stars and subjects, (refs, stars, subjects)
        kept = _ref_tables(s, 'two')
        s.commit()
        rebuild_index(s, 'src', index_store_id='one')
        refs, stars, subjects = _ref_tables(s, 'one')
        assert refs == 0 and stars and subjects, (refs, stars, subjects)
        pairaudit.check_residue_sets(s, 'one')
        set_form(s, 'one', sets=False)
        s.commit()
        rebuild_index(s, 'src', index_store_id='one')
        refs, stars, subjects = _ref_tables(s, 'one')
        assert refs and not stars and not subjects, (refs, stars, subjects)
        assert _ref_tables(s, 'two') == kept
        pairaudit.check_residue_sets(s, 'two')


# --------------------------------------------------------------------------- #
# The self-checks
# --------------------------------------------------------------------------- #

def _world(session) -> dict:
    """A set store holding ``RICH``, and the ids the faults name."""
    store = _quiet(Store, session, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC,
                   paranoia='off')
    start_in_set_form(session, 'sets')
    session.commit()
    for tup in RICH:
        store.add_tuple(*t370._user(tup))
    ids = {t370._key(n): i for i, n in t370._nodes(session, 'sets').items()}
    return {'doc1': ids['can_view', 'doc', '1', ''], 'doc2': ids['can_view', 'doc', '2', ''],
            'u0': ids['...', 'user', 'u0', ''], 'u1': ids['...', 'user', 'u1', ''],
            'ga': ids['member', 'group', 'a', ''], 'plain': ids['viewer', 'doc', '1', '']}


def _bits(object_id: int) -> tuple[int, int]:
    bits = pairsets.LAYOUT.out_bits
    return object_id >> bits, 1 << (object_id & (1 << bits) - 1)


def _flip(session, table, where: dict, column: str, object_id: int) -> None:
    """Toggle one object's bit in one stored set, making or deleting the row as needed."""
    chunk, bit = _bits(object_id)
    cond = [table.c[k] == v for k, v in {**where, 'chunk': chunk}.items()]
    conn = session.connection()
    row = conn.execute(select(table).where(*cond)).mappings().first()
    bodies = {c: b'L\x00' for c in ('neg', 'upos', 'body') if c in table.c}
    if row is None:
        conn.execute(insert(table).values(
            {**where, 'chunk': chunk, **bodies,
             column: pairsets.encode_bits(bit)}))
        return
    masks = {c: pairsets.decode_bits(row[c]) ^ (bit if c == column else 0) for c in bodies}
    if any(masks.values()):
        conn.execute(update(table).where(*cond).values(
            {c: pairsets.encode_bits(m) for c, m in masks.items()}))
    else:
        conn.execute(delete(table).where(*cond))


def _by(subject, relation='can_view') -> dict:
    return {'subject_id': subject, 'type': 'doc', 'predicate': relation}


def _star(relation='can_view') -> dict:
    return {'store_id': 'sets', 'star_type': 'user', 'star_predicate': '...', 'type': 'doc',
            'predicate': relation}


def _drop_residue_stars(session, object_id) -> None:
    """The residue of the object no longer has a star (nor, so, an exclusion); the sets are
    left as they were: what a write that forgot the star table would leave."""
    t = Residue.__table__
    old = session.connection().execute(
        select(t.c.neg).where(t.c.object_node_id == object_id)).scalar_one()
    for s in json.loads(old):
        _flip(session, BY_SUBJECT, _by(s), 'neg', object_id)
    session.connection().execute(update(t).where(t.c.object_node_id == object_id)
                                 .values(stars='[]', neg='[]', upos='[999999]'))


def _run(session, *statements) -> None:
    for st in statements:
        session.connection().execute(st)


#: name -> (what is planted, what the audit says)
FAULTS = {
    'an exclusion not written': (
        lambda s, w: _flip(s, BY_SUBJECT, _by(w['u1']), 'neg', w['doc1']),
        r'neg of subject \d+ \(doc#can_view\) lacks objects'),
    'an exclusion too many': (
        lambda s, w: _flip(s, BY_SUBJECT, _by(w['u0']), 'neg', w['doc1']),
        r'neg of subject \d+ \(doc#can_view\) lacks objects \[\] and has too many'),
    'a userset member not written': (
        lambda s, w: _flip(s, BY_SUBJECT, _by(w['ga']), 'upos', w['doc2']),
        r'upos of subject \d+ \(doc#can_view\) lacks objects'),
    'a userset member too many': (
        lambda s, w: _flip(s, BY_SUBJECT, _by(w['ga']), 'upos', w['doc1']),
        r'upos of subject \d+ \(doc#can_view\) lacks objects \[\] and has too many'),
    'an exclusion written as a member': (
        lambda s, w: (_flip(s, BY_SUBJECT, _by(w['u1']), 'neg', w['doc1']),
                      _flip(s, BY_SUBJECT, _by(w['u1']), 'upos', w['doc1'])),
        r'neg of subject \d+ \(doc#can_view\) lacks objects'),
    'a star not written': (
        lambda s, w: _flip(s, STAR, _star(), 'body', w['doc1']),
        r"star set \('user', '...', 'doc', 'can_view'\) lacks objects"),
    'a star left behind': (
        lambda s, w: _flip(s, STAR, _star(), 'body', w['doc2']),
        r"star set \('user', '...', 'doc', 'can_view'\) lacks objects \[\] and has too many"),
    'a star left behind by its residue': (
        lambda s, w: _drop_residue_stars(s, w['doc1']),
        r"star set \('user', '...', 'doc', 'can_view'\) lacks objects \[\] and has too many"),
    'a residue gone, its sets left': (
        lambda s, w: _run(s, delete(Residue.__table__)
                          .where(Residue.__table__.c.object_node_id == w['doc1'])),
        r'has too many \[\d'),
    'the last star of a shape not written': (
        lambda s, w: _run(s, delete(STAR)),
        r"star set \('user', '...', 'doc', 'can_view'\) lacks objects \["),
    'a star of a shape no residue has': (
        lambda s, w: _flip(s, STAR, _star('can_edit'), 'body', w['doc1']),
        r"star set \('user', '...', 'doc', 'can_edit'\) lacks objects \[\] and has too many"),
    'a set of the wrong family': (
        lambda s, w: _flip(s, BY_SUBJECT, _by(w['u1'], 'can_edit'), 'neg', w['doc1']),
        r'neg of subject \d+ \(doc#can_edit\) lacks objects \[\] and has too many'),
    'an empty row by subject': (
        lambda s, w: _run(s, insert(BY_SUBJECT).values(
            chunk=999, neg=b'L\x00', upos=b'L\x00', **_by(w['u0']))),
        'an empty residue_by_subject row'),
    'an empty star row': (
        lambda s, w: _run(s, insert(STAR).values(chunk=999, body=b'L\x00', **_star())),
        'an empty residue_star row'),
    'a damaged body': (
        lambda s, w: _run(s, update(STAR).values(body=b'Z\x01')),
        'residue_star(?:_v2)? row .* damaged body'),
    'rows of residue_ref': (
        lambda s, w: _run(s, insert(ResidueRef.__table__).values(
            store_id='sets', subject_node_id=w['u1'], object_node_id=w['doc1'])),
        'zanzibar_residue_ref_v2 holds rows of a store that keeps sets'),
}


#: The faults the ``residue`` tier still sees (TK-389): it looks only where the committing write
#: went, so the write here goes to the damaged object. The others are bits, rows or residues no
#: write has to do with: the whole check (``full``, or by hand) is what sees them.
_BAN_ON_DOC1 = ('user:u2', 'banned', 'doc:1')
TOUCHING = {
    'a damaged body': _BAN_ON_DOC1,
    'a star not written': _BAN_ON_DOC1,
    'an exclusion not written': _BAN_ON_DOC1,
    'an exclusion written as a member': _BAN_ON_DOC1,
    'rows of residue_ref': _BAN_ON_DOC1,
    'the last star of a shape not written': _BAN_ON_DOC1,
    'a userset member not written': ('group:c#member', 'viewer', 'doc:2'),
}


@pytest.mark.parametrize('fault, tier', [
    *((f, 'residue') for f in sorted(TOUCHING)),
    *((f, tier) for f in sorted(FAULTS) for tier in ('full', 'by hand'))])
def test_the_checks_refuse_a_planted_fault(engine, monkeypatch, fault, tier):
    """Each way the set tables can differ from the residue rows, at the commit of the ``full``
    tier and by the whole check called by hand; and at the ``residue`` tier those a write to the
    damaged object comes across.

    SABOTAGE, 2026-12-27: ``residuecheck.check_residue_touched`` without
    ``_check_touched_sets`` -- every ``[..-residue]`` case
    ``DID NOT RAISE InvariantViolation``; ``check_residue_hygiene`` without its call of
    ``check_residue_sets`` -- every ``[..-by hand]`` case the same; ``pairaudit.audited_pairs`` without it -- every
    ``[..-full]`` case ``DID NOT RAISE InvariantViolation``."""
    t370._small(monkeypatch, bound=3)
    plant, says = FAULTS[fault]
    with Session(engine) as s:
        _quiet(Store, s, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC)
        w = _world(s)
        store = _quiet(Store, s, 'sets', paranoia='off' if tier == 'by hand' else tier)
        store.add_tuple('user:u2', 'reader', 'note:7')                     # the control
        s.connection()
        plant(s, w)
        with pytest.raises(InvariantViolation, match=says):
            if tier == 'by hand':
                check_residue_hygiene(s, 'sets')
            else:       # the write commits the transaction that holds the fault
                store.add_tuple(*(TOUCHING[fault] if tier == 'residue'
                                  else ('user:u0', 'reader', 'note:7')))


def test_a_dead_subject_left_in_a_set_is_an_orphan(engine):
    """A subject row whose node is gone is reported by the full audit.

    SABOTAGE, 2026-12-27, the by-subject table left out of ``pairsets._BY_NODE``:
    ``DID NOT RAISE InvariantViolation``."""
    with Session(engine) as s:
        _world(s)
        _run(s, insert(BY_SUBJECT).values(chunk=0, neg=b'L\x01\x05\x00', upos=b'L\x00',
                                          **_by(10 ** 9)))
        with pytest.raises(InvariantViolation, match='residue_by_subject_v2 keeps rows for dead'):
            list(pairaudit.audited_pairs(s, 'sets'))


def test_a_rows_store_with_set_rows_is_refused(engine):
    """A rows store that holds a star set row is refused.

    SABOTAGE, 2026-12-27, ``pairstore._set_table_with_rows`` without the star table:
    ``DID NOT RAISE InvariantViolation``."""
    from zanzibar.graphindex import pairstore
    with Session(engine) as s:
        _quiet(Store, s, 'rows', schema=t370.DSL, object_wildcard_shapes=t370.OWC)
        start_in_rows_form(s, 'rows')
        _run(s, insert(STAR).values(store_id='rows', chunk=0, body=b'L\x01\x05\x00',
                                    star_type='user', star_predicate='...', type='doc',
                                    predicate='can_view'))
        with pytest.raises(InvariantViolation, match='has rows in zanzibar_residue_star_v2'):
            list(pairstore.iter_pairs(s, 'rows'))


def _without(side: int, *, clearing: bool):
    """``residuesets.apply`` that loses the gains (or the losses) of one of ``stars``, ``neg``,
    ``upos``: the writer's fault the self-check is there for."""
    real = residuesets.apply

    def lost(session, store_id, changes):
        out = []
        for o, t, p, old, new in changes:
            was, now = set(old[side]), set(new[side])
            kept = list(new)
            kept[side] = (now | was) if clearing else (now & was)
            out.append((o, t, p, old, tuple(kept)))
        return real(session, store_id, out)
    return lost


@pytest.mark.parametrize('side, clearing, says', [
    (1, False, 'neg of subject .* lacks objects'),
    (0, True, 'star set .* has too many'),
    (1, True, 'neg of subject .* has too many'),
    (2, True, 'upos of subject .* has too many'),
])
def test_a_commit_refuses_a_lost_write(engine, monkeypatch, side, clearing, says):
    """A writer that does not write one kind of change into the sets cannot commit under
    residue paranoia: an exclusion not written, a star left behind when the residue loses it.

    SABOTAGE, 2026-12-27, ``check_invariants_cheap_residue`` without its call of
    ``check_residue_sets``: all four ``DID NOT RAISE InvariantViolation``."""
    t370._small(monkeypatch, bound=3)
    monkeypatch.setattr(residuesets, 'apply', _without(side, clearing=clearing))
    with Session(engine) as s:
        store = _quiet(Store, s, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC,
                       paranoia='residue')
        start_in_set_form(s, 'sets')
        s.commit()
        # each subject keeps a tuple elsewhere, so its node outlives its place in a residue
        for keeper in ('user:u0', 'user:u1', 'user:u2', 'group:a#member', 'group:b#member'):
            store.add_tuple(keeper, 'reader', 'note:1')
        with pytest.raises(InvariantViolation, match=says):
            for tup in RICH:
                store.add_tuple(*t370._user(tup))
            for tup in reversed(RICH):
                store.remove_tuple(*t370._user(tup))


def test_an_exclusion_and_a_lost_star_reach_the_reads(engine):
    """The control for the two wrong ALLOWs: with the fault in the stored sets (and nothing to
    check them), the reads do allow. So an equality with the oracle does see them.

    SABOTAGE, 2026-12-27, ``pairreads._Grants.into`` without ``& ~self.neg.get(chunk, 0)``:
    ``assert ('1' not in {'1', '3'})`` here, and ``assert [set(), set()] == [{'2'}, set()]``
    in the histories."""
    with Session(engine) as s:
        w = _world(s)
        store = _quiet(Store, s, 'sets', paranoia='off')

        def listed(user):
            return _docs(store, store.lookup(f'user:{user}', object_type='doc',
                                             relation='can_view'), 'can_view')
        assert '1' not in listed('u1') and '2' not in listed('u1')
        _flip(s, BY_SUBJECT, _by(w['u1']), 'neg', w['doc1'])
        _flip(s, STAR, _star(), 'body', w['doc2'])
        assert {'1', '2'} <= listed('u1')


# --------------------------------------------------------------------------- #
# The questions the write path asks before it lets go of a node
# --------------------------------------------------------------------------- #

def test_the_recorders_of_a_node_follow_the_write_under_way(engine, monkeypatch):
    """``Overlay.recorded`` keeps the database's answer; when the one object it named is
    changed in the same call, it must ask again.

    SABOTAGE, 2026-12-27, ``residuesets.recorders`` yields only the ids that are named (no
    ``(i, None, None)``): ``assert not True`` -- the answer of before the change is kept."""
    with Session(engine) as s:
        w = _world(s)
        from zanzibar.graphindex import ReachabilityIndex
        idx = ReachabilityIndex(s, 'sets')
        with idx._write_call() as m:
            assert m.sets and m.recorded(w['u1'], live=True)
            assert not m.recorded(w['u0'], live=True)
            for obj, rec in list(m.records.items()):
                del obj, rec
            named = residuesets.objects_naming(s, 'sets', [w['u1']])[w['u1']]
            for o in named:
                old = m.record(o)
                m.set_record(o, old.relation, old.stars, old.neg - {w['u1']}, old.upos)
            assert not m.recorded(w['u1'], live=True)
            assert not m.recorded(w['u1'], live=False)
        s.rollback()


def test_another_stores_subjects_and_objects_answer_nothing(engine):
    """The table by subject has no store column: an id of another store names nothing, and
    bits of another store's objects under one of our ids grant nothing.

    SABOTAGE, 2026-12-27: ``residuesets._not_foreign`` keeps every id --
    ``assert {44: BitMap([43])} == {}``; ``pairreads._Grants.add`` without ``& there`` on
    ``upos`` -- ``assert BitMap([30, 43, 2048043]) == BitMap([30])``."""
    with Session(engine) as s:
        _source(s, RICH)
        for name in ('one', 'two'):
            t370._build(s, 'src', name, sets=True)
        ids = {name: {t370._key(n): i for i, n in t370._nodes(s, name).items()}
               for name in ('one', 'two')}
        theirs = ids['two']['...', 'user', 'u1', '']
        assert residuesets.objects_naming(s, 'one', [theirs]) == {}
        assert list(residuesets.recorders(s, 'one', [theirs], [])) == [(theirs, None, None)]
        ask, of_group = ('user', '...', 'u1'), ('group', 'member', 'a')
        before = pairreads.residue_grants(s, 'one', ask)
        group = pairreads.residue_grants(s, 'one', of_group)
        assert before and group                       # both read something of their own store
        foreign = ids['two']['can_view', 'doc', '1', '']
        chunk, bit = _bits(foreign)
        a = ids['one']['member', 'group', 'a', '']
        _run(s, insert(BY_SUBJECT).values(chunk=chunk + 500, neg=b'L\x00',
                                          upos=pairsets.encode_bits(bit), **_by(a)))
        _flip(s, BY_SUBJECT, _by(a), 'upos', foreign)
        assert pairreads.residue_grants(s, 'one', ask) == before
        assert pairreads.residue_grants(s, 'one', of_group) == group


# --------------------------------------------------------------------------- #
# What it costs
# --------------------------------------------------------------------------- #

class _Heard:
    def __init__(self, engine):
        self.engine, self.said = engine, []

    def _on(self, conn, cursor, statement, parameters, context, executemany):
        rows = len(parameters) if executemany else 1
        self.said.append((' '.join(statement.split()), parameters, rows))

    def __enter__(self):
        event.listen(self.engine, 'before_cursor_execute', self._on)
        return self

    def __exit__(self, *exc):
        event.remove(self.engine, 'before_cursor_execute', self._on)

    def of(self, table: str, verb: str) -> list:
        return [x for x in self.said if re.search(rf'\b{table}\b', x[0])
                and x[0].lstrip().upper().startswith(verb)]


def _many(session, users: int, docs: int = 1) -> Store:
    """Docs that everyone may see but ``users`` banned people."""
    store = _quiet(Store, session, 'sets', schema=t370.DSL,
                   object_wildcard_shapes=t370.OWC, paranoia='off', sync=False)
    start_in_set_form(session, 'sets')
    session.commit()
    for d in range(docs):
        store.add_tuple('user:*', 'viewer', f'doc:{d}')
    for u in range(users):
        store.add_tuple(f'user:p{u}', 'banned', 'doc:0')
    store.catch_up()
    return store


def _rows_written(heard: _Heard, engine, table: str) -> int:
    """Rows the upserts of ``table`` carried (PostgreSQL: the length of the arrays)."""
    n = 0
    for _sql, parameters, rows in heard.of(table, 'INSERT'):
        if engine.dialect.name == 'sqlite':
            n += rows
        else:
            n += len(next(iter(parameters.values())))
    return n


def test_a_small_write_rewrites_only_the_rows_that_change(engine, monkeypatch):
    """Banning one more person on a doc with 40 banned people reads and writes one row of the
    table by subject (the new person's), and no star row: one statement each way.

    SABOTAGE, 2026-12-27, ``residuesets.apply`` takes ``now | was`` for ``was ^ now`` (every
    recorded subject rewritten): ``assert 41 == 1``."""
    with Session(engine) as s:
        store = _many(s, 40)
        store.add_tuple('user:late', 'banned', 'doc:0')
        with _Heard(engine) as heard:
            store.catch_up()
        reads = heard.of('zanzibar_residue_by_subject_v2', 'SELECT')
        assert len(reads) <= 2, reads
        assert _rows_written(heard, engine, 'zanzibar_residue_by_subject_v2') == 1
        assert len(heard.of('zanzibar_residue_by_subject_v2', 'INSERT')) == 1
        assert not heard.of('zanzibar_residue_star_v2', 'INSERT')
        assert not heard.of('zanzibar_residue_star_v2', 'DELETE')
        assert not heard.of('zanzibar_residue_ref_v2', '')


def test_a_forward_read_takes_one_statement_and_little_memory(engine):
    """A filtered lookup on a set store: one statement on pairs and sets together, none on the
    residue table, and no memory that goes with the number of residues.

    SABOTAGE, 2026-12-27, ``_set_ids`` reading the residue rows too: ``assert 2 == 1``, the
    statement on ``zanzibar_residue_v2`` printed first."""
    with Session(engine) as s:
        store = _many(s, 1, docs=1500)
        ask = ('...', 'user', 'somebody')
        with _Heard(engine) as heard:
            ids, _ = store.widx._forward_ids(*ask, 'doc', 'can_view')
        assert len(ids) == 1500
        assert len([q for q, _, _ in heard.said if q != 'BEGIN']) == 1, heard.said
        assert not heard.of('zanzibar_residue_v2', 'SELECT')
        tracemalloc.start()
        store.widx._forward_ids(*ask, 'doc', 'can_view')
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(peak)
        assert peak < 150_000, peak
        for kw in (dict(object_type='doc', relation='can_view'), dict(object_type='doc'), {}):
            with _Heard(engine) as heard:
                store.widx._lookup_filtered(*ask, kw.get('object_type'), kw.get('relation')) \
                    if kw else store.widx.lookup(*ask)
            assert not heard.of('zanzibar_residue_v2', 'SELECT'), kw
            on_sets = [x for x in heard.said if 'zanzibar_residue_star_v2' in x[0]]
            assert len(on_sets) == 1, (kw, heard.said)


def test_every_statement_on_the_set_tables_takes_their_key(engine):
    """SQLite's plan with no statistics, PostgreSQL's with sequential scans off (small tables
    would be scanned whatever the index): each statement of the reads and of a write that names
    a set table searches it by its key.

    SABOTAGE, 2026-12-27, ``_residue_branches`` compares ``r.subject_id + 0``:
    ``assert not ['SCAN r']`` (SQLite)."""
    with Session(engine) as s:
        store = _many(s, 30, docs=30)
        store.add_tuple('group:g#member', 'viewer', 'doc:1')
        store.catch_up()
        with _Heard(engine) as heard:
            for who in (('...', 'user', 'p3'), ('member', 'group', 'g')):
                store.widx.lookup(*who)
                store.widx._lookup_filtered(*who, 'doc', 'can_view')
                store.widx._forward_ids(*who, 'doc', 'can_view')
            store.add_tuple('user:p3', 'approved', 'doc:2')
            store.add_tuple('user:p4', 'banned', 'doc:2')
            store.catch_up()
            store.remove_tuple('user:p4', 'banned', 'doc:2')
            store.catch_up()
        said = [(q, p) for q, p, rows in heard.said
                if re.search(r'zanzibar_residue_(by_subject|star)_v2\b', q)
                and not q.upper().startswith('INSERT')]
        assert len(said) > 5
        conn = s.connection()
        for sql, parameters in said:
            if isinstance(parameters, list):
                parameters = parameters[0]
            if engine.dialect.name == 'sqlite':
                plan = [r[-1] for r in conn.exec_driver_sql(
                    f'EXPLAIN QUERY PLAN {sql}', parameters)]
                aliases = {'zanzibar_residue_by_subject_v2', 'zanzibar_residue_star_v2', 'r'}
                bad = [p for p in plan if p.startswith('SCAN') and p.split()[1] in aliases]
                assert not bad, (sql, plan)
            else:
                conn.exec_driver_sql('set local enable_seqscan = off')
                plan = [r[0] for r in conn.exec_driver_sql(f'EXPLAIN {sql}', parameters)]
                assert not [p for p in plan if 'Seq Scan on zanzibar_residue' in p], (sql, plan)


# --------------------------------------------------------------------------- #
# Cut writes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('after', [False, True])
def test_a_write_cut_at_a_statement_on_the_sets_is_never_half_committed(
        engine, monkeypatch, after):
    """Raise before (and after) each statement of a write that touches a set table; the caller
    commits anyway. The commit is refused, or the store holds all or none of the write.

    SABOTAGE, 2026-12-27, ``_interrupt._before_commit`` does not refuse: ``the star set
    ('user', '...', 'doc', 'can_view') lacks objects [16] and has too many []``. The
    overlay's own ``torn`` flag removed alone stays green: the mark refuses first."""
    t370._small(monkeypatch, bound=2)
    with Session(engine) as s:
        store = _quiet(Store, s, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC,
                       paranoia='off', sync=False)
        start_in_set_form(s, 'sets')
        s.commit()
        for tup in RICH[:4]:
            store.add_tuple(*t370._user(tup))
        store.catch_up()
        refused, done = 0, 0
        for op, tup in (('add', RICH[4]), ('add', RICH[5]), ('remove', RICH[0]),
                        ('remove', RICH[2])):
            getattr(store, f'{op}_tuple')(*t370._user(tup))
            at = 0
            while True:
                at += 1
                s.commit()
                before = t370.state(s, 'sets')
                s.connection()
                seen = []

                def cut(conn, cursor, statement, *_a, at=at, seen=seen):
                    if 'zanzibar_residue' in statement:
                        seen.append(statement)
                        if len(seen) == at:
                            raise t370.Cut(statement)
                name = 'after_cursor_execute' if after else 'before_cursor_execute'
                event.listen(engine, name, cut)
                try:
                    t370._advance(store)
                    stopped = False
                except t370.Cut:
                    stopped = True
                finally:
                    event.remove(engine, name, cut)
                if not stopped:
                    s.commit()
                    done += 1
                    break
                try:
                    s.commit()
                except (InterruptedWrite, CascadeNotRun):   # half sent, or no cascade yet
                    refused += 1
                    s.rollback()
                    assert t370.state(s, 'sets') == before
                else:
                    got = t370.state(s, 'sets')          # ``state`` checks sets against rows
                    assert got['residues'] == before['residues'], 'half a write'
                store = _quiet(Store, s, 'sets', sync=False, paranoia='off')
        assert done == 4 and refused > 8, (done, refused)


# --------------------------------------------------------------------------- #
# A reader beside a writer, on a server
# --------------------------------------------------------------------------- #

def test_a_reader_never_sees_a_star_without_its_exclusion(tmp_path):
    """One thread grants everyone and takes it back, the other bans ``p`` before each grant and
    lifts the ban after each removal: ``p`` may never see the doc, in any committed state.
    A read that took the star from one statement and the exclusion from another could list it.

    SABOTAGE, 2026-12-27, PostgreSQL, ``forward`` reading the by-subject rows in a statement of
    their own before the rest: ``assert not BitMap([4])``."""
    requires_rdbms()
    engine = shared_engine(tmp_path, 'race.db')
    with Session(engine) as s:
        _quiet(Store, s, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC)
        start_in_set_form(s, 'sets')
        s.commit()
        _quiet(Store, s, 'sets').add_tuple('user:q', 'viewer', 'doc:1')
    other = another_engine(engine)
    stop, failed = threading.Event(), []

    def write():
        try:
            with Session(other) as t:
                store = _quiet(Store, t, 'sets', paranoia='off')
                for _ in range(60):
                    store.add_tuple('user:p', 'banned', 'doc:1')
                    store.add_tuple('user:*', 'viewer', 'doc:1')
                    store.remove_tuple('user:*', 'viewer', 'doc:1')
                    store.remove_tuple('user:p', 'banned', 'doc:1')
        except Exception as exc:                                  # noqa: BLE001
            failed.append(repr(exc))
        finally:
            stop.set()

    writer = threading.Thread(target=write)
    writer.start()
    reads = stale = 0
    with Session(engine) as s:
        store = _quiet(Store, s, 'sets', paranoia='off')
        while not stop.is_set():
            for kw in (dict(object_type='doc', relation='can_view'), {}):
                res = store.lookup('user:p', **kw)
                try:
                    assert not res.node_ids or '1' not in _docs(store, res, 'can_view')
                except StaleLookupIds:      # a node died between the read and its names
                    stale += 1
                s.rollback()
            ids, _ = store.widx._forward_ids('...', 'user', 'p', 'doc', 'can_view')
            assert not ids
            s.rollback()
            reads += 1
    writer.join(60)
    other.dispose()
    assert not failed and reads > 20 and stale < reads, (failed, reads, stale)


if rdbms_dsn() is None and not rdbms_required():
    del test_a_reader_never_sees_a_star_without_its_exclusion


# --------------------------------------------------------------------------- #
# What the histories above do not reach (independent check of TK-382, 2026-12-27)
# --------------------------------------------------------------------------- #

TWO_BANS = '''
model
  schema 1.1
type user
type doc
  relations
    define viewer: [user, user:*]
    define banned: [user]
    define hidden: [user]
    define can_view: viewer but not banned
    define can_list: viewer but not hidden
'''


def test_exclusions_of_two_relations_in_one_chunk(engine):
    """Two relations with exclusions of one person have a row each for the same chunk of
    objects; a lookup that reads both keeps both. In ``t370.DSL`` one relation has exclusions.

    SABOTAGE, 2026-12-27, ``pairreads._Grants.add`` with ``self.neg[chunk] =`` for ``|=``, a
    wrong ALLOW: ``AssertionError: {}``
    (``can_list`` or ``can_view`` listed)."""
    with Session(engine) as s:
        store = _quiet(Store, s, 'sets', schema=TWO_BANS, paranoia='off')
        start_in_set_form(s, 'sets')
        s.commit()
        for tup in (('user:*', 'viewer', 'doc:1'), ('user:p', 'banned', 'doc:1'),
                    ('user:p', 'hidden', 'doc:1')):
            store.add_tuple(*tup)
        for kw in ({}, dict(object_type='doc')):
            keys = store.result_keys(store.lookup('user:p', **kw))
            assert {p for _, _, p in keys} == {'viewer', 'banned', 'hidden'}, kw
            other = store.result_keys(store.lookup('user:q', **kw))
            assert {p for _, _, p in other} >= {'can_view', 'can_list'}, kw


def test_one_write_changes_two_objects_of_a_chunk(engine):
    """SABOTAGE, 2026-12-27, ``residuesets.apply`` with ``row[at + ..] =`` for ``|=``: ``neg of
    subject 4 (doc#can_view) lacks objects [11] and has too many []``."""
    with Session(engine) as s:
        store = _quiet(Store, s, 'sets', schema=t370.DSL, object_wildcard_shapes=t370.OWC,
                       paranoia='off', sync=False)
        start_in_set_form(s, 'sets')
        s.commit()
        for op in ('add_tuple', 'remove_tuple'):
            for d in '12':
                getattr(store, op)('user:*', 'viewer', f'doc:{d}')
                getattr(store, op)('user:u1', 'banned', f'doc:{d}')
            store.catch_up()
            pairaudit.check_residue_sets(s, 'sets')


def test_a_residue_emptied_and_filled_again_in_one_write(engine):
    """SABOTAGE, 2026-12-27, ``Overlay._send_records`` reads nothing stored for a residue in
    ``reborn``: ``neg of subject 5 (doc#can_view) lacks objects [] and has too many [4]``."""
    with Session(engine) as s:
        w = _world(s)
        from zanzibar.graphindex import ReachabilityIndex
        with ReachabilityIndex(s, 'sets')._write_call() as m:
            old = m.record(w['doc1'])
            m.set_record(w['doc1'], old.relation, frozenset(), (), ())
            m.set_record(w['doc1'], old.relation, old.stars, {w['u0']}, ())
        pairaudit.check_residue_sets(s, 'sets')
        s.rollback()


def test_the_questions_about_a_recorded_node(engine):
    """A node named by ``upos`` alone is recorded; so is one whose first object is left out;
    a residue that names a node that is gone says so.

    SABOTAGE, 2026-12-27, each alone: ``objects_naming`` decodes ``neg`` alone: ``{8: BitMap([])} ==
    {8: BitMap([12])}``;
    ``recorders`` stops at the first object: ``assert [(5, None, None)] == [(5, 16, 16)]``; ``records_dead_id`` never true on sets:
    ``assert (False)``."""
    with Session(engine) as s:
        w = _world(s)
        store = _quiet(Store, s, 'sets', paranoia='off')
        store.add_tuple('user:u1', 'banned', 'doc:3')
        assert residuesets.objects_naming(s, 'sets', [w['ga']]) == {
            w['ga']: pairsets.BitMap([w['doc2']])}
        both = residuesets.objects_naming(s, 'sets', [w['u1']])[w['u1']]
        assert len(both) == 2
        for left_out in both:
            other, = both - pairsets.BitMap([left_out])
            assert list(residuesets.recorders(s, 'sets', [w['u1']], [left_out])) == [
                (w['u1'], other, other)]
        _run(s, update(Residue.__table__).where(Residue.__table__.c.object_node_id == w['doc1'])
             .values(neg=json.dumps([w['u1'], 10 ** 9])))
        with store.widx.idx._write_call() as m:
            assert m.records_dead_id(w['doc1']) and not m.records_dead_id(w['doc2'])
        s.rollback()


def test_a_reverse_read_asks_again_when_a_recorded_node_is_gone(engine, monkeypatch):
    """The names of a residue's ids come from a second statement: a node that died in between
    must not fail the read.

    SABOTAGE, 2026-12-27, ``_reverse_sets`` without its condition on ``recorded``: ``the residue of
    doc:1#can_view records node ids [5] that name no node of the reverse index``."""
    with Session(engine) as s:
        _world(s)
        store = _quiet(Store, s, 'sets', paranoia='off')
        real, calls = pairreads._nodes_of, []

        def late(*args):
            calls.append(args)
            return real(*args) if len(calls) > 1 else {}
        want = store.widx._reverse_names('can_view', 'doc', '1', 'user', '...')
        assert want[1] and want[2] == {'u1'}
        monkeypatch.setattr(pairreads, '_nodes_of', late)
        assert store.widx._reverse_names('can_view', 'doc', '1', 'user', '...') == want
        assert len(calls) == 2


@pytest.mark.parametrize('table', [BY_SUBJECT, STAR])
def test_a_rebuild_without_a_residue_set_table_is_refused(engine, table):
    """SABOTAGE, 2026-12-27, ``build._clear_pair_sets`` does not ask for the two tables: ``no such
    table: zanzibar_residue_by_subject_v2``."""
    from zanzibar.store.schema_io import TablesNotCreated
    with Session(engine) as s:
        _world(s)
        s.commit()
        table.drop(s.connection())
        s.commit()
        with pytest.raises(TablesNotCreated, match=table.name):
            rebuild_index(s, 'sets')


def test_a_residue_on_no_node_is_refused(engine):
    """Its bits have no family to go to, and left alone they could go on granting.

    SABOTAGE, 2026-12-27, ``Overlay._send_record_sets`` without the refusal: ``KeyError: 1000000000``."""
    with Session(engine) as s:
        _world(s)
        from zanzibar.graphindex import ReachabilityIndex
        # PostgreSQL's foreign key refuses the residue row itself
        with pytest.raises((InvariantViolation, IntegrityError), match='no node|violates'):
            with ReachabilityIndex(s, 'sets')._write_call() as m:
                m.set_record(10 ** 9, 'can_view', frozenset({('user', '...')}), (), ())
        s.rollback()


# --------------------------------------------------------------------------- #
# A set store of before these tables
# --------------------------------------------------------------------------- #

def test_a_set_store_from_before_the_residue_sets_is_refused(engine):
    """Every lookup, check and write refuses a store with the mark of the old set form (its
    residues have reference rows and no sets, so a lookup would leave grants out), and
    ``rebuild_index`` builds it again as sets.

    SABOTAGE, 2026-12-27, each alone: ``pairform.marked`` without the old mark --
    ``DID NOT RAISE InvariantViolation``; ``is_sets`` without its refusal -- ``the pair form of
    store 'sets' keeps changing`` for the message; ``rebuild_index`` without
    ``forget_old_form`` -- ``store 'sets' keeps its pairs as sets and its residues as rows``.
    2026-12-28: the one-statement check's sets marker found by ``pairform.marked`` -- ``DID NOT
    RAISE InvariantViolation``."""
    from zanzibar.graphindex.pairform import OLD_SETS_FORM
    from zanzibar.graphindex.models import IndexStore
    with Session(engine) as s:
        w = _world(s)
        for table in (BY_SUBJECT, STAR):
            _run(s, delete(table))
        _run(s, insert(ResidueRef.__table__).values(
                 store_id='sets', subject_node_id=w['u1'], object_node_id=w['doc1']),
             update(IndexStore.__table__).values(description=OLD_SETS_FORM))
        s.commit()
    ask = dict(object_type='doc', relation='can_view')
    calls = [lambda st: st.lookup('user:u0'), lambda st: st.lookup('user:u0', **ask),
             lambda st: st.lookup('group:a#member'),
             lambda st: st.lookup('user:u0', object_type='doc'),
             lambda st: st.lookup_bitmap('user:u0', **ask),
             lambda st: st.lookup_reverse('can_view', 'doc:1'),
             lambda st: st.widx.check('...', 'user', 'u0', 'viewer', 'doc', '1'),
             lambda st: st.widx.check('...', 'user', 'u0', 'can_view', 'doc', '1'),
             lambda st: st.add_tuple('user:u2', 'viewer', 'doc:2')]
    for call in calls:
        with Session(engine) as s, pytest.raises(InvariantViolation, match='does not read'):
            call(_quiet(Store, s, 'sets', paranoia='off'))
    with Session(engine) as s:
        rebuild_index(s, 'sets')
        assert s.get(IndexStore, 'sets').description == SETS_FORM
        store = _quiet(Store, s, 'sets', paranoia='full')
        assert _docs(store, store.lookup('user:u0', **ask), 'can_view') == {'1', '2', '3'}
        store.add_tuple('user:u2', 'viewer', 'doc:2')


# --------------------------------------------------------------------------- #
# A subject removed and made again in one transaction: its old id must leave every residue
# --------------------------------------------------------------------------- #

PAGES = '''
model
  schema 1.1
type user
type page
  relations
    define entry: [user, user:*]
    define blocked: [user]
    define view: entry but not blocked
'''
BLOCKED = ('user:a', 'blocked', 'page:p')


def _pages(s, name: str, sets: bool, **kw) -> Store:
    _quiet(Store, s, name, schema=PAGES, paranoia='off')
    (start_in_set_form if sets else start_in_rows_form)(s, name)
    s.commit()
    return _quiet(Store, s, name, **kw)


def _dead_ids(s) -> dict[str, set[int]]:
    """Ids that a residue or a reverse index names and no node has, over the whole database."""
    nodes = set(s.connection().execute(select(Node.id)).scalars())
    out: dict[str, set[int]] = {'residue': set(), 'by subject': set(), 'ref': set()}
    for neg, upos in s.connection().execute(select(Residue.neg, Residue.upos)):
        out['residue'] |= {*json.loads(neg), *json.loads(upos)} - nodes
    out['by subject'] = set(s.connection().execute(
        select(BY_SUBJECT.c.subject_id)).scalars()) - nodes
    out['ref'] = set(s.connection().execute(
        select(ResidueRef.__table__.c.subject_node_id)).scalars()) - nodes
    return {k: v for k, v in out.items() if v}


def _excluded_is_a(s, store) -> None:
    res = store.lookup_reverse('view', 'page:p')
    assert [k[2] for k in map(_key_of(s), res.excluded_node_ids)] == ['a']
    assert store.lookup_reverse_bitmap('view', 'page:p', subject_type='user') is not None
    assert not store.check('user:a', 'view', 'page:p')
    assert store.check('user:z', 'view', 'page:p')
    assert _dead_ids(s) == {}


def _key_of(s):
    nodes = {n.id: t370._key(n) for n in s.execute(select(Node)).scalars()}
    return nodes.__getitem__


@pytest.mark.parametrize('paranoia', ['off', 'residue', 'full', 'fixpoint'])
@pytest.mark.parametrize('sync', [True, False])
@pytest.mark.parametrize('sets', [False, True])
def test_a_subject_removed_and_added_again(engine, sets, sync, paranoia):
    """``user:a`` loses its only tuple and gets it back before the index catches up (async), so
    its node dies and is made again in one cascade.

    SABOTAGE, 2026-12-27, ``residuesets._not_foreign`` keeps only ids that are nodes of the
    store, the four ``[True-False-*]`` cases: ``off`` -- ``StaleLookupIds: unknown or removed
    node id(s)``; the other levels -- ``InvariantViolation`` out of ``catch_up``."""
    with Session(engine) as s:
        store = _pages(s, 'st', sets, sync=sync, paranoia=paranoia)
        store.add_tuple('user:*', 'entry', 'page:p')
        store.add_tuple(*BLOCKED)
        store.catch_up()
        old = _key_of(s)
        store.remove_tuple(*BLOCKED)
        store.add_tuple(*BLOCKED)
        store.catch_up()
        assert old
        _excluded_is_a(s, store)


@pytest.mark.parametrize('paranoia', ['off', 'residue', 'full'])
@pytest.mark.parametrize('sets', [False, True])
def test_a_sync_writer_applies_another_writers_backlog(engine, sets, paranoia):
    """The sync writer's own write is unrelated; the removal and the add it applies first are
    not its own.

    SABOTAGE, 2026-12-27, as above: ``[True-residue]`` and ``[True-full]`` -- its own
    ``add_tuple`` raises ``InvariantViolation``; ``[True-off]`` -- ``StaleLookupIds``."""
    with Session(engine) as s:
        writer = _pages(s, 'st', sets, paranoia=paranoia)
        writer.add_tuple('user:*', 'entry', 'page:p')
        writer.add_tuple(*BLOCKED)
        other = _quiet(Store, s, 'st', sync=False, paranoia=paranoia)
        other.remove_tuple(*BLOCKED)
        other.add_tuple(*BLOCKED)
        writer.add_tuple('user:b', 'blocked', 'page:q')
        _excluded_is_a(s, writer)


def _alone(stored) -> list:
    """The tuples that are the only one of their subject."""
    n = Counter(t[:3] for t in stored)
    return sorted(t for t in stored if n[t[:3]] == 1 and t[2] != '*')


@pytest.mark.parametrize('seed, paranoia', [(1, 'off'), (9, 'residue')])
def test_histories_with_a_backlog_leave_no_dead_id(engine, monkeypatch, seed, paranoia):
    """As the histories above, but the index catches up over several writes at once, and a
    backlog often takes a subject's last tuple away and gives it back. The histories above
    catch up after every write, so no node ever died and was made again in one cascade.

    SABOTAGE, 2026-12-27, ``residuesets._not_foreign`` as above, seeds 1 and 9: ``[1-off]``
    ``assert {'by subject': {86}, 'residue': {86}} == {}``, ``[9-residue]`` red too."""
    t370._small(monkeypatch, bound=50_000)
    seen: Counter = Counter()
    r = random.Random(seed)
    with Session(engine) as s:
        everyone = [('...', 'user', '*', 'viewer', 'doc', d) for d in '12']
        twins = t370.Twins(s, sync=False, start=t370.CHAINS + everyone, paranoia=paranoia)

        def stage(op, tup):
            for store in twins.stores.values():
                getattr(store, f'{op}_tuple')(*t370._user(tup))
            (twins.stored.add if op == 'add' else twins.stored.discard)(tup)

        def ids_by_key():
            return {(n.store_id, t370._key(n)): n.id for n in s.execute(select(Node)).scalars()}

        for _round in range(24):
            before = ids_by_key()
            for _write in range(r.randint(1, 4)):
                often = [t for t in t370.POOL if t not in twins.stored
                         and (t[2] == '*' or t[3] == 'banned')]
                alone, turn = _alone(twins.stored), r.random()
                if alone and turn < 0.4:                     # away and back
                    tup = r.choice(alone)
                    stage('remove', tup)
                    stage('add', tup)
                elif twins.stored and turn < 0.6:
                    stage('remove', r.choice(sorted(twins.stored)))
                else:
                    tup = r.choice(often if often and turn < 0.85 else
                                   [t for t in t370.POOL if t not in twins.stored])
                    try:
                        stage('add', tup)
                    except ValueError:          # a cycle of groups: refused alike
                        seen['refused'] += 1
            for store in twins.stores.values():
                store.catch_up()
            assert _dead_ids(s) == {}
            seen['reborn'] += sum(before[k] != i for k, i in ids_by_key().items() if k in before)
            twins.same(seen)
            answers(twins, seen)
    floors = {'reborn': 2, 'listed': 40, 'excluded': 5}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}, seen


def test_a_node_id_is_not_used_again(engine, monkeypatch):
    """What the reverse index rests on: a committed node id names one node for ever, in every
    store of the database, so a row left for a gone id never comes to mean somebody else. A
    rolled back transaction gives SQLite its ids back, with every row that named them. (An
    SQLite ``zanzibar_node_v2`` table without AUTOINCREMENT would break this; ``Store`` refuses
    one, ``tests/test_tk154_stale_lookup_ids.py``.)

    SABOTAGE, 2026-12-27, ``Node`` without ``sqlite_autoincrement``: ``TablesOutdated``; with
    the refusal in ``schema_io.refuse_reusable_node_ids`` off as well, ``assert (set())`` at
    the first id taken again."""
    def ids():
        return set(s.connection().execute(select(Node.id)).scalars())
    with Session(engine) as s:
        one = _pages(s, 'one', True, paranoia='off')
        two = _pages(s, 'two', True, paranoia='off')
        one.add_tuple('user:*', 'entry', 'page:p')
        ever = ids()
        for store in (two, one, two):
            one.add_tuple('user:last', 'blocked', 'page:p')       # the highest ids there are
            gone = ids() - ever
            ever |= gone
            one.remove_tuple('user:last', 'blocked', 'page:p')
            assert gone and not gone & ids()
            store.add_tuple('user:next', 'blocked', 'page:n')
            new = ids() - ever
            assert new and min(new) > max(ever), (new, ever)
            ever |= new
            store.remove_tuple('user:next', 'blocked', 'page:n')
        rebuild_index(s, 'one')
        rebuilt = {n.id for n in t370._nodes(s, 'one').values()}
        assert min(rebuilt) > max(ever)

        def fail(_session):
            raise RuntimeError('commit refused')
        one = _quiet(Store, s, 'one', paranoia='off')
        with monkeypatch.context() as patch:
            patch.setattr('zanzibar.store._store.commit_owned', fail)
            with pytest.raises(RuntimeError, match='commit refused'):
                one.add_tuple('user:undone', 'blocked', 'page:p')
        one = _quiet(Store, s, 'one', paranoia='off')
        one.add_tuple('user:other', 'entry', 'page:q')
        assert _dead_ids(s) == {}
        assert one.check('user:other', 'view', 'page:p') and one.check('user:other', 'view',
                                                                       'page:q')
        assert not one.lookup_reverse('view', 'page:p').excluded_node_ids


def test_a_gone_id_of_another_store_reaches_no_object_of_this_one(engine):
    """The rows by subject say no store, and an id whose node is gone cannot be asked: the
    objects found are cut to the asking store's.

    SABOTAGE, 2026-12-27, ``overlay.Overlay._recorders_stored`` without the store test:
    ``assert [('doc', 'can_view', '1')] == []``."""
    from zanzibar.graphindex import ReachabilityIndex
    with Session(engine) as s:
        _source(s, RICH)
        for name in ('one', 'two'):
            t370._build(s, 'src', name, sets=True)
        theirs = {t370._key(n): i for i, n in t370._nodes(s, 'two').items()}
        chunk, bit = _bits(theirs['can_view', 'doc', '1', ''])
        gone = 10 ** 9
        _run(s, insert(BY_SUBJECT).values(chunk=chunk, neg=pairsets.encode_bits(bit),
                                          upos=b'L\x00', **_by(gone)))
        for name, found in (('one', []), ('two', [('doc', 'can_view', '1')])):
            with ReachabilityIndex(s, name)._write_call() as m:
                assert m.recorders([gone]) == found
        s.rollback()


TWICE = PAGES + '    define read: entry but not blocked\n'


@pytest.mark.parametrize('paranoia', ['off', 'residue'])
@pytest.mark.parametrize('sets', [False, True])
def test_every_object_that_named_a_dead_subject_is_found(engine, monkeypatch, sets, paranoia):
    """``user:a`` dies and is made again in one cascade while residues of two relations, on pages
    in several chunks, name it: a subject has a row for each relation and chunk, and all count.

    SABOTAGE, 2026-12-28, ``residuesets.objects_naming`` keeps only the last row of a subject
    (``out[s] = BitMap(...)``): ``[True-off]`` and ``[True-residue]`` red."""
    t370._small(monkeypatch, bound=50_000)
    pages = [f'page:p{i}' for i in range(6)]
    with Session(engine) as s:
        _quiet(Store, s, 'st', schema=TWICE, paranoia='off')
        (start_in_set_form if sets else start_in_rows_form)(s, 'st')
        s.commit()
        store = _quiet(Store, s, 'st', sync=False, paranoia=paranoia)
        for page in pages:
            store.add_tuple('user:*', 'entry', page)
            store.add_tuple('user:a', 'blocked', page)
        store.catch_up()
        if sets:
            rows = s.connection().execute(select(BY_SUBJECT.c.predicate, BY_SUBJECT.c.chunk)).all()
            assert len({p for p, _ in rows}) == 2 and len({c for _, c in rows}) > 1
        for op in (store.remove_tuple, store.add_tuple):
            for page in pages:
                op('user:a', 'blocked', page)
        store.catch_up()
        assert _dead_ids(s) == {}
        for page in pages:
            for relation in ('view', 'read'):
                assert len(store.lookup_reverse(relation, page).excluded_node_ids) == 1
                assert not store.check('user:a', relation, page)
                assert store.check('user:z', relation, page)


GROUPS_IN = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user]
type page
  relations
    define entry: [user, group#member]
    define blocked: [user]
    define view: entry but not blocked
    define read: entry but not blocked
'''


def test_grants_of_a_group_by_two_relations_in_one_chunk(engine):
    """A group has a grant without a pair (``upos``) on one page in two relations: two rows of
    one chunk, and the lookup joins them.

    SABOTAGE, 2026-12-28, ``pairreads._Grants.add``, ``=`` for ``|=`` on ``upos``: the grant of
    one relation is left out."""
    with Session(engine) as s:
        _quiet(Store, s, 'st', schema=GROUPS_IN, paranoia='off')
        start_in_set_form(s, 'st')
        s.commit()
        store = _quiet(Store, s, 'st', paranoia='full')
        store.add_tuple('group:g#member', 'entry', 'page:p')
        rows = s.connection().execute(select(BY_SUBJECT.c.predicate, BY_SUBJECT.c.chunk)).all()
        assert len(rows) == 2 and len({c for _, c in rows}) == 1
        keys = store.result_keys(store.lookup('group:g#member'))
        assert {('page', 'p', 'view'), ('page', 'p', 'read')} <= set(keys)
