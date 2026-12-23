"""Pins for the TK-325 team-scoped Jira profile (benchmarks/atlassian_scale_gen.py ``profile='team'``)
and the bench harness pieces that carry its numbers (benchmarks/atlassian_scale_bench.py).

What is pinned: the TK-314 worlds are byte-identical to before the profile was added; the team
world is deterministic, duplicate-free and admission-valid; its shape matches the cited
parameters; WHO CAN SEE WHAT (full user grid on sampled issues, read from the set engine) matches
what the owner described (team members; the helpdesk's agents, reporter and named participants;
everybody on the public project); the by-construction check classes agree with the backends; the
graph index agrees with the set engine on a slice; the DEC-42 verdict function reads the
thresholds; the live-dialect assertion refuses a non-PG connection for a PG request.

Sabotage log (observed 2026-12-23, session of the TK-325 builder; each restored afterwards, the
file byte-identical, the module green again). The literal lines are in each test's docstring.
"""

import random

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel

from benchmarks import atlassian_scale_bench as bench
from benchmarks import atlassian_scale_gen as gen
from zanzibar.setengine import RoaringSets, SetEngine

# sha256 + tuple count of the TK-314 worlds (n_users=60), taken from the code as it stood BEFORE
# the team profile was added (2026-12-23, HEAD 6b3d2f1)
OLD_WORLDS = [
    ('jira', 0.0003, {}, 'fceb8a17c4f550dbe8db252cc191fa2896d05461b7e150c125d274d77835316e', 3182),
    ('jira', 0.0003, {'profile': 'scoped'}, '9745dd36b62b00194e37e46696db4aa3b84acbce540f2045a1524e43a2740894', 3167),
    ('jira', 0.0003, {'group_depth': 3}, '7d0307967789fb7d4bc89824f10a80119f39f01d1c1d5d7822a3c7dbf0cf0002', 1850),
    ('confluence', 0.001, {}, '28f62772765f9a4b50cea951ed1b6356c482490d0977a906348db37a00742e2b', 6148),
    ('confluence', 0.001, {'group_depth': 3}, 'def442d6a242c9cd086f08c53243d6d396df6c6d01b744ee6f4dbc54ad3e3477', 4851),
]


def _team(f=0.05, mult=0.01, **kw):
    return gen.make_world('jira', f, profile='team', issue_mult=mult, **kw)


def _set_engine(tuples):
    eng = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(eng)
    se = SetEngine(Session(eng), 'sb', gen.schema_text('jira'), object_wildcard_shapes=frozenset(), ops=RoaringSets)
    for t in tuples:
        se.add_tuple(*t)           # raises AdmissionRejected on an invalid tuple
    se.session.commit()
    return se


@pytest.mark.parametrize('world,f,kw,sha,n', OLD_WORLDS, ids=[f'{w}-{k}' for w, _, k, _, _ in OLD_WORLDS])
def test_existing_profiles_generate_byte_identical_worlds(world, f, kw, sha, n):
    """The team profile must not move a single tuple of the TK-314 worlds (their results are cited).

    Sabotage (2026-12-23): in ``_jira`` the assignee probability ``rr() < 0.85`` became ``0.84``.
    Observed (``-k 'byte_identical and jira-' -x``, rc=1): ``AssertionError: assert
    ('c70452fb67e...876bea', 3182) == ('fceb8a17c4f...35316e', 3182)`` on ``[jira-{}]``; restored
    byte-identical (sha256 7cf26bc0d1c8...), green."""
    got = gen.tuples_sha(gen.make_world(world, f, n_users=60, **kw))
    assert got == (sha, n)


def test_team_world_is_deterministic_seeded_unique_and_admission_valid():
    a = gen.tuples_sha(_team())
    assert a == gen.tuples_sha(_team())
    assert a[0] != gen.tuples_sha(_team(seed=7))[0]
    ts = list(gen.generate(_team()))
    assert len(ts) == len(set(ts)), 'the generator emitted a duplicate tuple'
    _set_engine(ts)


def test_team_profile_is_jira_flat_groups_only_and_the_scale_knobs_scale():
    with pytest.raises(ValueError):
        gen.make_world('confluence', 0.05, profile='team')
    with pytest.raises(ValueError):
        gen.make_world('jira', 0.05, profile='team', group_depth=3)
    small, big = _team(f=0.05), _team(f=0.1)
    assert (small.n_users, big.n_users) == (50, 100)                       # f scales people (1,000 at f=1)
    for w in (small, big):
        list(gen.generate(w))
    assert big.counts['teams'] > small.counts['teams'] and big.counts['projects'] > small.counts['projects']
    one, ten = _team(mult=0.01), _team(mult=0.1)
    list(gen.generate(one)), list(gen.generate(ten))
    assert ten.counts['issues'] > 5 * one.counts['issues']                 # issue_mult scales issues, not people
    assert ten.counts['users'] == one.counts['users'] == 50


def test_team_shape_matches_the_cited_parameters():
    w = _team(f=0.3, mult=0.02)
    ts = list(gen.generate(w))
    ix = w.index
    # emitted role tuples == the Index the query builders read
    got: dict = {}
    for t in ts:
        if t[3] == 'role_developers' and t[4] == 'project':
            got.setdefault(t[5], []).append(t[2])
    assert {k: sorted(v) for k, v in got.items()} == \
        {f'P{p}': sorted(g) for p, g in enumerate(ix.proj_teams) if g}
    # every person is in 1-3 teams (owner)
    per_person = [len(ix.user_groups.get(u, ())) for u in ix.users]
    assert min(per_person) >= 1 and max(per_person) <= 3, (min(per_person), max(per_person))
    # every team owns 1-2 ordinary projects (owner); the helpdesk and the public project are extra
    owned: dict = {}
    for p, k in enumerate(ix.proj_kind):
        if k == 'ordinary':
            owned[ix.proj_teams[p][0]] = owned.get(ix.proj_teams[p][0], 0) + 1
    hd_team = ix.proj_teams[ix.hd_project][0]
    assert set(owned) == set(ix.groups), 'a team owns no ordinary project'
    assert all(1 <= n <= 2 for n in owned.values())
    sizes = [len(m) for m in ix.group_users.values()]
    assert all(1 <= s <= 22 for s in sizes) and 8 <= sum(sizes) / len(sizes) <= 13, sizes
    # exactly one helpdesk and one public project; helpdesk has 10k+ at f=1 (11,000 * f * mult here)
    assert ix.proj_kind.count('helpdesk') == ix.proj_kind.count('public') == 1
    assert ix.proj_teams[ix.pub_project] == [] and ix.hd_agents == ix.group_users[hd_team]
    assert w.counts['helpdesk_issues'] == int(round(11_000 * 0.3 * 0.02))
    assert max(len(v) for v in ix.t_participants.values()) <= 15
    assert max(sum(1 for t in ts if t[3] == 'assignee' and t[5] == T) for T in
               {f'T{t}' for t in ix.t_participants}) <= 16            # participants + the agent assignee


