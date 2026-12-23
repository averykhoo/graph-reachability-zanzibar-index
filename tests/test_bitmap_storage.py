"""TK-332 design stage 1: the bitmap engine's storage layer.

What this file pins (each group below says which instrument it uses):

* the ``SetOps`` serialize/deserialize seam, both implementations, in both directions;
* per-type never-reused ordinals and mention counts, ghosts included;
* L0 adjacency in both directions, star flags both ways, whole and segmented layouts, the
  segment boundary around 65,536 ordinals;
* byte-level restoration: add then remove returns the stored rows byte for byte, and
  equals a fresh ``rebuild()``;
* the internal read API;
* BI1 and BI4 (``check_invariants``) seen RED under planted corruption and under planted
  code sabotage.

INSTRUMENT CONTROL. The decoders in this file (``dump``) read the raw tables with plain SQL
and ``pyroaring.BitMap.deserialize`` directly, never through ``BitmapView`` or the
``SetOps`` seam, so a bug in the store's own reader or writer is not mirrored here. They
are controlled by ``test_the_independent_dump_agrees_with_the_store_reads`` (same answers
as the store on a healthy view) and by the sabotage tests, which feed the SAME dump a
broken view and expect it to see the break.

SABOTAGE (2026-12-23, TK-332 stage 1; each planted alone on a healthy view, the literal
first violation line observed under RoaringSets, then the plant removed; the tests below
keep them red-detecting). Every message is prefixed by "N bitmap-store invariant
violation(s):".

    planted corruption                         -> what ``check_invariants`` said
    delete a ``zanzibar_bm_obj`` row            -> BI1: obj table is missing 2 tuple(s) of RelationTuple, first ('...', 'user', 'a', 'member', 'group', 'g')
    add a bit to a ``zanzibar_bm_subj`` blob    -> BI1: subj table holds 1 tuple(s) not in RelationTuple, first ('...', 'user', 'b', 'member', 'group', 'h')
    mentions of user:b set to 5 (recount 1)     -> BI4: mentions of user:b is 5, recount is 1
    delete the entity row of group:g            -> BI4: group:g is mentioned 3x but has no entity row   (8 violations: every bitmap holding its ordinal 0 too)
    clear a star flag on a ``zanzibar_bm_obj``  -> BI1: obj table is missing 1 tuple(s) of RelationTuple, first ('...', 'user', '*', 'viewer', 'doc', 'd')
    leave an empty row for an emptied group     -> BI1: subj ('doc', 'viewer', 'user', '...', 77) is not in canonical layout: stored segs [-1], canonical segs []   (and the BI4 dangling ordinal 77)
    move segment row 1 to seg 2 (65,537 members)-> BI1: obj ('group', 'member', 0, 'user', '...') seg 2 holds ordinal 65536 of block 1   (and "not in canonical layout: stored segs [0, 2], canonical segs [0, 1]")

    planted code sabotage                       -> what the invariant said
    remove() skips the zanzibar_bm_obj half     -> BI1: obj table holds 1 tuple(s) not in RelationTuple, first ('...', 'user', 'b', 'member', 'group', 'g')
    remove() skips the mentions release         -> BI4: mentions of user:b is 1, recount is 0
    segment split off by one (``_plan``)        -> BI1: obj ('group', 'member', 0, 'user', '...') seg 1 holds ordinal 65535 of block 0   (``assert_blocks``, which does not call the store, also fails)

The exact lines are asserted (``match=``) in the tests, so a drift in a message turns this
file red rather than leaving the docstring stale.
"""
import random
import warnings

import pytest
from pyroaring import BitMap
from sqlalchemy import delete, event, insert, text, update
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.bitmapengine import (STAR, WHOLE, BitmapEngine, BitmapView, BmEntity, BmObj,
                                   BmStore, BmSubj, SEGMENT_THRESHOLD)
from zanzibar.bitmapengine import storage as storage_mod
from zanzibar.schema import AdmissionRejected
from zanzibar.setengine import ALL_SETOPS, PySets, RoaringSets, SetEngine
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.setengine.models import RelationTuple

SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user, user:*, group#member]
type doc
  relations
    define viewer: [user, user:*, group#member]
"""

OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)


@pytest.fixture
def db():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False},
                           poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def T(s_name, relation, o_type, o_name, *, s_type='user', s_pred='...'):
    return (s_pred, s_type, s_name, relation, o_type, o_name)


# ---------------------------------------------------------------------------------------
# Independent instrument: raw SQL + pyroaring, no BitmapView, no SetOps seam
# ---------------------------------------------------------------------------------------

def dump(session, store_id):
    """(entities, subj, obj, raw): entities {(type, name): (ordinal, mentions)}; subj / obj
    {key: {seg: (star, sorted values)}}; raw {(table, key, seg): (star, bytes)}."""
    entities = {(r.type, r.name): (r.ordinal, r.mentions) for r in session.execute(
        text('select type, name, ordinal, mentions from zanzibar_bm_entity '
             'where store_id = :s'), {'s': store_id})}
    out = []
    raw = {}
    for table, cols in (('zanzibar_bm_subj', 'obj_type, relation, subj_type, subj_pred, subj_ord'),
                        ('zanzibar_bm_obj', 'obj_type, relation, obj_ord, subj_type, subj_pred')):
        groups = {}
        for r in session.execute(text(f'select {cols}, seg, star, blob from {table} '
                                      f'where store_id = :s'), {'s': store_id}):
            key, seg = tuple(r[:5]), r[5]
            blob = bytes(r[7])
            groups.setdefault(key, {})[seg] = (bool(r[6]), sorted(BitMap.deserialize(blob)))
            raw[(table, key, seg)] = (bool(r[6]), blob)
        out.append(groups)
    return entities, out[0], out[1], raw


def names_view(session, store_id):
    """The stored view as a set of name-level tuples, decoded from BOTH tables, plus the
    entity map restricted to mentioned entities. Ordinal allocation does not show."""
    entities, subj, obj, _ = dump(session, store_id)
    by_ord = {(t, o): n for (t, n), (o, _m) in entities.items()}

    def nm(t, o):
        return '*' if o == STAR else by_ord[(t, o)]

    from_subj, from_obj = set(), set()
    for (o_type, rel, s_type, s_pred, s_ord), segs in subj.items():
        for star, vals in segs.values():
            from_subj.update((s_pred, s_type, nm(s_type, s_ord), rel, o_type, nm(o_type, v))
                             for v in vals)
            if star:
                from_subj.add((s_pred, s_type, nm(s_type, s_ord), rel, o_type, '*'))
    for (o_type, rel, o_ord, s_type, s_pred), segs in obj.items():
        for star, vals in segs.values():
            from_obj.update((s_pred, s_type, nm(s_type, v), rel, o_type, nm(o_type, o_ord))
                            for v in vals)
            if star:
                from_obj.add((s_pred, s_type, '*', rel, o_type, nm(o_type, o_ord)))
    mentioned = {k: m for k, (_o, m) in entities.items() if m > 0}
    return from_subj, from_obj, mentioned


def assert_blocks(session, store_id):
    """Independent layout assertion: a segment row holds only its own 65,536-block, and the
    star flag sits on the lowest seg."""
    _, subj, obj, _ = dump(session, store_id)
    for groups in (subj, obj):
        for key, segs in groups.items():
            for seg, (_star, vals) in segs.items():
                if seg != WHOLE:
                    assert all(v >> 16 == seg for v in vals), (key, seg)
            if WHOLE in segs:
                assert list(segs) == [WHOLE], (key, sorted(segs))
            stars = [s for s, (st, _v) in segs.items() if st]
            assert stars in ([], [min(segs)]), (key, stars)


class Harness:
    """Drives ``BitmapView`` directly (no admission) and keeps ``RelationTuple`` in step,
    so the store can be audited against real truth at scale and on arbitrary tuples."""

    def __init__(self, session, ops, *, threshold=SEGMENT_THRESHOLD, store_id='h'):
        self.session, self.store_id = session, store_id
        self.store = BitmapView(session, store_id, ops, segment_threshold=threshold)
        self.store.open()

    def add(self, t):
        s_pred, s_type, s_name, rel, o_type, o_name = t
        self.session.add(RelationTuple(
            store_id=self.store_id, subject_predicate=s_pred, subject_type=s_type,
            subject_name=s_name, relation=rel, object_type=o_type, object_name=o_name))
        self.session.flush()
        return self.store.apply_add(*t)

    def remove(self, t):
        s_pred, s_type, s_name, rel, o_type, o_name = t
        self.session.execute(delete(RelationTuple.__table__).where(
            RelationTuple.__table__.c.store_id == self.store_id,
            RelationTuple.__table__.c.subject_predicate == s_pred,
            RelationTuple.__table__.c.subject_type == s_type,
            RelationTuple.__table__.c.subject_name == s_name,
            RelationTuple.__table__.c.relation == rel,
            RelationTuple.__table__.c.object_type == o_type,
            RelationTuple.__table__.c.object_name == o_name))
        return self.store.apply_remove(*t)

    def truth(self):
        return {(r.subject_predicate, r.subject_type, r.subject_name, r.relation,
                 r.object_type, r.object_name)
                for r in self.session.execute(text(
                    'select subject_predicate, subject_type, subject_name, relation, '
                    'object_type, object_name from zanzibar_relation_tuple where store_id = :s'),
                    {'s': self.store_id})}


def bulk_members(session, n, *, store_id='big', group='g', first=0):
    """n RelationTuple rows ``user:u<i> member group:<group>``, inserted in id order, with
    no store write (the caller ``rebuild()``s, which is the bulk path)."""
    session.execute(insert(RelationTuple.__table__), [
        dict(store_id=store_id, subject_predicate='...', subject_type='user',
             subject_name=f'u{i}', relation='member', object_type='group',
             object_name=group, created_at=0.0) for i in range(first, first + n)])


# ---------------------------------------------------------------------------------------
# 1. The SetOps seam
# ---------------------------------------------------------------------------------------

def _samples():
    rnd = random.Random(332)
    yield set()
    yield {0}
    yield {0xFFFFFFFF}
    yield {65535, 65536}                                   # two containers
    yield set(range(0, 70000))                             # runs under roaring, bitset under py
    yield set(rnd.sample(range(2 ** 32), 200))
    yield set(rnd.sample(range(1 << 18), 9000))            # array and bitset containers
    yield set(range(4096)) | {70000}                       # exactly the array limit
    yield set(range(4097))                                 # one past it


@OPS
def test_serialize_round_trips_and_reads_across_implementations(ops):
    """Both ``SetOps`` write and read the portable roaring format, in both directions and
    for frozen as well as mutable sets; ``deserialize`` hands back a mutable set. The
    reference reader/writer is pyroaring itself, not the seam."""
    for values in _samples():
        mutable, frozen = ops.new(sorted(values)), ops.freeze(sorted(values))
        for s in (mutable, frozen):
            blob = ops.serialize(s)
            assert isinstance(blob, bytes)
            back = ops.deserialize(blob)
            assert set(back) == values
            back.add(1 << 31)                                  # mutable
            assert set(BitMap.deserialize(blob)) == values     # pyroaring reads our bytes
            for other in ALL_SETOPS:
                assert set(other.deserialize(blob)) == values
        assert set(ops.deserialize(BitMap(sorted(values)).serialize())) == values
    assert set(ops.deserialize(_run_optimized(range(10)).serialize())) == set(range(10))


def _run_optimized(values):
    bm = BitMap(values)
    bm.run_optimize()
    return bm


def test_pysets_refuses_bad_input_and_bad_bytes():
    with pytest.raises(ValueError, match='uint32'):
        PySets.serialize({2 ** 32})
    with pytest.raises(ValueError, match='uint32'):
        PySets.serialize({-1})
    with pytest.raises(ValueError, match='unknown roaring cookie'):
        PySets.deserialize(b'\x01\x02\x03\x04\x00\x00\x00\x00')
    with pytest.raises(ValueError, match='truncated'):
        PySets.deserialize(PySets.serialize({1, 2, 3})[:-1])


def test_the_seam_kept_its_old_members():
    """The existing members still behave exactly as before the stage-1 edit."""
    assert repr(PySets) == "SetOps('py')"
    assert PySets.new([3, 1]) == {1, 3} and PySets.freeze([2]) == frozenset({2})
    acc = PySets.new([1])
    PySets.update(acc, (2, 3))
    assert acc == {1, 2, 3}
    if RoaringSets is not None:
        acc = RoaringSets.new([1])
        RoaringSets.update(acc, BitMap([2, 3]))
        assert list(acc) == [1, 2, 3]


# ---------------------------------------------------------------------------------------
# 2. Ordinals, mentions, ghosts, no-ops
# ---------------------------------------------------------------------------------------

@OPS
def test_a_duplicate_add_and_an_absent_remove_change_nothing(db, ops):
    h = Harness(db, ops)
    t = T('a', 'member', 'group', 'g')
    assert h.add(t) is True
    before = (dump(db, 'h'), h.store.header())
    assert h.store.apply_add(*t) is False                        # duplicate
    assert h.store.apply_remove(*T('zz', 'member', 'group', 'g')) is False   # absent
    assert (dump(db, 'h'), h.store.header()) == before
    assert h.store.mentions('user', 'a') == 1 and h.store.mentions('group', 'g') == 1


@OPS
def test_engine_level_noops_and_refusals_change_nothing(db, ops):
    """The engine's refusals are the set engine's (admission is delegated) and are raised
    before any L0 write; a duplicate add returns False and moves no count."""
    eng = BitmapEngine(db, 'e', SCHEMA, set_ops=ops)
    assert eng.add('...', 'user', 'a', 'member', 'group', 'g') is True
    eng.add('member', 'group', 'a', 'member', 'group', 'b')
    before = (dump(db, 'e'), eng.store.header())
    assert eng.add_tuple('...', 'user', 'a', 'member', 'group', 'g') is False
    for refused in (lambda: eng.add('member', 'group', 'b', 'member', 'group', 'a'),   # cycle
                    lambda: eng.add('...', 'user', 'a', 'nope', 'group', 'g'),         # relation
                    lambda: eng.add('...', 'user', 'a b', 'member', 'group', 'g'),     # identifier
                    lambda: eng.remove('...', 'user', 'zz', 'member', 'group', 'g')):  # absent
        with pytest.raises(AdmissionRejected):
            refused()
    assert (dump(db, 'e'), eng.store.header()) == before
    eng.check_invariants()


@OPS
def test_ordinals_are_per_type_dense_and_never_reused(db, ops):
    h = Harness(db, ops)
    h.add(T('a', 'member', 'group', 'g1'))
    h.add(T('b', 'member', 'group', 'g2'))
    st = h.store
    assert [st.ordinal('user', n) for n in 'ab'] == [0, 1]
    assert [st.ordinal('group', n) for n in ('g1', 'g2')] == [0, 1]      # its own counter
    h.remove(T('a', 'member', 'group', 'g1'))
    assert st.mentions('user', 'a') == 0 and st.ordinal('user', 'a') == 0   # ghost keeps it
    h.add(T('c', 'member', 'group', 'g1'))
    assert st.ordinal('user', 'c') == 2                      # a's ordinal 0 is NOT reused
    h.add(T('a', 'member', 'group', 'g1'))
    assert st.ordinal('user', 'a') == 0                      # ... and a gets its own back
    assert st.mentions('user', 'a') == 1
    h.store.check_invariants()


@OPS
def test_mentions_count_both_positions_and_a_self_mention_twice(db, ops):
    h = Harness(db, ops)
    h.add(T('g', 'member', 'group', 'g', s_type='group', s_pred='member'))   # group:g#member of group:g
    assert h.store.mentions('group', 'g') == 2
    h.add(T('a', 'member', 'group', 'g'))
    h.add(T('a', 'viewer', 'doc', 'd'))
    assert (h.store.mentions('user', 'a'), h.store.mentions('group', 'g')) == (2, 3)
    h.remove(T('g', 'member', 'group', 'g', s_type='group', s_pred='member'))
    assert h.store.mentions('group', 'g') == 1
    h.store.check_invariants()


@OPS
def test_ghosts_are_not_population_and_stars_have_no_entity_row(db, ops):
    h = Harness(db, ops)
    st = h.store
    assert st.ordinal('user', 'never') is None                # never mentioned: no row at all
    assert st.ordinal('user', '*') == STAR
    h.add(T('a', 'viewer', 'doc', 'd'))
    h.add(T('*', 'viewer', 'doc', 'd'))
    assert set(st.population('user')) == {0}                  # only a; the star is not an entity
    assert db.execute(text("select count(*) from zanzibar_bm_entity where name = '*'")).scalar() == 0
    h.remove(T('a', 'viewer', 'doc', 'd'))
    assert set(st.population('user')) == set()                # a is a ghost now
    assert st.ordinal('user', 'a') == 0 and st.mentions('user', 'a') == 0
    st.check_invariants()                                      # a ghost row is legal
    st.rebuild()
    assert st.ordinal('user', 'a') is None                    # rebuild compacts the ghost away
    st.check_invariants()


@OPS
def test_star_flags_in_both_directions(db, ops):
    eng = BitmapEngine(db, 's', SCHEMA, set_ops=ops,
                       object_wildcard_shapes=frozenset({('doc', 'viewer')}))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                        # UnprovenExtensionWarning
        eng.add('...', 'user', 'a', 'viewer', 'doc', '*')      # object wildcard
        eng.add('...', 'user', '*', 'viewer', 'doc', 'd1')     # subject wildcard
        eng.add('...', 'user', '*', 'viewer', 'doc', '*')      # both
    st = eng.store
    a = st.ordinal('user', 'a')
    d1 = st.ordinal('doc', 'd1')
    assert a == 0 and d1 == 0
    # subject side: a holds viewer on doc:* (star flag), the user:* row holds d1 and doc:*
    assert st.subj_row('doc', 'viewer', 'user', '...', a)[1] is True
    assert set(st.subj_row('doc', 'viewer', 'user', '...', a)[0]) == set()
    star_row = st.subj_row('doc', 'viewer', 'user', '...', STAR)
    assert (set(star_row.bitmap), star_row.star) == ({d1}, True)
    # object side: doc:d1 names user:* (star flag); doc:* names a and user:*
    d1_row = st.obj_row('doc', 'viewer', d1, 'user', '...')
    assert (set(d1_row.bitmap), d1_row.star) == (set(), True)
    wild = st.obj_row('doc', 'viewer', STAR, 'user', '...')
    assert (set(wild.bitmap), wild.star) == ({a}, True)
    eng.check_invariants()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        eng.remove('...', 'user', '*', 'viewer', 'doc', '*')
        eng.remove('...', 'user', 'a', 'viewer', 'doc', '*')
    gone = st.obj_row('doc', 'viewer', STAR, 'user', '...')
    assert len(gone.bitmap) == 0 and gone.star is False
    eng.check_invariants()


# ---------------------------------------------------------------------------------------
# 3. Layout: whole versus segments, and the 65,536 boundary
# ---------------------------------------------------------------------------------------

def test_the_layout_cut_is_the_no_run_portable_size():
    """``_portable_size`` is the byte length ``PySets.serialize`` really produces, so the
    cut does not depend on which implementation writes."""
    rnd = random.Random(7)
    for values in list(_samples()) + [set(rnd.sample(range(300000), 5000))]:
        assert storage_mod._portable_size(sorted(values)) == len(PySets.serialize(values))
    # Single block of n values: 16 + 2n bytes, whole up to the threshold, one segment past it.
    for n in (3, 40):
        vals = list(range(n))
        size = storage_mod._portable_size(vals)
        assert size == 16 + 2 * n
        assert storage_mod._plan(vals, False, size) == {WHOLE: (False, vals)}
        assert storage_mod._plan(vals, False, size - 1) == {0: (False, vals)}
    assert storage_mod._plan([], False, 0) == {}
    # The star flag rides on the LOWEST seg only (a one-block group cannot tell the difference).
    assert storage_mod._plan([0, 70000, 140000], True, 0) == {
        0: (True, [0]), 1: (False, [70000]), 2: (False, [140000])}
    assert storage_mod._plan([], True, 0) == {WHOLE: (True, [])}      # star-only: always whole


@OPS
def test_whole_to_segments_flips_at_the_threshold_and_back(db, ops):
    n0 = 20
    threshold = 16 + 2 * n0
    h = Harness(db, ops, threshold=threshold)
    for i in range(n0):
        h.add(T(f'u{i}', 'member', 'group', 'g'))
    _, _, obj, _ = dump(db, 'h')
    assert list(obj[('group', 'member', 0, 'user', '...')]) == [WHOLE]       # exactly at the cut
    h.add(T('u20', 'member', 'group', 'g'))
    _, _, obj, _ = dump(db, 'h')
    assert list(obj[('group', 'member', 0, 'user', '...')]) == [0]           # one past it
    h.store.check_invariants()
    h.remove(T('u20', 'member', 'group', 'g'))
    _, _, obj, _ = dump(db, 'h')
    assert list(obj[('group', 'member', 0, 'user', '...')]) == [WHOLE]       # and back
    h.store.check_invariants()
    assert_blocks(db, 'h')


@OPS
def test_segment_boundary_around_65536_ordinals(db, ops):
    """Ordinals 0..n-1 of one group's member bitmap, built in bulk then edited one tuple at
    a time, around the 65,536 container boundary and the 4,096 array/bitset limit."""
    n = 65536
    bulk_members(db, n, store_id='big')
    st = BitmapView(db, 'big', ops)
    st.rebuild()
    key = ('group', 'member', 0, 'user', '...')

    def segs():
        _, _, obj, _ = dump(db, 'big')
        return {seg: (star, (vals[0], vals[-1], len(vals))) for seg, (star, vals) in obj[key].items()}

    assert st.ordinal('user', 'u65535') == 65535
    assert segs() == {0: (False, (0, 65535, 65536))}          # a full block: segmented, one seg
    # Edit across the boundary through the incremental path.
    def add(i):
        db.add(RelationTuple(store_id='big', subject_predicate='...', subject_type='user',
                             subject_name=f'u{i}', relation='member', object_type='group',
                             object_name='g'))
        db.flush()
        assert st.apply_add('...', 'user', f'u{i}', 'member', 'group', 'g')

    add(n)                                                     # ordinal 65536: first of block 1
    assert st.ordinal('user', f'u{n}') == 65536
    assert segs() == {0: (False, (0, 65535, 65536)), 1: (False, (65536, 65536, 1))}
    add(n + 1)
    assert segs()[1] == (False, (65536, 65537, 2))
    assert set(st.obj_row('group', 'member', 0, 'user', '...').bitmap) == set(range(n + 2))
    assert set(st.names('user', [65535, 65536, 65537]).values()) == {'u65535', 'u65536', 'u65537'}
    # Remove the lone block-1 pair: block 1's row must disappear, block 0 stay byte-equal.
    raw_before = dump(db, 'big')[3]
    for i in (n + 1, n):
        db.execute(delete(RelationTuple.__table__).where(
            RelationTuple.__table__.c.store_id == 'big',
            RelationTuple.__table__.c.subject_name == f'u{i}'))
        assert st.apply_remove('...', 'user', f'u{i}', 'member', 'group', 'g')
    assert segs() == {0: (False, (0, 65535, 65536))}
    raw_after = dump(db, 'big')[3]
    obj_key = [k for k in raw_after if k[0] == 'zanzibar_bm_obj' and k[1] == key]
    assert obj_key == [('zanzibar_bm_obj', key, 0)]
    assert raw_after[('zanzibar_bm_obj', key, 0)] == raw_before[('zanzibar_bm_obj', key, 0)]
    st.check_invariants()
    assert_blocks(db, 'big')


@OPS
def test_the_default_cut_sits_between_4088_and_4089_members(db, ops):
    """16 + 2n bytes: 4088 members is exactly 8192 (whole), 4089 is 8194 (one segment)."""
    bulk_members(db, 4090, store_id='cut')
    st = BitmapView(db, 'cut', ops)
    st.rebuild()
    key = ('group', 'member', 0, 'user', '...')

    def layout():
        return list(dump(db, 'cut')[2][key])

    assert layout() == [0]                                      # 4090 values
    for name, expect in (('u4089', [0]), ('u4088', [WHOLE])):   # 4089 values, then 4088
        db.execute(delete(RelationTuple.__table__).where(
            RelationTuple.__table__.c.store_id == 'cut',
            RelationTuple.__table__.c.subject_name == name))
        assert st.apply_remove('...', 'user', name, 'member', 'group', 'g')
        assert layout() == expect
    st.check_invariants()


@OPS
def test_stars_and_segments_together_put_the_flag_on_the_first_row(db, ops):
    h = Harness(db, ops, threshold=30)
    for i in range(10):
        h.add(T(f'u{i}', 'viewer', 'doc', 'd'))
    h.add(T('*', 'viewer', 'doc', 'd'))
    _, _, obj, _ = dump(db, 'h')
    segs = obj[('doc', 'viewer', 0, 'user', '...')]
    assert list(segs) == [0] and segs[0][0] is True            # segmented (10 values > cut), star set
    h.store.check_invariants()
    assert_blocks(db, 'h')
    # A star-only group is one whole row with an empty bitmap.
    h2 = Harness(db, ops, store_id='h2')
    h2.add(T('*', 'viewer', 'doc', 'e'))
    _, _, obj2, _ = dump(db, 'h2')
    assert obj2[('doc', 'viewer', 0, 'user', '...')] == {WHOLE: (True, [])}


# ---------------------------------------------------------------------------------------
# 4. Byte-level restoration and rebuild
# ---------------------------------------------------------------------------------------

BASE = [T(f'u{i}', 'member', 'group', f'g{i % 3}') for i in range(12)] + [
    T('g0', 'member', 'group', 'g1', s_type='group', s_pred='member'),
    T('u1', 'viewer', 'doc', 'd1'), T('*', 'viewer', 'doc', 'd2'),
    T('g1', 'viewer', 'doc', 'd1', s_type='group', s_pred='member')]
EXTRA = [T('n1', 'member', 'group', 'g0'), T('n1', 'viewer', 'doc', 'd1'),
         T('n2', 'member', 'group', 'gNEW'), T('*', 'viewer', 'doc', 'd1'),
         T('u1', 'member', 'group', 'gNEW'), T('gNEW', 'member', 'group', 'g2',
                                               s_type='group', s_pred='member')]


def tables_only(raw):
    return {k: v for k, v in raw.items()}


def live_entities(entities):
    return {k: v for k, v in entities.items() if v[1] > 0}


@OPS
@pytest.mark.parametrize('threshold', [SEGMENT_THRESHOLD, 30], ids=['whole', 'segmented'])
def test_add_then_remove_restores_the_stored_bytes_and_equals_a_rebuild(db, ops, threshold):
    h = Harness(db, ops, threshold=threshold)
    for t in BASE:
        h.add(t)
    ents0, _, _, raw0 = dump(db, 'h')
    for order in (EXTRA, list(reversed(EXTRA)), random.Random(5).sample(EXTRA, len(EXTRA))):
        for t in EXTRA:
            h.add(t)
        assert dump(db, 'h')[3] != raw0                        # the adds did change the rows
        for t in order:
            h.remove(t)
        ents1, _, _, raw1 = dump(db, 'h')
        assert raw1 == raw0                                    # byte for byte, both tables
        assert live_entities(ents1) == live_entities(ents0)
        h.store.check_invariants()
        assert_blocks(db, 'h')
    # ... and a fresh rebuild reproduces it (ordinals compact in id order, as the build did).
    h.store.rebuild()
    ents2, _, _, raw2 = dump(db, 'h')
    assert raw2 == raw0 and ents2 == ents0
    h.store.check_invariants()


@OPS
def test_random_walk_matches_truth_and_a_rebuild_up_to_ordinals(db, ops):
    """Arbitrary add/remove sequences (with removals, so ordinals diverge from a rebuild's):
    the NAME-level view equals the truth after every step, an audit passes, a rebuild
    gives the same name-level view, and undoing everything leaves no L0 row at all."""
    rnd = random.Random(332)
    users = [f'u{i}' for i in range(9)] + ['*']
    objs = [('group', f'g{i}') for i in range(4)] + [('doc', f'd{i}') for i in range(4)]
    universe = []
    for u in users:
        for (ot, on) in objs:
            universe.append(T(u, 'member' if ot == 'group' else 'viewer', ot, on))
    for gname in ('g0', 'g1', 'g2'):
        universe.append(T(gname, 'viewer', 'doc', 'd0', s_type='group', s_pred='member'))
    h = Harness(db, ops, threshold=24)
    for step in range(260):
        t = rnd.choice(universe)
        (h.remove if t in h.truth() else h.add)(t)
        if step % 13 == 0:
            from_subj, from_obj, mentioned = names_view(db, 'h')
            assert from_subj == from_obj == h.truth()
            h.store.check_invariants()
            assert_blocks(db, 'h')
    before = names_view(db, 'h')
    h.store.rebuild()
    assert names_view(db, 'h') == before
    h.store.check_invariants()
    for t in sorted(h.truth()):
        h.remove(t)
    ents, subj, obj, raw = dump(db, 'h')
    assert subj == {} and obj == {} and raw == {}
    assert all(m == 0 for _o, m in ents.values())
    h.store.check_invariants()


@OPS
def test_a_store_written_under_one_setops_audits_clean_under_the_other(db, ops):
    h = Harness(db, ops, threshold=30)
    for t in BASE:
        h.add(t)
    for other in ALL_SETOPS:
        BitmapView(db, 'h', other, segment_threshold=30).check_invariants()


@OPS
def test_reopen_trusts_an_existing_view_and_rebuilds_a_missing_one(db, ops):
    eng = BitmapEngine(db, 'r', SCHEMA, set_ops=ops)
    for t in BASE[:6]:
        eng.add(*t)
    db.commit()
    view, header = names_view(db, 'r'), eng.store.header()
    again = BitmapEngine(db, 'r', SCHEMA, set_ops=ops)
    assert again.store.header() == header                      # trusted, not rebuilt
    db.execute(delete(BmStore.__table__).where(BmStore.__table__.c.store_id == 'r'))
    db.execute(delete(BmSubj.__table__))
    db.execute(delete(BmObj.__table__))
    db.execute(delete(BmEntity.__table__))
    rebuilt = BitmapEngine(db, 'r', SCHEMA, set_ops=ops)       # no store row: rebuild
    assert names_view(db, 'r') == view
    rebuilt.check_invariants()
    headers = [header, rebuilt.store.header()]
    rebuilt.rebuild()
    headers.append(rebuilt.store.header())
    # every build has its own stamp and generation; the tuples are the same
    assert [len({getattr(h, f) for h in headers})
            for f in ('stamp', 'generation', 'fingerprint')] == [3, 3, 1]
    rebuilt.check_invariants()


# ---------------------------------------------------------------------------------------
# 5. The internal read API
# ---------------------------------------------------------------------------------------

@OPS
def test_read_api_single_range_in_and_shapes(db, ops):
    eng = BitmapEngine(db, 'q', SCHEMA, set_ops=ops)
    for i in range(6):
        eng.add('...', 'user', f'u{i}', 'member', 'group', f'g{i % 2}')
    eng.add('member', 'group', 'g0', 'viewer', 'doc', 'd1')
    eng.add('member', 'group', 'g1', 'viewer', 'doc', 'd1')
    eng.add('...', 'user', 'u0', 'viewer', 'doc', 'd1')
    eng.add('member', 'group', 'g0', 'member', 'group', 'g1')
    st = eng.store
    g0, g1 = st.ordinal('group', 'g0'), st.ordinal('group', 'g1')
    u = {i: st.ordinal('user', f'u{i}') for i in range(6)}
    # single rows
    assert set(st.subj_row('group', 'member', 'user', '...', u[2]).bitmap) == {g0}
    assert set(st.obj_row('group', 'member', g1, 'user', '...').bitmap) == {u[1], u[3], u[5]}
    # a missing key reads empty, never raises
    missing = st.subj_row('group', 'member', 'user', '...', 9999)
    assert len(missing.bitmap) == 0 and missing.star is False
    # range scan: every subject of the shape under the relation key
    allrows = st.subj_rows('group', 'member', 'user', '...')
    assert sorted(allrows) == sorted(u.values())
    assert {k: set(v.bitmap) for k, v in allrows.items()}[u[4]] == {g0}
    # IN read: only stored keys come back
    some = st.subj_rows('group', 'member', 'user', '...', [u[0], u[5], 4242])
    assert sorted(some) == sorted([u[0], u[5]])
    # object-side range over a tupleset-like family, and the shapes granted on one object
    kids = st.obj_rows('group', 'member', 'user', '...')
    assert sorted(kids) == [g0, g1]
    shapes = st.obj_shapes('doc', 'viewer', st.ordinal('doc', 'd1'))
    assert sorted(shapes) == [('group', 'member'), ('user', '...')]
    assert set(shapes[('group', 'member')].bitmap) == {g0, g1}
    assert set(shapes[('user', '...')].bitmap) == {u[0]}
    # nested usersets are rows of the shape ('group', 'member'), keyed by the child group
    assert set(st.obj_row('group', 'member', g1, 'group', 'member').bitmap) == {g0}
    # entities
    assert st.ordinals('user', ['u1', 'u3', 'nope']) == {'u1': u[1], 'u3': u[3]}
    assert st.names('group', [g1, 77]) == {g1: 'g1'}
    assert set(st.population('group')) == {g0, g1}
    assert st.next_ordinal('group') == 2 and st.next_ordinal('nothing') == 0
    # the returned bitmaps are fresh copies: mutating one does not touch the store
    row = st.subj_row('group', 'member', 'user', '...', u[2])
    row.bitmap.add(31337)
    assert 31337 not in st.subj_row('group', 'member', 'user', '...', u[2]).bitmap


@OPS
def test_in_reads_are_chunked_past_the_parameter_limit(db, ops):
    bulk_members(db, 1300, store_id='in')
    st = BitmapView(db, 'in', ops)
    st.rebuild()
    got = st.subj_rows('group', 'member', 'user', '...', range(0, 1300))
    assert len(got) == 1300
    assert len(st.ordinals('user', [f'u{i}' for i in range(1300)])) == 1300
    assert len(st.names('user', range(1300))) == 1300


@OPS
def test_the_independent_dump_agrees_with_the_store_reads(db, ops):
    """Instrument control: ``dump`` (raw SQL + pyroaring) and ``BitmapView`` read the same
    healthy view to the same answers, at both layouts."""
    for threshold in (SEGMENT_THRESHOLD, 30):
        sid = f'c{threshold}'
        h = Harness(db, ops, threshold=threshold, store_id=sid)
        for t in BASE + EXTRA:
            h.add(t)
        from_subj, from_obj, mentioned = names_view(db, sid)
        assert from_subj == from_obj == h.truth()
        _, _, obj, _ = dump(db, sid)
        for (o_type, rel, o_ord, s_type, s_pred), segs in obj.items():
            via_store = h.store.obj_row(o_type, rel, o_ord, s_type, s_pred)
            assert set(via_store.bitmap) == {v for _s, vals in segs.values() for v in vals}
            assert via_store.star == any(s for s, _v in segs.values())
        h.store.check_invariants()


# ---------------------------------------------------------------------------------------
# 6. The stage-3 stubs and the namespace rule
# ---------------------------------------------------------------------------------------

def test_object_bound_reads_are_stubs_and_name_their_stage(db):
    """``check`` / ``lookup`` / ``lookup_ordinals`` were stubs too until design stage 2; their
    gates are ``test_bitmap_engine_parity.py`` and ``test_bitmap_evaluator.py``."""
    eng = BitmapEngine(db, 'z', SCHEMA)
    eng.add('...', 'user', 'a', 'member', 'group', 'g')
    assert eng.check('...', 'user', 'a', 'member', 'group', 'g') is True
    for call in (lambda: eng.expand('member', 'group', 'g'),
                 lambda: eng.lookup_reverse('member', 'group', 'g')):
        with pytest.raises(NotImplementedError, match='stage 3'):
            call()


def test_the_tables_follow_the_namespace_rule():
    """The same rule as ``tests/test_tk122_table_namespace.py`` applies to the new models:
    prefixed tables, named unique constraints and indexes, no ``extend_existing``."""
    from sqlmodel import UniqueConstraint
    for model in (BmStore, BmEntity, BmSubj, BmObj):
        t = model.__table__
        assert t.name.startswith('zanzibar_bm_'), t.name
        assert not t.kwargs.get('extend_existing')
        for c in t.constraints:
            if isinstance(c, UniqueConstraint):
                assert str(c.name).startswith('zanzibar_bm_'), (t.name, c.name)
        for ix in t.indexes:
            assert ix.name.startswith('ix_zanzibar_bm_'), (t.name, ix.name)


# ---------------------------------------------------------------------------------------
# 7. BI1 and BI4 seen red: planted corruption
# ---------------------------------------------------------------------------------------

def healthy(db, ops, *, threshold=SEGMENT_THRESHOLD, store_id='h'):
    h = Harness(db, ops, threshold=threshold, store_id=store_id)
    for t in (T('a', 'member', 'group', 'g'), T('a', 'member', 'group', 'h'),
              T('b', 'member', 'group', 'g'), T('a', 'viewer', 'doc', 'd'),
              T('*', 'viewer', 'doc', 'd'), T('g', 'viewer', 'doc', 'd',
                                              s_type='group', s_pred='member')):
        h.add(t)
    h.store.check_invariants()                                 # control: the instrument is green
    return h


@OPS
def test_bi1_red_when_the_transposed_row_is_missing(db, ops):
    h = healthy(db, ops)
    t = BmObj.__table__
    db.execute(delete(t).where(t.c.obj_type == 'group', t.c.relation == 'member',
                               t.c.obj_ord == h.store.ordinal('group', 'g'),
                               t.c.subj_type == 'user', t.c.subj_pred == '...'))
    with pytest.raises(AssertionError, match=r"BI1: obj table is missing 2 tuple\(s\) of "
                                              r"RelationTuple, first \('\.\.\.', 'user', 'a', "
                                              r"'member', 'group', 'g'\)"):
        h.store.check_invariants()


@OPS
def test_bi1_red_on_a_stray_bit(db, ops):
    h = healthy(db, ops)
    st = h.store
    a, g_h = st.ordinal('user', 'a'), st.ordinal('group', 'h')
    b = st.ordinal('user', 'b')
    t = BmSubj.__table__
    blob = ops.serialize(ops.new([st.ordinal('group', 'g'), g_h]))
    db.execute(update(t).where(t.c.subj_ord == b, t.c.obj_type == 'group').values(blob=blob))
    with pytest.raises(AssertionError, match=r"BI1: subj table holds 1 tuple\(s\) not in "
                                              r"RelationTuple, first \('\.\.\.', 'user', 'b', "
                                              r"'member', 'group', 'h'\)"):
        h.store.check_invariants()
    assert a == 0


@OPS
def test_bi4_red_on_a_wrong_mention_count(db, ops):
    h = healthy(db, ops)
    t = BmEntity.__table__
    db.execute(update(t).where(t.c.type == 'user', t.c.name == 'b').values(mentions=5))
    with pytest.raises(AssertionError, match=r"BI4: mentions of user:b is 5, recount is 1"):
        h.store.check_invariants()


@OPS
def test_bi4_red_on_a_dangling_ordinal(db, ops):
    h = healthy(db, ops)
    t = BmEntity.__table__
    db.execute(delete(t).where(t.c.type == 'group', t.c.name == 'g'))
    with pytest.raises(AssertionError) as caught:
        h.store.check_invariants()
    text_ = str(caught.value)
    assert 'BI4: group:g is mentioned 3x but has no entity row' in text_
    assert 'with no entity row' in text_ and 'holds ordinal' in text_


@OPS
def test_bi1_red_on_a_misplaced_segment(db, ops):
    h2 = Harness(db, ops, threshold=40, store_id='seg')
    bulk_members(db, 65537, store_id='seg')
    h2.store.rebuild()                                          # ordinal 65536 lands in block 1
    t = BmObj.__table__
    key = ('group', 'member', 0, 'user', '...')
    assert sorted(dump(db, 'seg')[2][key]) == [0, 1]
    db.execute(update(t).where(t.c.store_id == 'seg', t.c.seg == 1).values(seg=2))
    with pytest.raises(AssertionError, match=r"BI1: obj \('group', 'member', 0, 'user', '\.\.\.'\) "
                                              r"seg 2 holds ordinal 65536 of block 1"):
        h2.store.check_invariants()


@OPS
def test_bi1_red_when_a_star_flag_is_cleared(db, ops):
    h = healthy(db, ops)
    t = BmObj.__table__                       # doc:d names the subject user:* (flag on the object row)
    db.execute(update(t).where(t.c.obj_type == 'doc', t.c.subj_type == 'user').values(star=False))
    with pytest.raises(AssertionError, match=r"BI1: obj table is missing 1 tuple\(s\) of "
                                              r"RelationTuple, first \('\.\.\.', 'user', '\*', "
                                              r"'viewer', 'doc', 'd'\)"):
        h.store.check_invariants()


@OPS
def test_bi1_red_on_a_leftover_empty_row(db, ops):
    h = healthy(db, ops)
    t = BmSubj.__table__
    db.execute(insert(t).values(store_id='h', obj_type='doc', relation='viewer',
                                subj_type='user', subj_pred='...', subj_ord=77, seg=WHOLE,
                                star=False, blob=ops.serialize(ops.new())))
    with pytest.raises(AssertionError) as caught:
        h.store.check_invariants()
    assert ("BI1: subj ('doc', 'viewer', 'user', '...', 77) is not in canonical layout: "
            "stored segs [-1], canonical segs []") in str(caught.value)
    assert 'with no entity row' in str(caught.value)            # ordinal 77 is dangling too


# ---------------------------------------------------------------------------------------
# 8. Planted code sabotage (the writer itself broken)
# ---------------------------------------------------------------------------------------

@OPS
def test_sabotage_remove_skips_the_object_half(db, ops, monkeypatch):
    """Design sabotage 4: a remove that clears only the subject-side row leaves the two
    tables out of step, and BI1 must say so."""
    h = healthy(db, ops)
    real = BitmapView._flip

    def broken(self, fam, key, member, *, add):
        if fam is storage_mod.OBJ and not add:
            return
        return real(self, fam, key, member, add=add)

    monkeypatch.setattr(BitmapView, '_flip', broken)
    h.remove(T('b', 'member', 'group', 'g'))
    monkeypatch.undo()
    with pytest.raises(AssertionError, match=r"BI1: obj table holds 1 tuple\(s\) not in "
                                              r"RelationTuple, first \('\.\.\.', 'user', 'b', "
                                              r"'member', 'group', 'g'\)"):
        h.store.check_invariants()


@OPS
def test_sabotage_remove_skips_the_mention_release(db, ops, monkeypatch):
    h = healthy(db, ops)
    monkeypatch.setattr(BitmapView, '_release', lambda self, entity_type, name: None)
    h.remove(T('b', 'member', 'group', 'g'))
    monkeypatch.undo()
    with pytest.raises(AssertionError, match=r"BI4: mentions of user:b is 1, recount is 0"):
        h.store.check_invariants()


@OPS
def test_sabotage_segment_split_off_by_one(db, ops, monkeypatch):
    """Design sabotage 7: split at ``(v + 1) >> 16``. The audit must catch it WITHOUT going
    through ``_plan`` (the broken function would agree with itself); the block check in
    ``check_invariants`` and this file's independent ``assert_blocks`` do not use it."""
    real_plan = storage_mod._plan

    def off_by_one(values, star, threshold):
        plan = real_plan(values, star, threshold)
        if WHOLE in plan or not plan:
            return plan
        blocks = {}
        for v in values:
            blocks.setdefault((v + 1) >> 16, []).append(v)
        return {seg: (star and i == 0, blocks[seg]) for i, seg in enumerate(sorted(blocks))}

    monkeypatch.setattr(storage_mod, '_plan', off_by_one)
    h = Harness(db, ops, threshold=40, store_id='off')
    bulk_members(db, 65537, store_id='off')
    h.store.rebuild()
    with pytest.raises(AssertionError, match=r"BI1: obj \('group', 'member', 0, 'user', '\.\.\.'\) "
                                              r"seg 1 holds ordinal 65535 of block 0"):
        h.store.check_invariants()
    with pytest.raises(AssertionError):
        assert_blocks(db, 'off')                               # the independent instrument agrees


# ---------------------------------------------------------------------------------------
# 9. Rollbacks, foreign writers, several stores (the 2026-12-23 attack round)
# ---------------------------------------------------------------------------------------
#
# Each test was seen RED: "REDS (before)" is the engine as the attack found it, "REDS
# (mutant)" the shipped engine with the one named guard taken out, on a private copy.

BUT_NOT = """
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
    define blocked: [user]
    define ok: viewer but not blocked
"""
VIEW = T('a', 'viewer', 'doc', 'd')
BLOCK = T('a', 'blocked', 'doc', 'd')
OK = T('a', 'ok', 'doc', 'd')


def stored(session):
    return session.execute(text('select count(*) from zanzibar_relation_tuple')).scalar()


@OPS
def test_a_write_retried_after_a_rollback_is_applied(db, ops):
    """The admission engine is in memory and does not roll back; the next write must notice.
    REDS (before): ``assert False is True`` (the retried add called itself a duplicate).
    REDS (mutant): no fingerprint comparison before a write: the same line; a replay on
    every write: ``assert [1, 1] == []``."""
    eng = BitmapEngine(db, 'rb', BUT_NOT, set_ops=ops)
    db.commit()
    eng.add(*VIEW)
    db.rollback()
    assert eng.check(*VIEW) is False and stored(db) == 0
    assert eng.add(*VIEW) is True
    db.commit()
    assert eng.check(*VIEW) is True and stored(db) == 1
    # the block of ``but not``: losing it leaves access granted
    eng.add(*BLOCK)
    db.rollback()
    assert eng.check(*OK) is True
    assert eng.add(*BLOCK) is True
    db.commit()
    assert eng.check(*OK) is False
    # the mirror: a rolled-back remove can be retried
    eng.remove(*BLOCK)
    db.rollback()
    assert eng.check(*OK) is False
    eng.remove(*BLOCK)
    assert eng.check(*OK) is True
    # control: with no rollback a duplicate is still a duplicate, and nothing replays
    replays = []
    real = eng.set_engine.rebuild
    eng.set_engine.rebuild = lambda: (replays.append(1), real())
    assert eng.add(*VIEW) is False and eng.add(*T('b', 'viewer', 'doc', 'd')) is True
    assert replays == []
    eng.check_invariants()


@OPS
def test_a_savepoint_rollback_is_noticed_too(db, ops):
    """REDS (before): ``assert False is True``."""
    eng = BitmapEngine(db, 'sp', BUT_NOT, set_ops=ops)
    eng.add(*VIEW)
    db.flush()
    point = db.begin_nested()
    eng.add(*BLOCK)
    point.rollback()
    assert eng.check(*OK) is True
    assert eng.add(*BLOCK) is True
    db.commit()
    assert eng.check(*OK) is False
    eng.check_invariants()


@OPS
def test_a_rolled_back_view_is_refused_by_reads_and_restored_by_a_write(db, ops):
    """The view's own creation can be rolled back while the tuples were committed earlier;
    empty tables would answer False to everything.
    REDS (before, and the mutant without the refusal): ``Failed: DID NOT RAISE
    RuntimeError``. REDS (mutant): the write does not reopen the view: ``RuntimeError: store
    'cr' has no bitmap view: open() it first``."""
    SetEngine(db, 'cr', BUT_NOT).add_tuple(*VIEW)
    db.commit()
    eng = BitmapEngine(db, 'cr', BUT_NOT, set_ops=ops)
    assert eng.check(*VIEW) is True
    db.rollback()
    for read in (lambda: eng.check(*VIEW), lambda: eng.lookup('...', 'user', 'a'),
                 lambda: eng.lookup_ordinals('...', 'user', 'a', 'doc', 'viewer')):
        with pytest.raises(RuntimeError, match='no bitmap view any more'):
            read()
    assert eng.add(*BLOCK) is True
    assert eng.check(*VIEW) is True and eng.check(*OK) is False
    eng.check_invariants()


@OPS
def test_two_live_instances_see_each_others_writes_at_admission(db, ops):
    """REDS (before): ``AdmissionRejected: non-existent tuple cannot be removed: user:a
    viewer doc:d is not stored`` (B removing what A added)."""
    a = BitmapEngine(db, 'two', BUT_NOT, set_ops=ops)
    b = BitmapEngine(db, 'two', BUT_NOT, set_ops=ops)
    a.add(*VIEW)
    b.remove(*VIEW)
    assert a.check(*VIEW) is False
    assert a.add(*VIEW) is True
    assert b.add(*VIEW) is False
    assert b.check(*VIEW) is True
    b.check_invariants()


@OPS
def test_reopening_rebuilds_a_view_the_tuples_moved_past(db, ops):
    """A revocation by a plain ``SetEngine`` must not survive as an ALLOW in a view opened
    after it, not even when the tuple COUNT and the highest row id are back where they were.
    REDS (before, and the mutant whose ``open()`` compares no fingerprint): ``assert True is
    False`` (the reopened engine still allowed)."""
    eng = BitmapEngine(db, 'mv', BUT_NOT, set_ops=ops)
    eng.add(*T('z', 'viewer', 'doc', 'd'))
    eng.add(*VIEW)
    db.commit()
    shape = 'select count(*), max(id) from zanzibar_relation_tuple'
    before = db.execute(text(shape)).one()
    other = SetEngine(db, 'mv', BUT_NOT)
    other.remove_tuple(*VIEW)
    other.add_tuple(*T('b', 'viewer', 'doc', 'd'))
    db.commit()
    assert db.execute(text(shape)).one() == before              # the case is the hard one
    again = BitmapEngine(db, 'mv', BUT_NOT, set_ops=ops)
    assert again.check(*VIEW) is False
    assert again.check(*T('b', 'viewer', 'doc', 'd')) is True
    again.check_invariants()


def test_a_store_owned_by_a_store_is_refused(db):
    """``Store`` / ``TupleSource`` writes do not maintain this view.
    REDS (before): ``DID NOT RAISE NotImplementedError``."""
    from zanzibar.store import Store
    SQLModel.metadata.create_all(db.get_bind())                 # the log's tables too
    owner = Store(db, 'own', schema=BUT_NOT)
    owner.source.add(*VIEW)
    db.commit()
    with pytest.raises(NotImplementedError, match='design stage 4'):
        BitmapEngine(db, 'own', BUT_NOT)
    assert db.execute(text('select count(*) from zanzibar_bm_store')).scalar() == 0


def _public_calls(eng, held):
    """Every public read, write and rebuild of the engine; ``held`` is an earlier lookup."""
    return {'check': lambda: eng.check(*VIEW),
            'lookup': lambda: eng.lookup('...', 'user', 'a'),
            'lookup_ordinals': lambda: eng.lookup_ordinals('...', 'user', 'a', 'doc', 'viewer'),
            'result_keys': lambda: eng.result_keys(held),
            'excluded_keys': lambda: eng.excluded_keys(held),
            'add': lambda: eng.add(*VIEW),
            'remove': lambda: eng.remove(*VIEW),
            'check_invariants': eng.check_invariants,
            'rebuild': eng.rebuild}


@OPS
def test_a_store_that_takes_the_id_later_is_refused_everywhere(db, ops):
    """The constructor sees an empty, unowned id; a ``Store`` takes it afterwards. Before the
    guard, a ``rebuild()`` and then a revocation through the ``Store`` left ``check`` True
    (``docs/evidence/tk332-check-2026-12-23/store_takeover.py``).
    REDS (mutant), the ownership question taken out of one place at a time:
    the subject reads:   ``AssertionError: assert [('check', 'n...'no refusal')] == []``
    id translation:      ``AssertionError: assert [('result_key...'no refusal')] == []``
    ``rebuild()``:       ``AssertionError: assert [('rebuild', 'no refusal')] == []``
    the audit:           ``AssertionError: assert [('check_inva...ertionError')] == []``
    the writes:          ``AssertionError: assert [('add', 'Unl...riteRefused')] == []`` (the
                         admission engine still refuses, with ``SetEngine``'s own error)
    asked once for ever: ``AssertionError: assert [('check', 'n...efused'), ...] == []``"""
    from zanzibar.store import Store
    SQLModel.metadata.create_all(db.get_bind())
    eng = BitmapEngine(db, 'late', BUT_NOT, set_ops=ops)
    held = eng.lookup('...', 'user', 'a')
    db.commit()
    owner = Store(db, 'late', schema=BUT_NOT)
    assert owner.source.add(*VIEW)
    db.commit()
    before = dump(db, 'late')
    for revoked in (False, True):
        if revoked:
            owner.source.remove(*VIEW)
            db.commit()
        let_through = []
        for name, call in _public_calls(eng, held).items():
            db.commit()                                         # each call asks for itself
            try:
                call()
            except NotImplementedError as e:
                assert 'design stage 4' in str(e)
            except Exception as e:                              # refused, but for another reason
                let_through.append((name, type(e).__name__))
            else:
                let_through.append((name, 'no refusal'))
        assert let_through == []
    assert dump(db, 'late') == before                           # and nothing was written


@OPS
def test_ownership_is_asked_once_per_transaction(db, ops):
    """And what that leaves, pinned so that the docstring's residual stays true: a claim made
    later in the SAME transaction is refused only from the next one on.
    REDS (mutant): no memo: ``assert [7, 7] == [1, 1]``; a memo that outlives its transaction:
    ``assert [0, 0] == [1, 1]``."""
    from zanzibar.store import TupleSource, save_schema
    SQLModel.metadata.create_all(db.get_bind())
    eng = BitmapEngine(db, 'once', BUT_NOT, set_ops=ops)
    db.commit()
    asked = []

    def on(_conn, _cursor, statement, *_rest):
        if 'from zanzibar_schema_record' in ' '.join(statement.lower().split()):
            asked.append(statement)

    event.listen(db.get_bind(), 'before_cursor_execute', on)
    counts = []
    for _ in range(2):
        asked.clear()
        held = eng.lookup('...', 'user', 'a')
        for _again in range(3):
            eng.check(*VIEW)
            eng.result_keys(held)
        counts.append(len(asked))
        db.commit()
    event.remove(db.get_bind(), 'before_cursor_execute', on)
    assert counts == [1, 1]
    # a claim that is rolled back stops refusing
    save_schema(db, 'once', BUT_NOT)
    with pytest.raises(NotImplementedError, match='design stage 4'):
        eng.check(*VIEW)
    db.rollback()
    assert eng.add(*VIEW) is True
    eng.remove(*VIEW)
    db.commit()
    # the residual: asked, then claimed and granted, all in one transaction
    assert eng.check(*VIEW) is False
    save_schema(db, 'once', BUT_NOT)
    owner = TupleSource(db, 'once')
    owner.add(*VIEW)
    assert owner.engine.check(*VIEW) is True and eng.check(*VIEW) is False
    db.commit()
    with pytest.raises(NotImplementedError, match='design stage 4'):
        eng.check(*VIEW)


@OPS
def test_a_plain_set_engine_writing_behind_a_live_engine_is_a_known_limit(db, ops):
    """KNOWN LIMIT, pinned as it is and not as it should be: the ``BitmapEngine`` docstring
    forbids a plain ``SetEngine`` from writing the store meanwhile, and no read can see it
    cheaply. If the first group of asserts goes red because the stale ALLOW is gone, the
    limit was lifted: change the docstring with it.
    What IS loud is the re-add, which used to answer False and store nothing.
    REDS (mutant), the re-add's row not looked up: ``Failed: DID NOT RAISE RuntimeError``."""
    eng = BitmapEngine(db, 'bh', BUT_NOT, set_ops=ops)
    eng.add(*VIEW)
    db.commit()
    SetEngine(db, 'bh', BUT_NOT).remove_tuple(*VIEW)
    db.commit()
    # the limit: a stale ALLOW, on every read, for as long as the engine stays open
    assert stored(db) == 0
    assert eng.check(*VIEW) is True
    assert eng.result_keys(eng.lookup('...', 'user', 'a')) == {('doc', 'd', 'viewer'),
                                                               ('doc', 'd', 'ok')}
    # the audit sees it (it reads the whole store)
    with pytest.raises(AssertionError, match='BI1: the fingerprint of the view'):
        eng.check_invariants()
    # the re-add is refused, not lost
    for _ in range(2):
        with pytest.raises(RuntimeError, match='no longer stored, so answers may be stale'):
            eng.add(*VIEW)
    # both ways out: a reopen, and rebuild()
    assert BitmapEngine(db, 'bh', BUT_NOT, set_ops=ops).check(*VIEW) is False
    eng.rebuild()
    assert eng.check(*VIEW) is False
    assert eng.add(*VIEW) is True and eng.check(*VIEW) is True and stored(db) == 1
    eng.check_invariants()


@OPS
def test_a_write_that_fails_half_way_is_not_remembered(db, ops, monkeypatch):
    """The admission engine has taken the write, the bitmap view fails on it, the caller rolls
    back and retries. The view is back where it was, so only ``_admitted = None`` says that
    the admission engine is not.
    REDS (mutant), the line taken out of ``add_tuple``: ``RuntimeError: store 'half' was written
    by something that does not maintain the bitmap view (a plain SetEngine?): a tuple the view
    holds is no longer stored, so answers may be stale; rebuild() it``; out of ``remove_tuple``
    (a lost revocation): ``AdmissionRejected: non-existent tuple cannot be removed: user:a
    blocked doc:d is not stored``."""
    eng = BitmapEngine(db, 'half', BUT_NOT, set_ops=ops)
    eng.add(*VIEW)
    db.commit()

    def fail(*_a, **_k):
        raise ConnectionError('planted')

    for name, write in (('apply_add', eng.add), ('apply_remove', eng.remove)):
        with monkeypatch.context() as m:
            m.setattr(eng.store, name, fail)
            with pytest.raises(ConnectionError, match='planted'):
                write(*BLOCK)
        db.rollback()
        assert eng.check(*OK) is (name == 'apply_add')
        write(*BLOCK)                                           # the retry is applied
        db.commit()
        assert eng.check(*OK) is (name == 'apply_remove')
        assert stored(db) == (2 if name == 'apply_add' else 1)
        eng.check_invariants()


@OPS
def test_add_then_remove_without_autoflush(ops):
    """``remove`` deletes the ORM row it finds, so ``add`` must have flushed it.
    REDS (mutant), no flush in ``add_tuple``: ``sqlalchemy.orm.exc.UnmappedInstanceError: Class
    'builtins.NoneType' is not mapped``."""
    engine = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine, autoflush=False) as s:
        eng = BitmapEngine(s, 'ar', BUT_NOT, set_ops=ops)
        assert eng.add(*VIEW) is True
        eng.remove(*VIEW)
        assert eng.check(*VIEW) is False and stored(s) == 0
        assert eng.add(*VIEW) is True
        s.commit()
        assert eng.check(*VIEW) is True and stored(s) == 1
        eng.check_invariants()
    engine.dispose()


@OPS
def test_opening_a_view_sees_pending_tuples(ops):
    """``BitmapView.open`` on its own (``BitmapEngine`` has flushed by then): it is the check
    for a view the tuples moved past, and a pending ``but not`` tuple is such a move.
    REDS (mutant), no flush in ``open()``: ``assert False is True`` (it trusted the view)."""
    engine = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine, autoflush=False) as s:
        store = BitmapView(s, 'op', ops)
        assert store.open() is True
        SetEngine(s, 'op', BUT_NOT).add_tuple(*BLOCK)           # pending, not flushed
        assert store.open() is True
        assert store.has(*BLOCK) is True
        assert store.open() is False                            # control: nothing pending
        store.check_invariants()
    engine.dispose()


