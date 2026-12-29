"""The TK-345 counting script (benchmarks/tk345_closure_blobs.py) counts what it says.

Its result decides whether the graph index closure is rebuilt as counting bitmaps, so each control of
docs/tk335-roaring-index-plan-2026-12-23.md section 4.2 is here. The ``test_sabotage_*`` tests are permanent:
they break the blobs or the counts and require the control to refuse.

SABOTAGE (RUN 2026-12-23, session). Each edit was made in the script alone, this module run, the file restored.

- M1 ``Meter`` never notes that it is inside the closure update: 2 failed, ``assert (12 > 0 and 12 == 0)``,
  ``assert (22 < 60 and 3 == 0)`` (a closure write was seen "outside").
- M2 no trigger on DELETE: 1 failed, ``AssertionError: the row tally {'insert': 3, 'update': 0, 'delete': 0} does not
  explain 2 -> 2 rows, 0 changed``.
- M3 the block number dropped (always 0): 3 failed, ``assert {0} == {0, 5}`` and ``scattered ids must give about 1 row per
  blob, got {'s2o': 3.0, 'o2s': 1.0}``.
- M4 a kind judged by the mean of its targets: 5 failed, ``assert ('GO' == 'STORAGE ONLY'``.
- M5 stopped worlds judged too: 1 failed, ``assert (['b', 'huge'] == ['a', 'b']``.
- M6 only one direction decoded: 1 failed, ``Failed: DID NOT RAISE BlobMismatch``.
- M7 scattering replaced by the ids as they are: 2 failed, ``scattered ids must give about 1 row per blob, got
  {'s2o': 4.222222222222222, 'o2s': 10.363636363636363}``.
- M8 a missing kind not held against GO: 5 failed, ``assert ('GO' != 'GO')``.
- M9 only one count digit kept: 5 failed, ``BlobMismatch: built: s2o blobs differ from the closure rows on 4 of 9901 pairs;
  first 14->138: blobs say (1, 2), row says (1, 4) (direct, paths)``.
- M10 unchanged blobs counted as changed: 8 failed, ``{'s2o': {'direct': 4, 'exist': 4}} != {'s2o': {'exist': 3,
  'direct': 3}}``.
- M11 the rest limit loosened to 0.25 where it is applied: 5 failed, ``assert ('GO' == 'STORAGE ONLY'``.
- M12 STORAGE ONLY from any one world: 1 failed, ``assert 'STORAGE ONLY' == 'NO-GO'``.
"""
import copy

import pytest
from sqlalchemy import text
from sqlmodel import Session, SQLModel

from benchmarks import tk345_closure_blobs as tk
from benchmarks.atlassian_scale_bench import make_engine
from zanzibar.graphindex import ReachabilityIndex
from zanzibar.graphindex.models import IndexStore
from zanzibar.graphindex.pairform import start_in_rows_form


# ---------------------------------------------------------------------------
# Hand-worked world: three people join a group that holds two documents
# ---------------------------------------------------------------------------

U1, U2, U3, G, D1, D2, H = 1, 2, 3, 10, 20, 21, 11
P = tk.pair
GROUP = {P(G, D1): (1, 1), P(G, D2): (1, 1)}
JOINED = {**GROUP, **{P(u, G): (1, 1) for u in (U1, U2, U3)}, **{P(u, d): (0, 1) for u in (U1, U2, U3) for d in (D1, D2)}}


def _diff(before, after):
    return tk.changed_blobs(tk.build_blobs(before), tk.build_blobs(after))