def _grid(se, users, T):
    return {u for u in users if se.check('...', 'user', u, 'can_view', 'ticket', T)}


def test_who_can_see_an_issue_matches_the_owners_description():
    """Full user grid, read from the set engine (not from the Index labels), on sampled issues:
    an ordinary issue is visible to exactly the people on its project's teams; a helpdesk issue to
    exactly its agents plus the reporter plus the named participants; the public project to everyone.

    Sabotage: not run against THIS test (its failure message is
    ``{kind} issue T.. visible to N people, wanted M``); the helpdesk-open knob is observed red in
    ``test_sabotaged_worlds_turn_their_class_red`` and in ``--mode controls-team`` (2026-12-23)."""
    w = _team(f=0.1, mult=0.02)
    ts = list(gen.generate(w))
    ix = w.index
    se = _set_engine(ts)
    named: dict = {}
    for t in ts:
        if t[3] in ('reporter', 'assignee') and t[4] == 'ticket':
            named.setdefault(t[5], set()).add(t[2])
    r = random.Random(3)
    users = set(ix.users)
    for p, kind in enumerate(ix.proj_kind):
        lo, hi = ix.proj_range[p]
        for t in r.sample(range(lo, hi), min(6, hi - lo)):
            T = f'T{t}'
            seen = _grid(se, ix.users, T)
            if kind == 'public':
                want = users
            elif kind == 'helpdesk':
                want = set(ix.hd_agents) | named[T]
            else:
                want = {u for g in ix.proj_teams[p] for u in ix.group_users[g]}
            assert seen == want, f'{kind} issue {T} visible to {len(seen)} people, wanted {len(want)}'


def test_by_construction_check_classes_agree_with_the_set_engine_and_the_mix_is_not_degenerate():
    w = _team()
    ts = list(gen.generate(w))
    se = _set_engine(ts)
    q = gen.team_queries(w, n_checks=700)
    classes = {c for c, _ in q['checks'] if c != 'ghost'}
    assert classes == set(q['expect']) | {'random'}
    for c, want in q['expect'].items():
        qs = [x for cc, x in q['checks'] if cc == c]
        assert len(qs) >= 100, c
        assert all(bool(se.check(*x)) == want for x in qs), c
    assert not any(se.check(*x) for c, x in q['checks'] if c == 'ghost')
    real = [bool(se.check(*x)) for c, x in q['checks'] if c != 'ghost']
    assert 0.15 <= sum(real) / len(real) <= 0.85


@pytest.mark.parametrize('knob,cls', [('sabotage_helpdesk_open', 'hd_outsider'),
                                      ('sabotage_drop_participants', 'hd_participant')])
def test_sabotaged_worlds_turn_their_class_red(knob, cls):
    """Permanent sabotage: the generator knob changes who can see the helpdesk, and the matching
    by-construction class must disagree with the backend (and the unsabotaged world must not).
    Observed 2026-12-23 on the set engine (record ``control_sabotage`` of ``--mode controls-team``), n_users=50, 700 checks: ``sabotage_helpdesk_open`` ->
    ``hd_outsider`` 100 of 100 wrong; ``sabotage_drop_participants`` -> ``hd_participant`` 100 of
    100 wrong (the same numbers as ``--mode controls-team``, record ``control_sabotage``)."""
    def wrong(w):
        se = _set_engine(list(gen.generate(w)))
        q = gen.team_queries(w, n_checks=700)
        return sum(1 for c, x in q['checks'] if c == cls and bool(se.check(*x)) != q['expect'][c])
    assert wrong(_team()) == 0
    assert wrong(_team(**{knob: True})) >= 50


@pytest.fixture(scope='module')
def both():
    """ONE tiny team world loaded into the set engine and the graph index (the processor path of
    ``_harness.build_graph``), shared by every test that needs both: the graph build is the slow part
    (about a minute on a loaded laptop, whatever the issue count, because it scales with the 24 permission
    schemes and the people) and nothing here writes to either backend afterwards."""
    return _both_backends()


def test_graph_index_agrees_with_the_set_engine_on_a_tiny_team_world(both):
    q, se, g = both
    qs = [x for c, x in q['checks']]
    assert len({bool(se.check(*x)) for x in qs}) == 2          # the slice has both answers
    for x in qs:
        assert bool(se.check(*x)) == bool(g.check(*x)), x


@pytest.mark.parametrize('seconds,n,want', [(0.4, 5, 'target'), (0.5, 5, 'target'), (0.7, 50, 'slow'),
                                            (0.7, 1000, 'tolerable'), (1.0, 999, 'slow'), (1.0, 5000, 'tolerable'),
                                            (1.2, 5000, 'slow')])
def test_dec42_verdicts(seconds, n, want):
    """DEC-42 with its 2026-12-12c amendment: <= 0.5 s target at any size; 0.5-1 s tolerable only
    for 1,000+ results; otherwise slow. Sabotage (2026-12-23): ``dec42`` accepting ``n_results >= 100``
    for the tolerable band became ``n_results >= 10``. Observed (``-k dec42 -x``, rc=1):
    ``FAILED test_dec42_verdicts[0.7-50-slow]``, ``AssertionError: assert 'tolerable' == 'slow'``;
    restored byte-identical (sha256 82bc8a631a8a...), green."""
    assert bench.dec42(seconds, n) == want