@OPS
def test_a_session_without_autoflush(ops):
    """A pending tuple must be in the view that ``rebuild()`` or the constructor builds.
    REDS (before): ``assert (False is True)``. REDS (mutant): ``rebuild()`` does not flush:
    ``assert (True is True and True is False)``; the constructor does not: ``UNIQUE constraint
    failed: zanzibar_relation_tuple...``."""
    engine = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine, autoflush=False) as s:
        SetEngine(s, 'af', BUT_NOT).add_tuple(*VIEW)            # pending, not flushed
        eng = BitmapEngine(s, 'af', BUT_NOT, set_ops=ops)
        assert eng.check(*VIEW) is True and eng.add(*VIEW) is False
        SetEngine(s, 'af', BUT_NOT).add_tuple(*BLOCK)           # pending again
        eng.rebuild()
        assert eng.check(*VIEW) is True and eng.check(*OK) is False
        s.commit()
        assert eng.check(*OK) is False
        assert BitmapEngine(s, 'af', BUT_NOT, set_ops=ops).check(*OK) is False
        eng.check_invariants()
    engine.dispose()


@OPS
def test_a_lookup_result_does_not_survive_the_rollback_of_what_it_names(db, ops):
    """REDS (before): ``DID NOT RAISE StaleLookupIds``, both times: the old result translated
    to ``doc:other``, and after the rolled-back ``rebuild()`` (whose generation number was
    then a counter, and came back) to ``doc:d2``."""
    eng = BitmapEngine(db, 'lk', BUT_NOT, set_ops=ops)
    eng.add(*T('a', 'viewer', 'doc', 'gone'))
    eng.add(*T('a', 'viewer', 'doc', 'd1'))
    db.commit()
    kept = eng.lookup('...', 'user', 'a')
    kept_keys = eng.result_keys(kept)
    eng.add(*T('a', 'viewer', 'doc', 'secret'))
    lost = eng.lookup('...', 'user', 'a')
    assert ('doc', 'secret', 'viewer') in eng.result_keys(lost)
    db.rollback()
    eng.add(*T('a', 'viewer', 'doc', 'other'))
    db.commit()
    for translate in (eng.result_keys, eng.excluded_keys):
        with pytest.raises(StaleLookupIds, match='rolled back'):
            translate(lost)
    assert eng.result_keys(kept) == kept_keys                   # it names nothing rolled back
    eng.remove(*T('a', 'viewer', 'doc', 'other'))
    db.commit()
    # nor does one read under a rebuild() that was rolled back, whose ordinals a second one
    # gives to other names: the two have different generations
    eng.rebuild()
    generation = eng.store.generation()
    lost = eng.lookup('...', 'user', 'a')
    db.rollback()
    eng.remove(*T('a', 'viewer', 'doc', 'gone'))
    eng.add(*T('a', 'viewer', 'doc', 'd2'))
    eng.rebuild()
    assert eng.store.generation() != generation
    with pytest.raises(StaleLookupIds, match='the view was rebuilt'):
        eng.result_keys(lost)