def test_three_people_join_a_group_counts_by_hand():
    """Nine rows (3 x group + 3 x 2 documents) against ten blobs: each person's ``exist`` and ``direct`` blob, the
    ``exist`` blob of the group and of both documents, and the group's ``direct`` blob."""
    assert len(tk.changed_pairs(GROUP, JOINED)) == 9
    keys = _diff(GROUP, JOINED)
    assert tk.blob_counts(keys) == {'s2o': {'exist': 3, 'direct': 3}, 'o2s': {'exist': 3, 'direct': 1}}
    after = tk.build_blobs(JOINED)
    # Portable roaring by hand. n values are 16 bytes of header + 2n; r runs are 11 + 4r, header included, and are
    # chosen only when the container itself (2 + 4r against 2n) is smaller.
    assert len(after['s2o', 'direct', U1, 0]) == 18         # {10}
    assert len(after['s2o', 'exist', U1, 0]) == 22          # {10, 20, 21}
    assert len(after['o2s', 'exist', D1, 0]) == 24          # {1, 2, 3, 10}
    assert len(tk.build_blobs({P(u, G): (1, 1) for u in range(1, 5)})['o2s', 'direct', G, 0]) == 15     # {1, 2, 3, 4}: one run


def test_a_second_path_adds_a_count_digit_by_hand():
    """u1 also joins h, which holds d1 too: the pair u1 -> d1 goes from one path to two, which changes no
    ``exist`` blob of that pair, only digit 0 of (paths - 1) in both directions."""
    before = {**JOINED, P(H, D1): (1, 1)}
    after = {**before, P(U1, H): (1, 1), P(U1, D1): (0, 2)}
    assert tk.blob_counts(_diff(before, after)) == {'s2o': {'exist': 1, 'direct': 1, 'count.0': 1},
                                                    'o2s': {'exist': 1, 'direct': 1, 'count.0': 1}}


def test_blobs_split_at_65536_and_hold_every_count():
    far = 5 * 65536 + 7
    closure = {P(U1, 7): (1, 1), P(U1, far): (0, 6), P(far, U2): (3, 2**31 - 1), P(4_000_000_000, 7): (2, 2)}
    blobs = tk.build_blobs(closure)
    assert {k[3] for k in blobs if k[:3] == ('s2o', 'exist', U1)} == {0, 5}
    tk.assert_blobs_equal_rows(blobs, closure, 'hand')
    assert {k[1] for k in blobs if k[:1] == ('s2o',) and k[2] == U1} == {'exist', 'direct', 'count.0', 'count.2'}   # 6 - 1 = 0b101


def test_nothing_changed_counts_nothing():
    assert _diff(JOINED, dict(JOINED)) == set() == tk.changed_pairs(JOINED, dict(JOINED))
    assert tk.scattered_fall(JOINED, dict(JOINED)) == {}


# ---------------------------------------------------------------------------
# The same world written through the shipped index
# ---------------------------------------------------------------------------

def _index(path):
    boot = make_engine(path)
    SQLModel.metadata.create_all(boot)
    with Session(boot) as s:
        s.add(IndexStore(id='gidx'))
        s.commit()
        start_in_rows_form(s, 'gidx')          # the meter counts row writes of the closure
        s.commit()
        idx = ReachabilityIndex(s, 'gidx')
        for d in ('d1', 'd2'):
            idx.add_edge('member', 'group', 'g', 'viewer', 'doc', d)
        s.commit()
    boot.dispose()
    eng = make_engine(path)
    meter = tk.Meter(eng, path)
    sess = Session(eng)
    idx = ReachabilityIndex(sess, 'gidx')
    meter.attach(idx)
    return meter, sess, idx


@pytest.fixture
def small(tmp_path):
    meter, sess, idx = _index(tmp_path / 'hand.sqlite')
    before = tk.read_closure(meter.path)
    yield meter, sess, idx, before, tk.build_blobs(before)
    sess.close()
    sess.get_bind().dispose()


def test_the_meter_counts_the_hand_world_through_the_real_index(small):
    """Rows, blobs, outbox rows and the inside / outside split, each against the number worked out above. Red under
    M1, M3 and M7."""
    meter, sess, idx, before, blobs = small

    def join():
        for u in ('u1', 'u2', 'u3'):
            idx.add_edge('...', 'user', u, 'member', 'group', 'g')
        sess.commit()
    counts, after, _ = meter.measure(before, blobs, join)
    assert (len(before), len(after)) == (2, 11)
    assert counts['rows'] == dict(inserted=9, deleted=0, updated=0, changed=9, gross=9)
    assert counts['blobs']['by'] == {'s2o': {'exist': 3, 'direct': 3}, 'o2s': {'exist': 3, 'direct': 1}}
    assert (counts['blobs']['total'], counts['blobs']['exist']) == (10, 6)
    assert counts['outbox'] == 9 and counts['residue'] == counts['reconcile_subject'] == 0
    assert 0 < counts['statements_outside'] < counts['statements'] and counts['edge_writes_outside'] == 0