def test_live_dialect_is_read_from_the_connection_and_a_pg_request_refuses_a_non_pg_dsn(tmp_path, monkeypatch):
    """A 'PG' number measured on SQLite is the TK-325 trap. ``live_dialect`` reads the dialect off a
    live connection; ``Target('pg', ...)`` given a SQLite DSN stops before any DDL; ``make_target``
    refuses ``--db pg`` with no DSN instead of falling back.

    Sabotage (2026-12-23): deleting the ``assert got == 'postgresql'`` line in ``Target.begin`` makes
    the ``begin`` call fall through to ``create schema`` on SQLite. Observed (``-k live_dialect -x``,
    rc=1): ``sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) near "schema": syntax error
    [SQL: create schema tk325_1797963157329820600]``; restored byte-identical (sha256 82bc8a631a8a...)."""
    eng = create_engine(f'sqlite:///{tmp_path / "x.sqlite"}')
    info = bench.live_dialect(eng)
    assert info['dialect'] == 'sqlite' and info['server'].startswith('SQLite ')
    eng.dispose()
    tgt = bench.Target('pg', tmp_path, dsn=f'sqlite:///{tmp_path / "y.sqlite"}')
    with pytest.raises(AssertionError, match='live connection is sqlite'):
        tgt.begin('x')
    monkeypatch.delenv('ZANZIBAR_TEST_DSN', raising=False)

    class A:
        db, dsn = 'pg', None
    with pytest.raises(SystemExit):
        bench.make_target(A, tmp_path)


# ---------------------------------------------------------------------------------------------
# Repair round (2026-12-23): relative --out, crash vs recorded assertion, full-answer equality
# ---------------------------------------------------------------------------------------------

import json
import os
import sys


def _records(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]


def test_resolve_out_is_absolute_for_a_relative_path_and_a_cell_runs_with_one(tmp_path, monkeypatch):
    """A relative ``--out`` (the form in the matrix docstring) used to become
    ``benchmarks/results/<relative>``, a directory that does not exist, so every cell crashed.
    ``resolve_out`` keeps an absolute path, keeps a bare name in ``benchmarks/results`` (TK-314) and
    reads anything with a directory part against the cwd; a real cell then writes there.

    Sabotage (2026-12-23): ``resolve_out`` returning ``RESULTS / p`` always. Observed (rc=1): ``AssertionError: assert WindowsPath('.../wt-tk325/benchmarks/results/sub/dir/m.jsonl') == WindowsPath('.../test_resolve_out_is_absolute_f0/sub/dir/m.jsonl')``; restored byte-identical."""
    assert bench.resolve_out(str(tmp_path / 'a.jsonl')) == tmp_path / 'a.jsonl'
    assert bench.resolve_out('a.jsonl') == bench.RESULTS / 'a.jsonl'
    monkeypatch.chdir(tmp_path)
    assert bench.resolve_out('sub/dir/m.jsonl') == (tmp_path / 'sub' / 'dir' / 'm.jsonl').resolve()
    monkeypatch.setattr(sys, 'argv', ['x', '--world', 'jira', '--profile', 'team', '--scale', '0.02', '--backend', 'set',
                                      '--issue-mult', '0.01', '--checks', '700', '--skip-lookups', '--skip-writes',
                                      '--out', 'sub/dir/m.jsonl', '--dbdir', 'db'])
    assert bench.main() == 0
    recs = _records(tmp_path / 'sub' / 'dir' / 'm.jsonl')
    assert recs[-1]['phase'] == 'done' and recs[-1]['dialect'] == 'sqlite'


@pytest.mark.parametrize('rc,recs,want', [(0, [{'phase': 'done'}], 'ok'), (1, [{'phase': 'assertion_failed'}, {'phase': 'done'}], 'assertion_red'),
                                          (1, [{'phase': 'start'}], 'crash'), (0, [], 'crash'), (3, [], 'wall'),
                                          ('driver_timeout', [{'phase': 'done'}], 'timeout'), (2, [{'phase': 'done'}], 'crash')])
def test_matrix_classify_tells_a_crash_from_a_recorded_assertion(rc, recs, want):
    """rc 1 is BOTH 'an assertion went red, recorded' and 'Python crashed'; only the ``done`` record
    tells them apart.

    Sabotage (2026-12-23): the ``done``-record test in ``classify`` replaced by ``if False:``. Observed (rc=1): ``assert 'assertion_red' == 'crash'`` on ``[1-recs2-crash]`` and ``assert 'ok' == 'crash'`` on ``[0-recs3-crash]``; restored byte-identical."""
    from benchmarks import atlassian_team_matrix as tm
    assert tm.classify(rc, recs) == want


def test_matrix_a_crashed_cell_is_recorded_as_a_crash_and_skip_done_reruns_it(tmp_path, monkeypatch):
    """End to end with real subprocesses: ``--dbdir`` naming an existing FILE makes the bench crash
    (rc 1, no ``done`` record). The driver records ``outcome: crash`` and a rerun with ``--skip-done``
    runs the cell again instead of treating it as finished. Relative ``--out`` on purpose.

    Sabotage (2026-12-23): same ``classify`` sabotage. Observed (rc=1): ``assert (['assertion_red'] == ['crash', 'crash']`` (the bench's own crash was ``FileExistsError ... notadir``); restored byte-identical."""
    from benchmarks import atlassian_team_matrix as tm
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'notadir').write_text('x')
    argv = ['x', '--scales', '0.02', '--dbs', 'sqlite', '--backends', 'set', '--issue-mult', '0.01', '--cell-limit', '120',
            '--passes', 'reads', '--extra', '--checks 700 --skip-writes --skip-lookups', '--out', 'out/m.jsonl', '--dbdir', 'notadir']
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join((str(bench.ROOT), str(bench.ROOT / 'src'))))
    for again in (False, True):
        monkeypatch.setattr(sys, 'argv', argv + (['--skip-done'] if again else []))
        assert tm.main() == 0
    exits = [r for r in _records(tmp_path / 'out' / 'm.jsonl') if r['phase'] == 'cell_exit']
    assert [r['outcome'] for r in exits] == ['crash', 'crash'] and exits[0]['rc'] == 1