@OPS
def test_the_top_of_the_ordinal_range(db, ops):
    """The highest ordinal is allocated, the next name is refused with nothing staged, and a
    never-mentioned userset subject can still be read.
    REDS (mutant): the top uint32 is allocated, as it was before: ``OverflowError: Python int
    too large to convert to C unsigned long`` (roaring only); the refused tuple stays staged:
    ``assert (2 == 1)``; room checked one name at a time: ``DID NOT RAISE OverflowError``."""
    eng = BitmapEngine(db, 'top', BUT_NOT, set_ops=ops)
    db.execute(insert(BmEntity.__table__).values(
        store_id='top', type='group', name='pad', ordinal=storage_mod.MAX_ORDINAL - 1,
        mentions=0, nonce=0))
    last, over = T('a', 'member', 'group', 'last'), T('a', 'member', 'group', 'over')
    assert eng.add(*last) is True
    assert eng.store.ordinal('group', 'last') == storage_mod.MAX_ORDINAL
    assert eng.check(*last) is True
    assert eng.check('member', 'group', 'zz', 'member', 'group', 'last') is False
    assert eng.check('member', 'group', 'zz', 'member', 'group', 'zz') is True
    assert eng.result_keys(eng.lookup('member', 'group', 'zz')) == {('group', 'zz', 'member')}
    for _ in range(2):                                          # and the retry says the same
        with pytest.raises(OverflowError, match='has used all its ordinals'):
            eng.add(*over)
        db.commit()
        assert stored(db) == 1 and eng.check(*over) is False
        eng.check_invariants()
    # two new names of one type, room for one
    db.execute(update(BmEntity.__table__).where(BmEntity.__table__.c.name == 'last')
               .values(ordinal=5))
    with pytest.raises(OverflowError, match='has used all its ordinals'):
        eng.store.apply_add('member', 'group', 'n1', 'member', 'group', 'n2')
    assert eng.store.ordinal('group', 'n1') is None