def test_gross_rows_see_a_pair_that_changes_twice(small):
    """A person joins and leaves in one transaction: three rows in, three rows out, nothing different after.
    This is why row-writes are tallied and not only compared."""
    meter, sess, idx, before, blobs = small

    def join_and_leave():
        idx.add_edge('...', 'user', 'u1', 'member', 'group', 'g')
        idx.remove_edge('...', 'user', 'u1', 'member', 'group', 'g')
        sess.commit()
    counts, _, _ = meter.measure(before, blobs, join_and_leave)
    assert counts['rows'] == dict(inserted=0, deleted=0, updated=0, changed=0, gross=6)
    assert counts['blobs']['total'] == counts['changed_bytes'] == 0


def test_no_write_at_all_is_zero_in_every_column(small):
    meter, _, _, before, blobs = small
    counts, _, _ = meter.measure(before, blobs, lambda: None)
    assert not any(tk.zero_columns(counts).values())
    assert counts['statements'] == counts['statements_outside'] == 0


def test_a_statement_is_outside_unless_the_closure_update_issued_it(small):
    meter, sess, idx, before, blobs = small
    counts, _, _ = meter.measure(before, blobs, lambda: sess.connection().execute(text("select 1")).all())
    assert (counts['statements'], counts['statements_outside']) == (1, 1)
    meter.reset()
    idx._add_direct_edge_unsafe(1, 2, -1)      # g -> d1, called directly: every statement is the closure's
    assert meter.statements > 0 and meter.outside == 0
    sess.rollback()


# ---------------------------------------------------------------------------
# A generated open world, where pairs have up to four paths
# ---------------------------------------------------------------------------

@pytest.fixture(scope='module')
def open_world(tmp_path_factory):
    work = tmp_path_factory.mktemp('tk345')
    w, tuples, base, ruleset = tk.build_world('open-u40', work)
    before = tk.read_closure(base)
    return dict(w=w, tuples=tuples, base=base, ruleset=ruleset, before=before, blobs=tk.build_blobs(before))


def _write(world, tmp_path, ops):
    import shutil
    path = tmp_path / 'w.sqlite'
    shutil.copyfile(world['base'], path)
    eng, sess, meter, writer = tk.open_meter(path, world['ruleset'])
    try:
        return meter.measure(world['before'], world['blobs'], lambda: writer.apply(ops))
    finally:
        sess.close()
        eng.dispose()


def test_the_built_closure_decodes_exactly_in_both_directions(open_world):
    tk.assert_blobs_equal_rows(open_world['blobs'], open_world['before'], 'built')
    assert max(n for _, n in open_world['before'].values()) == 4


def test_sabotage_dropping_the_top_slice_is_refused(open_world):
    """PERMANENT. In the open world some pairs have three or four paths, so losing digit 1 of (paths - 1) must
    be seen in each direction. RUN 2026-12-23, the refusal: for each direction
    ``sabotage: s2o blobs differ from the closure rows on 158 of 9901 pairs; first 13->139: blobs say (0, 1), row says
    (0, 3) (direct, paths)``.
    The team worlds have only one path per pair and would stay green, so they cannot be this control."""
    for direction in tk.DIRECTIONS:
        cut = {k: v for k, v in open_world['blobs'].items() if k[:2] != (direction, 'count.1')}
        assert len(cut) < len(open_world['blobs'])
        with pytest.raises(tk.BlobMismatch, match=f'{direction} blobs differ'):
            tk.assert_blobs_equal_rows(cut, open_world['before'], 'sabotage')