def test_answer_digest_covers_every_check_not_the_first_500(tmp_path):
    """``answers_sig500`` hashed ``ans[:500]``, and the team profile emits its 'member' class first
    (all True by construction), so the signature was a constant at tenant scale. ``phase_checks`` now
    records ``answers_sha256_all`` (and one per class); flipping one 'random' answer changes it, and
    the first-500 signature does not (the trap, pinned).

    Sabotage (2026-12-23): ``answers_sha`` hashing ``ans[:500]``. Observed (rc=1): ``AssertionError: assert '309e4618c5d48ca3' != '309e4618c5d48ca3'``; restored byte-identical."""
    w = _team(f=0.1, mult=0.02)
    se = _set_engine(list(gen.generate(w)))       # generate first: it builds ``w.index``
    q = gen.team_queries(w, n_checks=1400)
    assert {c for c, _ in q['checks'][:200]} == {'member'}
    flip = [x for c, x in q['checks'] if c == 'random'][-1]

    class Wd:
        def set_phase(self, *a, **k):
            pass

    def run(name, flipped):
        class Be:
            def check(self, *x):
                return se.check(*x) != (flipped and x == flip)
        out = tmp_path / name
        bench.phase_checks(Be(), q['checks'], w, bench.Log(out, dict(id='t')), Wd(), q['expect'])
        return [r for r in _records(out) if r['phase'] == 'checks'][0]
    a, b = run('a.jsonl', False), run('b.jsonl', True)
    assert a['answers_sig500'] == b['answers_sig500']
    assert a['answers_sha256_all'] != b['answers_sha256_all']
    assert a['class_sha256']['random'] != b['class_sha256']['random'] and a['class_sha256']['member'] == b['class_sha256']['member']


def _swap_one_id(monkeypatch, entity_type):
    """Sabotage helper: the graph index's ``filter_result`` for ``entity_type`` returns the SAME NUMBER
    of results with one of them replaced by another real node of the same type and predicate, so a
    comparison of sizes passes and a comparison of identities fails."""
    import copy
    from zanzibar.graphindex.wildcard import WildcardIndex
    orig = WildcardIndex.filter_result

    def bad(self, res, t=None, p=None):
        r = copy.copy(orig(self, res, t, p))
        if t == entity_type and r.node_ids:
            first = sorted(r.node_ids)[0]
            nodes = self.idx._load_nodes(range(1, 4000))
            kind = (nodes[first].type, nodes[first].predicate)
            other = [i for i, n in sorted(nodes.items()) if (n.type, n.predicate) == kind and i not in r.node_ids]
            if other:
                r.node_ids = (set(r.node_ids) - {first}) | {other[0]}
        return r
    monkeypatch.setattr(WildcardIndex, 'filter_result', bad)


def _both_backends(f=0.03, mult=0.0005):
    from benchmarks._harness import build_graph
    w = _team(f=f, mult=mult)
    ts = list(gen.generate(w))
    se = _set_engine(ts)
    g, _ = build_graph(gen.schema_text('jira'), frozenset(), ts)
    return gen.team_queries(w, n_checks=140), se, g


def test_lookup_and_reverse_covers_are_equal_across_backends_and_a_swapped_identity_is_seen(monkeypatch, both):
    """``result_cover`` (keys, marker shapes, exclusions) of one subject per lookup label and of the
    reverse tickets is identical on the set engine and the graph index, and so are their digests. With
    the graph returning the same NUMBER of results but one wrong ticket (or user), the covers differ,
    which a size comparison would not see.

    Sabotage (2026-12-23): ``result_cover`` returning the SIZES of the key sets (``frozenset(range(len(keys)))``), i.e. the old count comparison. Observed (rc=1): ``assert ({'heavy:u17': ... 'ghost:ghost0': 0} == {...})`` in this test, and both ``controls_team`` swap cases failed; restored byte-identical."""
    q, se, g = both
    lk_s, rev_s = bench.control_covers(se, q)
    lk_g, rev_g = bench.control_covers(g, q)
    assert len(lk_s) == 4 and {k.split(':')[0] for k in lk_s} == {'heavy', 'agent', 'typical', 'ghost'}
    assert len(rev_s) == 12 and sum(len(v[0]) for v in lk_s.values()) > 0 and sum(len(v[0]) for v in rev_s.values()) > 0
    assert lk_s == lk_g and rev_s == rev_g
    assert {k: bench.cover_digest(v) for k, v in lk_s.items()} == {k: bench.cover_digest(v) for k, v in lk_g.items()}

    def sizes(d):
        return {k: len(v[0]) for k, v in d.items()}
    for ent in ('ticket', 'user'):
        with monkeypatch.context() as m:
            _swap_one_id(m, ent)
            lk_x, rev_x = bench.control_covers(g, q)
        if ent == 'ticket':
            assert sizes(lk_x) == sizes(lk_s) and lk_x != lk_s and rev_x == rev_s
        else:
            assert sizes(rev_x) == sizes(rev_s) and rev_x != rev_s and lk_x == lk_s