@OPS
def test_two_stores_in_one_database_do_not_touch_each_other(db, ops):
    """The same ordinals and some of the same names in two stores.
    REDS (mutant), each a dropped ``store_id`` filter, all of which every bitmap test
    survived before: ``rebuild()`` deletes every store's rows: ``assert ({}, {}, {}, {}) ==
    ({('doc', 'b0...``; ``names()``, ``population()`` and ``_acquire()``: a ``view`` tuple
    differs, e.g. the population ``{0, 1, 2}`` where ``{0, 1}`` is stored."""
    owc = frozenset({('doc', 'viewer')})
    one, two = [], []
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                         # UnprovenExtensionWarning
        a = BitmapEngine(db, 'A', SCHEMA, set_ops=ops, object_wildcard_shapes=owc)
        b = BitmapEngine(db, 'B', SCHEMA, set_ops=ops, object_wildcard_shapes=owc)
    for eng, out, docs in ((a, one, ('x', 'a1', 'a2')), (b, two, ('b0', 'x'))):
        out += [T('u', 'viewer', 'doc', d) for d in docs] + [T('all', 'viewer', 'doc', '*')]
        for t in out:
            assert eng.add(*t) is True
    db.commit()

    def view(eng):
        return (eng.result_keys(eng.lookup('...', 'user', 'u')),
                set(eng.store.names('doc', eng.lookup_ordinals('...', 'user', 'all', 'doc',
                                                               'viewer')).values()),
                {n: eng.store.mentions('doc', n) for n in ('x', 'a1', 'b0')},
                set(eng.store.population('doc')),
                eng.store.fingerprint())

    want_a, want_b = view(a), view(b)
    assert want_a[:4] == ({('doc', d, 'viewer') for d in ('x', 'a1', 'a2')}, {'x', 'a1', 'a2'},
                          {'x': 1, 'a1': 1, 'b0': 0}, {0, 1, 2})
    assert want_b[:4] == ({('doc', d, 'viewer') for d in ('b0', 'x')}, {'b0', 'x'},
                          {'x': 1, 'a1': 0, 'b0': 1}, {0, 1})
    raw_b = dump(db, 'B')
    a.rebuild()
    a.add(*T('u2', 'viewer', 'doc', 'x'))
    a.remove(*T('u2', 'viewer', 'doc', 'x'))
    db.commit()
    assert dump(db, 'B') == raw_b
    assert view(a) == want_a and view(b) == want_b
    a.check_invariants()
    b.check_invariants()