def test_an_issue_write_is_measured_and_scattered_ids_fall_by_about_one(open_world, tmp_path):
    """The scatter control must stay near 1 where the real ids do better: with the ids as they are the same function
    gives 4.2 and 10.4 for this write (M7)."""
    ops = next(add for kind, _, add, _ in tk.write_plan(open_world['w'], open_world['tuples']) if kind == 'add_public_issue')
    counts, after, _ = _write(open_world, tmp_path, ops)
    assert counts['rows']['gross'] == counts['rows']['changed'] > 100
    assert all(1.0 <= x <= 1.1 for x in counts['scattered_rows_per_blob'].values())
    assert set(counts['scattered_rows_per_blob']) == set(tk.DIRECTIONS)
    assert counts['reconcile_subject'] > 0 and counts['residue'] > 0 and counts['outbox'] == counts['rows']['changed']
    places = {(d, n, b) for d, _, n, b in tk.changed_blobs(open_world['blobs'], tk.build_blobs(after))}
    assert counts['rows']['changed'] / len(places) > 2


def test_an_empty_transaction_changes_nothing(open_world, tmp_path):
    counts, _, _ = _write(open_world, tmp_path, [])
    assert not any(tk.zero_columns(counts).values())


def test_every_routine_kind_has_three_targets(open_world):
    plan = tk.write_plan(open_world['w'], open_world['tuples'])
    for kind in tk.ROUTINE:
        assert [t for k, t, _, _ in plan if k == kind] == [0, 1, 2]
        assert len({repr(ops) for k, _, ops, _ in plan if k == kind}) == 3
    for kind, _, ops, back in plan:
        assert [r for _, r in ops] == [r for _, r in back] and {o for o, _ in ops} != {o for o, _ in back}
        assert {o for o, _ in ops} == {'remove' if kind == 'revoke_team_member' else 'add'}


# ---------------------------------------------------------------------------
# Id orders
# ---------------------------------------------------------------------------

def test_grouped_ids_are_aligned_ranges_and_decay_moves_a_tenth():
    nodes, project_of = [], {}
    for i in range(200):
        nodes.append((i + 1, 'ticket', f'T{i}', 'can_view'))
        project_of[f'T{i}'] = f'P{i % 4}'
    nodes.append((201, 'user', 'u1', '...'))
    ids = tk.grouped_ids(nodes, project_of)
    assert len(set(ids.values())) == len(nodes)
    blocks = {p: {ids[i + 1] >> 6 for i in range(200) if i % 4 == p} for p in range(4)}      # 50 issues fit an aligned 64
    assert all(len(b) == 1 for b in blocks.values()) and len(set.union(*blocks.values())) == 4
    decayed = tk.grouped_ids(nodes, project_of, moved=0.10)
    home = {p: {decayed[i + 1] >> 6 for i in range(200) if i % 4 == p} for p in range(4)}
    assert any(len(b) > 1 for b in home.values()), 'no issue moved'
    assert len(set(decayed.values())) == len(nodes)
    assert len({tk.scatter(i) for i in range(100_000)}) == 100_000


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------

def _good(name, rows, **over):
    """A world well inside GO: fall 50, a tenth of the bytes, rest 0.10. Well inside, so that a verdict taken from the
    mean of the targets would not notice one bad target."""
    write = dict(step='apply', rows=dict(gross=5000), blobs=dict(total=100, exist=50), changed_bytes=30_000,
                 statements=100, statements_outside=10)
    return dict(name=name, status='complete', writes=[dict(copy.deepcopy(write), kind=k, target=t)
                                                      for k in tk.ROUTINE for t in range(tk.TARGETS)],
                shape=dict(closure_rows=rows, row_bytes=60.0, row_storage_bytes=1000, blob_storage_bytes=100)) | over


def _worlds():
    return [_good('small', 10), _good('mid', 20), _good('big', 30)]


def _spoil(world, kind, target, **fields):
    for x in world['writes']:
        if (x['kind'], x['target']) == (kind, target):
            for k, v in fields.items():
                if isinstance(v, dict):
                    x[k].update(v)
                else:
                    x[k] = v