@pytest.mark.parametrize('swap,want_rc', [(None, 0), ('ticket', 1), ('user', 1)])
def test_controls_team_goes_red_when_the_graph_returns_the_wrong_identities(tmp_path, monkeypatch, swap, want_rc):
    """``--mode controls-team`` end to end (set:roaring, set:py, graph on a tiny SQLite world), with a
    RELATIVE ``--out``. Unsabotaged: rc 0, ``controls: PASS``. With the graph's ``filter_result``
    returning the same number of tickets (or users) but one of them wrong: rc 1 and the matching
    ``same_*_answers`` flag False; the old size-only control passed both.

    Sabotage (2026-12-23): the control's ``same_vis`` compared ``lookup_sizes`` instead of ``lookup_digests``. Observed (rc=1): ``FAILED ...wrong_identities[ticket-1]`` (a swapped ticket passes a size comparison); the ``result_cover`` sabotage above fails ``[user-1]`` too; restored byte-identical."""
    monkeypatch.chdir(tmp_path)
    if swap:
        _swap_one_id(monkeypatch, swap)
    monkeypatch.setattr(sys, 'argv', ['x', '--mode', 'controls-team', '--scale', '0.03', '--issue-mult', '0.0005',
                                      '--out', 'o/c.jsonl', '--dbdir', 'db'])
    assert bench.main() == want_rc
    recs = _records(tmp_path / 'o' / 'c.jsonl')
    eq = [r for r in recs if r['phase'] == 'control_equivalence'][0]
    assert recs[-1]['phase'] == 'done' and recs[-1]['controls'] == ('PASS' if want_rc == 0 else 'FAIL')
    assert eq['same_lookup_answers'] == (swap != 'ticket') and eq['same_reverse_answers'] == (swap != 'user')



# ---------------------------------------------------------------------------------------------
# Polish round (2026-12-23): per-ticket reverse digests, filter_result timed, read/write passes, db_mb
# ---------------------------------------------------------------------------------------------

class _Wd:
    def set_phase(self, *a, **k):
        pass


def test_reverse_records_one_digest_per_ticket_so_a_cut_short_run_compares_on_the_common_prefix(tmp_path, both):
    """The reverse record carried ONE digest over every ticket it managed to run, so a backend cut short
    by ``--reverse-box`` (the graph did 61 of 100) never matched the other even with equal answers. Now
    ``answer_digests`` is one ``[ticket, digest]`` per ticket run, and the shorter run equals the longer
    one's first ``n``. The graph here is slowed so the 0.3 s box stops it after 2 tickets.

    Sabotage (2026-12-23): ``phase_reverse`` emitting only ``answer_sha`` (the ``answer_digests=digests``
    argument removed). Observed: ``KeyError: 'answer_digests'`` (``-k one_digest_per_ticket -x``, rc=1); restored."""
    import time as _t
    from types import SimpleNamespace
    q, se, g = both
    assert len(q['reverses']) > 4

    class Slow:                      # the graph, 0.25 s per reverse call
        def __getattr__(self, name):
            return getattr(g, name)

        def lookup_reverse(self, *a):
            _t.sleep(0.25)
            return g.lookup_reverse(*a)
    w = SimpleNamespace(profile='team')

    def run(be, box, name):
        out = tmp_path / name
        bench.phase_reverse(be, q['reverses'], w, bench.Log(out, dict(id='t')), _Wd(),
                            SimpleNamespace(reverse_box=box, call_cap=900.0))
        return [r for r in _records(out) if r['phase'] == 'reverse'][0]
    full, cut = run(se, 1e9, 'full.jsonl'), run(Slow(), 0.3, 'cut.jsonl')
    assert full['n'] == len(q['reverses']) and 1 <= cut['n'] < full['n'], (full['n'], cut['n'])
    assert len(full['answer_digests']) == full['n'] and len(cut['answer_digests']) == cut['n']
    assert cut['answer_digests'] == full['answer_digests'][:cut['n']]
    assert cut['answer_sha'] != full['answer_sha']                    # the combined digest could not tell
    assert 'total_stats' in full and 'filter_stats' in full


def _one_to_one(pairs):
    """``pairs`` of (brute-force answer set, recorded digest): equal digests exactly when equal answers."""
    return len({a for a, _ in pairs}) == len({d for _, d in pairs}) == len(set(pairs))


def test_recorded_digests_identify_the_answer_set_not_its_size(tmp_path, monkeypatch, both):
    """The recorded digests are compared with answers computed WITHOUT the lookup surface: the full
    ``check`` grid (every user on every reverse ticket; every ticket for every lookup subject). Two
    records share a digest exactly when their brute-force answer sets are equal, on a world that has
    different answers of the SAME size. Then the graph index: the digests of the honest run equal the
    set engine's, and with one user (or ticket) per answer swapped for another, the count unchanged,
    the per-ticket digests, the combined reverse ``answer_sha`` and the lookup ``answer_sha`` all move.

    Sabotage (2026-12-23), each alone, rc=1, restored:
    * per-ticket digest the constant ``'x'``: ``AssertionError: reverse digests do not follow the answers``,
      ``where False = _one_to_one([(frozenset({'u10', 'u15', ...}), 'x'), ...])``;
    * per-ticket digest ``str(len(filt.node_ids))``: the same message, ``..., 'u22', ...}), '11'), ... '30'), ... '7')``;
    * ``cover_digest`` hashing ``len(part)`` for each part: the same message;
    * lookup ``answer_sha = str(n_obj)``: ``AssertionError: lookup digests do not follow the answers``;
    * reverse ``answer_sha`` hashing ``len(digests)``: ``assert 'ad57366865126e55' != 'ad57366865126e55'``;
    * per-ticket digest without the first sorted element: ``At index 0 diff: ['T7', '783e25228fdb6bc9'] !=
      ['T7', 'd29ba604d29dc849']``."""
    from types import SimpleNamespace
    q, se, g = both
    w = _team(f=0.03, mult=0.0005)
    tickets = {t[5] for t in gen.generate(w) if t[4] == 'ticket'}
    users = w.index.users
    knobs = SimpleNamespace(reverse_box=1e9, lookup_box=1e9, call_cap=900.0)
    prof = SimpleNamespace(world='jira', profile='team')

    def run(be, name):
        out = tmp_path / name
        log = bench.Log(out, dict(id='t'))
        bench.phase_reverse(be, q['reverses'], prof, log, _Wd(), knobs)
        bench.phase_lookups(be, q['lookups'], prof, log, _Wd(), knobs)
        recs = _records(out)
        return ([r for r in recs if r['phase'] == 'reverse'][0],
                {r['user']: (r['visible'], r['answer_sha']) for r in recs if r['phase'] == 'lookup'})

    def same_size_different_answer(answers):
        return len({len(a) for a in answers}) < len(set(answers))
    rev, lk = run(se, 'set.jsonl')
    viewers = {T: frozenset(_grid(se, users, T)) for T in {rq[2] for _, rq in q['reverses']}}
    visible = {u: frozenset(T for T in tickets if se.check('...', 'user', u, 'can_view', 'ticket', T)) for u in lk}
    assert same_size_different_answer(viewers.values()) and same_size_different_answer(visible.values())
    assert [T for T, _ in rev['answer_digests']] == [rq[2] for _, rq in q['reverses']]
    assert _one_to_one([(viewers[T], d) for T, d in rev['answer_digests']]), 'reverse digests do not follow the answers'
    assert _one_to_one([(visible[u], d) for u, (_, d) in lk.items()]), 'lookup digests do not follow the answers'
    # and the digest is that of the WHOLE brute-force answer, not of a part that happens to tell these apart
    none: frozenset = frozenset()
    assert rev['answer_digests'] == [[T, bench.cover_digest((frozenset(('user', u, '...') for u in viewers[T]), none, none))]
                                     for T, _ in rev['answer_digests']]
    assert {u: d for u, (_, d) in lk.items()} == {
        u: bench.cover_digest((frozenset(('ticket', T, 'can_view') for T in v), none, none)) for u, v in visible.items()}

    rev_g, lk_g = run(g, 'graph.jsonl')
    assert (rev_g['answer_digests'], rev_g['answer_sha'], lk_g) == (rev['answer_digests'], rev['answer_sha'], lk)
    with monkeypatch.context() as m:
        _swap_one_id(m, 'user')
        rev_x, _ = run(g, 'swap-user.jsonl')
    moved = {T for (T, a), (_, b) in zip(rev['answer_digests'], rev_x['answer_digests'], strict=True) if a != b}
    assert moved == {T for T, v in viewers.items() if v}
    assert rev_x['answer_sha'] != rev['answer_sha']
    with monkeypatch.context() as m:
        _swap_one_id(m, 'ticket')
        _, lk_x = run(g, 'swap-ticket.jsonl')
    assert {u: n for u, (n, _) in lk_x.items()} == {u: n for u, (n, _) in lk.items()}
    assert {u for u in lk if lk[u][1] != lk_x[u][1]} == {u for u, v in visible.items() if v}