@OPS
def test_a_view_is_opened_and_its_nonces_read_within_its_own_store(db, ops):
    """Two stores, the same ordinals. Reading another store's tuples would make every open a
    rebuild (new ids, every held result stale); reading its nonces would compare an ordinal
    with another store's allocation, the one thing that tells a reused ordinal apart.
    REDS (mutant), the ``store_id`` filter taken out of ``nonces()``: ``AssertionError: assert
    {'A': {0: 639...720537259391}} == {'A': {0: 680...720537259391}}``; out of
    ``_truth_fingerprint()``: ``assert [True, True] == [False, False]``."""
    a = BitmapEngine(db, 'A', BUT_NOT, set_ops=ops)
    b = BitmapEngine(db, 'B', BUT_NOT, set_ops=ops)
    for eng in (a, b):
        eng.add(*VIEW)
    db.commit()
    want = {r.store_id: r.nonce for r in db.execute(text(
        "select store_id, nonce from zanzibar_bm_entity where type = 'doc' and ordinal = 0"))}
    assert len(want) == 2 and want['A'] != want['B']
    assert {e.store_id: e.store.nonces('doc', [0]) for e in (a, b)} == {
        'A': {0: want['A']}, 'B': {0: want['B']}}
    generation = a.store.generation()
    assert [e.store.open() for e in (a, b)] == [False, False]
    b.add(*BLOCK)                                               # and past a write next door
    db.commit()
    assert a.store.open() is False and a.store.generation() == generation