def test_thresholds_and_worlds_are_the_ones_fixed_before_any_run():
    assert (tk.MIN_FALL, tk.MAX_REST, tk.MIN_STORAGE_FALL, tk.TARGETS) == (10.0, 0.20, 10.0, 3)
    assert set(tk.WORLDS.values()) == {('team', 0.003, 1000, 0.3), ('team', 0.01, 1000, 0.3), ('team', 0.02, 1000, 0.3),
                                       ('team', 0.003, 1000, 0.05), ('team', 0.003, 1000, 1.0),
                                       ('open', 1e-5, 40, None), ('open', 1e-5, 120, None), ('open', 1e-5, 360, None)}


def test_go_when_every_kind_is_exactly_on_the_line():
    ws = _worlds()
    for w in ws:
        for kind in tk.ROUTINE:
            for target in range(tk.TARGETS):
                _spoil(w, kind, target, rows=dict(gross=1000), changed_bytes=60_000, statements_outside=20)
    for worlds in (ws, _worlds()):
        assert tk.decide(worlds) == dict(verdict='GO', used=['mid', 'big'], why=[], missing=[])


@pytest.mark.parametrize('kind', tk.ROUTINE)
@pytest.mark.parametrize('fields, reason', [
    (dict(rows=dict(gross=990)), 'rows / blobs 9.90 is under 10'),
    (dict(statements_outside=21), 'rest 0.21 is over 0.20'),
    (dict(changed_bytes=303_000), 'changed blob bytes are 1.01 of'),
    (dict(blobs=dict(total=0)), 'changed nothing'),
])
def test_sabotage_one_bad_target_of_one_kind_stops_go(kind, fields, reason):
    """PERMANENT. The bad target is the middle one, so a mean, a first or a last target would miss it."""
    ws = _worlds()
    _spoil(ws[2], kind, 1, **fields)
    got = tk.decide(ws)
    assert got['verdict'] == 'STORAGE ONLY' and any(kind in w and reason in w for w in got['why']), got


@pytest.mark.parametrize('kind', tk.ROUTINE)
def test_sabotage_a_missing_kind_or_target_stops_go(kind):
    for drop in (lambda x: x['kind'] == kind, lambda x: x['kind'] == kind and x['target'] == 2):
        ws = _worlds()
        ws[2]['writes'] = [x for x in ws[2]['writes'] if not drop(x)]
        got = tk.decide(ws)
        assert got['verdict'] != 'GO' and any(f'{kind} is missing' in w for w in got['why']), got


def test_sabotage_a_stopped_world_never_counts_as_the_largest():
    """PERMANENT. The stopped world is the largest and looks perfect; the verdict must come from the two finished ones,
    and the stopped one must be named."""
    ws = [_good('a', 10), _good('b', 20), _good('huge', 99, status='STOPPED (time box) while writing')]
    _spoil(ws[0], 'set_level', 0, rows=dict(gross=100))
    got = tk.decide(ws)
    assert got['used'] == ['a', 'b'] and got['verdict'] == 'STORAGE ONLY'
    assert got['missing'] == ['huge: STOPPED (time box) while writing']
    assert tk.decide(ws[1:])['verdict'] == 'NO VERDICT'


def test_storage_only_needs_every_world_and_extra_worlds_never_count():
    ws = _worlds()
    _spoil(ws[2], 'set_level', 0, statements_outside=90)
    assert tk.decide(ws)['verdict'] == 'STORAGE ONLY'
    ws[0]['shape']['blob_storage_bytes'] = 101                          # 9.9x at the smallest world
    assert tk.decide(ws)['verdict'] == 'NO-GO'
    bad = _good('extra', 1000, extra=True, writes=[])
    assert tk.decide([*_worlds(), bad]) == tk.decide(_worlds())
    ws = _worlds()
    ws[0]['shape']['row_storage_bytes'] = None                          # not measured is not a pass
    _spoil(ws[2], 'set_level', 0, statements_outside=90)
    assert tk.decide(ws)['verdict'] == 'NO-GO'


def test_a_run_past_the_time_box_is_reported_as_missing(tmp_path):
    [world] = tk.run_all(['open-u40'], tmp_path, limit_s=0.0, rss_cap_mb=6000, free_floor_mb=0)
    assert world['status'].startswith('STOPPED (time box)')
    assert tk.decide([world])['missing'] == [f'open-u40: {world["status"]}']
    assert 'NO VERDICT' in tk.report([world])