def test_every_element_of_an_answer_and_every_ticket_moves_the_recorded_digests(tmp_path):
    """No answer in the team world has a marker or an exclusion, and none differs from another in one
    element only, so the constructed answers here do: three concrete keys, two marker shapes, two
    exclusions, then every variant with ONE element removed, ONE field of one element changed, or one
    element added. All have different digests, from ``cover_digest`` itself, in the reverse record and in
    the lookup record. The reverse ``answer_sha`` moves in the same way when any ONE ticket is dropped,
    or its name or answer changed. The literal digest pins that it does not depend on the process
    (string hashing is salted per process, so an unsorted digest differs between runs).

    Sabotage (2026-12-23), each alone, rc=1, restored:
    * the reverse record drops each answer's first sorted element: ``AssertionError: reverse record``,
      ``Left contains 14 more items, first extra item: "0-('user', 'a', '...')"``;
    * ``cover_digest`` drops the last element of every part: ``Left contains 15 more items, first extra
      item: "0-('user', 'b', '...')"``; of the whole answer: ``["2-('bot', '...)[2]", 'base'] == []``;
    * it ignores markers: ``Left contains 8 more items, first extra item: '1+'``; exclusions: ``10 more
      items, first extra item: '2+'``; does not sort: ``assert 'c803efb08a2d084e' == 'beec99f83cb25c42'``;
    * ``answer_sha`` over ``digests[:-1]``: ``AssertionError: answer_sha over tickets``, ``assert ['all',
      'chan... 2', 'drop 3'] == []``; over ``digests[1:]``: ``['all', 'chan...enamed first'] == []``; without
      the ticket names: ``['all', 'renamed first'] == []``."""
    from types import SimpleNamespace
    base = (frozenset({('user', 'a', '...'), ('user', 'b', '...'), ('user', 'c', '...')}),
            frozenset({('bot', '...'), ('group', 'member')}),
            frozenset({('bot', 'x', '...'), ('group', 'g', 'member')}))
    covers = {'base': base}
    for i, part in enumerate(base):
        def put(name, new, i=i):
            covers[name] = (*base[:i], frozenset(new), *base[i + 1:])
        put(f'{i}+', part | {('new',) * len(next(iter(part)))})
        for e in sorted(part):
            put(f'{i}-{e}', part - {e})
            for k in range(len(e)):
                put(f'{i}~{e}[{k}]', (part - {e}) | {(*e[:k], e[k] + 'z', *e[k + 1:])})
    assert len(covers) == len(set(covers.values())) == 1 + 3 + 7 + (9 + 4 + 6)

    class Be:                                    # SetEngine shape; an "answer" is the name of a cover
        def lookup(self, _p, _t, name):
            c = covers[name]
            return SimpleNamespace(node_ids=c[0], markers=[(*m, 'v') for m in c[1]], excl=c[2])

        def lookup_reverse(self, _rel, _t, name):
            return self.lookup(None, None, name)

        def filter_result(self, res, t, p):
            return res

        def result_keys(self, res):
            return res.node_ids

        def excluded_keys(self, res):
            return res.excl
    prof = SimpleNamespace(world='jira', profile='team')
    knobs = SimpleNamespace(reverse_box=1e9, lookup_box=1e9, call_cap=900.0)

    def shared(digests):
        """Names of covers whose digest another cover also has."""
        d = list(digests.values())
        return sorted(k for k, v in digests.items() if d.count(v) > 1)

    def reverse(names):
        out = tmp_path / 'r.jsonl'
        out.unlink(missing_ok=True)
        bench.phase_reverse(Be(), [('ordinary', ('can_view', 'ticket', n)) for n in names], prof,
                            bench.Log(out, dict(id='t')), _Wd(), knobs)
        return _records(out)[0]
    direct = {n: bench.cover_digest(c) for n, c in covers.items()}
    assert shared(direct) == []
    assert direct['base'] == 'beec99f83cb25c42'
    assert shared(dict(reverse(covers)['answer_digests'])) == [], 'reverse record'
    out = tmp_path / 'l.jsonl'
    bench.phase_lookups(Be(), [('typical', n) for n in covers], prof, bench.Log(out, dict(id='t')), _Wd(), knobs)
    assert shared({r['user']: r['answer_sha'] for r in _records(out) if r['phase'] == 'lookup'}) == [], 'lookup record'

    names = list(covers)[:4]
    covers['twin'] = base                        # another ticket name, the same answer
    runs = {'all': names, 'renamed first': ['twin', *names[1:]]}
    for i in range(len(names)):
        runs[f'drop {i}'] = names[:i] + names[i + 1:]
        runs[f'change {i}'] = [*names[:i], list(covers)[5 + i], *names[i + 1:]]
    assert shared({k: reverse(v)['answer_sha'] for k, v in runs.items()}) == [], 'answer_sha over tickets'