@OPS
def test_restoration_across_the_container_boundary(db, ops):
    """Design sabotage 7, corrected. An off-by-one container split is self-consistent, so
    add-then-remove restores the same (wrong) bytes: byte equality alone cannot see it. What
    does is the block check, and only when ordinals straddle 65,536, which the restoration
    tests above never do. ``test_the_boundary_restoration_sees_an_off_by_one_split`` plants
    it."""
    _restore_across_the_boundary(db, ops)


def _restore_across_the_boundary(db, ops):
    h = Harness(db, ops, threshold=24, store_id='edge')
    for t in ('user', 'group', 'doc'):                          # a ghost just below the edge
        db.execute(insert(BmEntity.__table__).values(
            store_id='edge', type=t, name='pad', ordinal=65532, mentions=0, nonce=0))
    for t in BASE:
        h.add(t)
    raw0 = dump(db, 'edge')[3]
    segs = {k[2] for k in raw0}
    assert {0, 1} <= segs, segs                                 # both containers are in use
    assert_blocks(db, 'edge')
    for t in EXTRA:
        h.add(t)
    assert_blocks(db, 'edge')
    for t in reversed(EXTRA):
        h.remove(t)
    assert dump(db, 'edge')[3] == raw0
    h.store.check_invariants()


@OPS
def test_the_boundary_restoration_sees_an_off_by_one_split(db, ops, monkeypatch):
    real_plan = storage_mod._plan

    def off_by_one(values, star, threshold):
        plan = real_plan(values, star, threshold)
        if WHOLE in plan or not plan:
            return plan
        blocks = {}
        for v in values:
            blocks.setdefault((v + 1) >> 16, []).append(v)
        return {seg: (star and i == 0, blocks[seg]) for i, seg in enumerate(sorted(blocks))}

    monkeypatch.setattr(storage_mod, '_plan', off_by_one)
    with pytest.raises(AssertionError, match=r'\(\(.*\), 1\)'):  # ``assert_blocks``: (key, seg 1)
        _restore_across_the_boundary(db, ops)


@OPS
def test_bi1_red_on_a_wrong_fingerprint(db, ops):
    h = healthy(db, ops)
    db.execute(update(BmStore.__table__).values(fingerprint='0' * 64))
    with pytest.raises(AssertionError, match='BI1: the fingerprint of the view is 0000'):
        h.store.check_invariants()


@OPS
def test_the_fingerprint_is_a_function_of_the_tuple_set(db, ops):
    """Any order and history gives the same value; any one differing tuple gives another."""
    h = Harness(db, ops)
    empty = h.store.fingerprint()
    assert empty == '0' * 64
    for t in BASE + EXTRA:
        h.add(t)
    for t in EXTRA:
        h.remove(t)
    other = Harness(db, ops, store_id='h2')
    seen = {empty}
    for t in reversed(BASE):
        other.add(t)
        assert other.store.fingerprint() not in seen
        seen.add(other.store.fingerprint())
    assert other.store.fingerprint() == h.store.fingerprint()
    h.store.rebuild()
    assert other.store.fingerprint() == h.store.fingerprint()