def test_reverse_times_filter_result_and_judges_dec42_on_the_sum(tmp_path):
    """The reverse twin of the lookup test below: ``filter_result`` takes 0.55 s, the reverse call
    nothing. ``filter_stats`` and ``total_stats`` carry the filter time, ``stats`` and ``p50_ms`` stay the
    reverse call alone, and both DEC-42 verdicts are of the sum ('slow'; the call alone is 'target'). The
    0.3 s ``--reverse-box`` counts the filter time too, so the second ticket is not run.

    Sabotage (2026-12-23), each alone, rc=1, restored:
    * ``ft = 0``: ``AssertionError: (0.0017, 0.0, 0.0017)``, ``assert (0.0017 < 100 and 0.0 >= 540)``;
    * ``dec42_p50`` on the reverse call alone: ``('target', 'slow') == ('slow', 'slow')``;
    * ``dec42_max`` on the reverse call alone: ``('slow', 'target') == ('slow', 'slow')``;
    * ``spent`` counting the reverse call alone (the time box ignores the filter): ``AssertionError: the time
      box ignored filter_result``, ``assert (2, True) == (1, False)``."""
    import time as _t
    from types import SimpleNamespace

    class Be:                                    # the SetEngine shape ``result_cover`` reads
        def lookup_reverse(self, *a):
            return SimpleNamespace(node_ids={1, 2}, markers=[])

        def filter_result(self, res, t, p):
            _t.sleep(0.55)
            return res

        def result_keys(self, res):
            return {('user', f'u{i}', '...') for i in res.node_ids}

        def excluded_keys(self, res):
            return set()
    out = tmp_path / 'r.jsonl'
    bench.phase_reverse(Be(), [('ordinary', ('can_view', 'ticket', T)) for T in ('T1', 'T2')], SimpleNamespace(profile='team'),
                        bench.Log(out, dict(id='t')), _Wd(), SimpleNamespace(reverse_box=0.3, call_cap=900.0))
    rec = [r for r in _records(out) if r['phase'] == 'reverse'][0]
    assert (rec['n'], rec['completed']) == (1, False), 'the time box ignored filter_result'
    lab = rec['by_label']['ordinary']
    call, filt, total = (rec[k]['p50_us'] / 1000 for k in ('stats', 'filter_stats', 'total_stats'))
    assert call < 100 and filt >= 540 and total >= 540, (call, filt, total)
    assert lab['p50_ms'] < 100 and lab['total_p50_ms'] >= 540 and lab['max_ms'] >= 540, lab
    assert bench.dec42(call / 1000, 2) == 'target' and (lab['dec42_p50'], lab['dec42_max']) == ('slow', 'slow')


def test_lookup_dec42_is_judged_on_lookup_plus_filter_result_and_both_times_are_recorded(tmp_path, monkeypatch):
    """A real caller (``Store.lookup``) pays ``filter_result`` too, so ``phase_lookups`` times it beside
    the lookup (``filter_seconds``), records ``total_seconds`` and judges DEC-42 on the sum. Here the
    lookup is instant and ``filter_result`` takes 0.55 s for 5 visible tickets: lookup alone is 'target',
    the sum is 'slow'.

    Sabotage (2026-12-23): ``rec['dec42'] = dec42(dt, n_obj)`` (the old, lookup-only judgement). Observed:
    ``assert ('target' == 'target' and 'target' == 'slow')`` on the record's ``dec42`` (``-k dec42_is_judged -x``, rc=1); restored."""
    import time as _t
    from types import SimpleNamespace
    monkeypatch.setattr(bench, 'result_cover', lambda be, res: (set(), set(), set()))

    class Res:
        def __init__(self, n):
            self.node_ids, self.markers = set(range(n)), []

    class Be:
        def lookup(self, *a):
            return Res(5)

        def filter_result(self, res, t, p):
            _t.sleep(0.55)
            return Res(5)
    out = tmp_path / 'l.jsonl'
    bench.phase_lookups(Be(), [('typical', 'u1')], SimpleNamespace(world='jira', profile='team'),
                        bench.Log(out, dict(id='t')), _Wd(), SimpleNamespace(lookup_box=1e9, call_cap=900.0))
    recs = _records(out)
    rec = [r for r in recs if r['phase'] == 'lookup'][0]
    assert rec['seconds'] < 0.1 and rec['filter_seconds'] >= 0.55 and rec['total_seconds'] >= 0.55
    assert bench.dec42(rec['seconds'], rec['visible']) == 'target' and rec['dec42'] == 'slow'
    summ = [r for r in recs if r['phase'] == 'lookup_summary'][0]
    assert summ['total_max_s'] >= 0.55 and summ['dec42_counts']['slow'] == 1


def test_db_mb_is_a_number_for_postgres_too(tmp_path):
    """PostgreSQL's ``sum(pg_total_relation_size)`` arrives as a ``Decimal``; ``round(Decimal, 1)`` stayed
    a Decimal and ``json.dumps(default=str)`` wrote ``"0.7"``, a string. ``Target.size_mb`` now returns a
    float. A fake engine hands back a Decimal, as psycopg2 does.

    Sabotage (2026-12-23): ``float(n)`` removed in ``size_mb``. Observed: ``assert isinstance(Decimal('0.7'), float)`` is False (``-k db_mb -x``, rc=1); restored."""
    from decimal import Decimal

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a, **k):
            return self

        def scalar_one(self):
            return Decimal(734003)           # about 0.7 MB

    class Eng:
        def connect(self):
            return Conn()
    tgt = bench.Target('pg', tmp_path, dsn='x')
    tgt.schema_name = 'tk325_1'
    mb = tgt.size_mb(Eng())
    assert isinstance(mb, float) and mb == 0.7
    assert json.loads(json.dumps(dict(db_mb=mb), default=str))['db_mb'] == 0.7


def test_db_mb_on_postgres_counts_each_index_once(tmp_path):
    """``pg_total_relation_size`` of a table already includes its indexes; ``Target.size_mb`` also summed
    the index relations, so ``db_mb`` was too big by the size of every index. The REAL query runs here
    against a two-table catalog held in SQLite, with ``pg_total_relation_size`` defined as PostgreSQL
    defines it. The twin on a real server is
    ``tests/test_postgres_ha.py::test_tk325_bench_db_mb_equals_the_servers_own_total``.

    Sabotage (2026-12-23), the old ``relkind in ('r', 'i')`` put back, rc=1, restored:
    ``assert 13.0 == 9.0``, ``where 13.0 = size_mb(Engine(sqlite:///%3Amemory%3A))``."""
    from sqlalchemy import event
    mb = 1048576
    # oid -> (schema oid, relkind, own bytes, table it indexes)
    rels = {1: (10, 'r', 4 * mb, None), 2: (10, 'i', 2 * mb, 1), 3: (10, 'i', mb, 1), 4: (10, 'r', mb, None),
            5: (10, 'i', mb, 4), 6: (99, 'r', 64 * mb, None)}        # 6: another schema, never counted
    eng = create_engine('sqlite:///:memory:')

    @event.listens_for(eng, 'connect')
    def _fn(dbapi, _rec):
        dbapi.create_function('pg_total_relation_size', 1,
                              lambda oid: rels[oid][2] + sum(r[2] for r in rels.values() if r[3] == oid))
    with eng.begin() as c:
        c.exec_driver_sql('create table pg_namespace (oid integer, nspname text)')
        c.exec_driver_sql('create table pg_class (oid integer, relnamespace integer, relkind text)')
        c.exec_driver_sql("insert into pg_namespace values (10, 'tk325_1'), (99, 'public')")
        for oid, (ns, kind, _own, _of) in rels.items():
            c.exec_driver_sql('insert into pg_class values (?, ?, ?)', (oid, ns, kind))
    tgt = bench.Target('pg', tmp_path, dsn='x')
    tgt.schema_name = 'tk325_1'
    assert tgt.size_mb(eng) == 9.0           # 4 + 2 + 1 + 1 + 1


def test_reads_and_writes_run_as_separate_passes_and_a_dead_write_column_leaves_the_reads(tmp_path, monkeypatch):
    """``--pass reads`` does checks, lookups and reverse lookups and no writes; ``--pass writes`` builds and
    does only the writes; the matrix runs each as its own cell and its own column, so a write op killed
    by its watchdog (rc 3, 'wall') ends only the WRITES column: the larger scales still run their reads.
    The matrix is driven with a fake ``subprocess.run`` (no children); the two bench passes are real.

    Sabotage (2026-12-23): the matrix's dead-column key ``(db, be, ps)`` became ``(db, be)`` (the old
    column, both places). Observed: ``assert 'ok' == 'cell_skipped'`` (the f=0.1 writes cell ran after the f=0.02 write wall); dropping the ``--pass reads`` guard on the write phase put ``write`` among the phases of the reads cell, and dropping the ``--pass writes`` guard put ``checks`` and ``lookup`` among the phases of the writes cell, each failing the phase-set assertion (``-k separate_passes -x``, rc=1); restored."""
    from benchmarks import atlassian_team_matrix as tm
    monkeypatch.chdir(tmp_path)
    for ps, want_in, want_out in (('reads', {'checks', 'lookup', 'reverse'}, {'write'}),
                                  ('writes', {'write'}, {'checks', 'lookup', 'reverse'})):
        monkeypatch.setattr(sys, 'argv', ['x', '--world', 'jira', '--profile', 'team', '--scale', '0.02', '--backend', 'set',
                                          '--issue-mult', '0.005', '--checks', '700', '--write-reps', '2', '--pass', ps,
                                          '--out', f'o/{ps}.jsonl', '--dbdir', 'db'])
        assert bench.main() == 0
        phases = {r['phase'] for r in _records(tmp_path / 'o' / f'{ps}.jsonl')}
        assert want_in <= phases and not (want_out & phases), (ps, phases)

    out = tmp_path / 'm.jsonl'

    class R:
        def __init__(self, rc):
            self.returncode = rc

    def fake_run(cmd, **k):
        ps = cmd[cmd.index('--pass') + 1]
        scale = cmd[cmd.index('--scale') + 1]
        rc = 3 if (ps == 'writes' and scale == '0.02') else 0
        if rc == 0:
            with out.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(dict(phase='done', rc=0)) + '\n')
        return R(rc)
    monkeypatch.setattr(tm.subprocess, 'run', fake_run)
    monkeypatch.setattr(sys, 'argv', ['x', '--scales', '0.02,0.1,0.3', '--backends', 'set', '--out', str(out), '--dbdir', 'db'])
    assert tm.main() == 0
    recs = [r for r in _records(out) if r['phase'] in ('cell_exit', 'cell_skipped')]
    got = {(r['key'].split('/')[2], r['key'].rsplit('/', 1)[1]): r.get('outcome', r['phase']) for r in recs}
    assert got[('f=0.02', 'writes')] == 'wall'
    assert got[('f=0.1', 'writes')] == got[('f=0.3', 'writes')] == 'cell_skipped'
    assert [got[(f'f={s}', 'reads')] for s in (0.02, 0.1, 0.3)] == ['ok', 'ok', 'ok']
