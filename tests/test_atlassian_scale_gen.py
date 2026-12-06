"""Pins for the TK-314 scale-benchmark generator (benchmarks/atlassian_scale_gen.py).

The benchmark's numbers are only as honest as its generated worlds, so the generator is
gated: it is deterministic, scales items (not users), emits only admission-valid and
duplicate-free tuples, builds a non-degenerate check mix, and the two backends and the
independent oracle agree on a slice of it. Plan: docs/tk314-scale-benchmark-2026-12-06.md.

Sabotage (2026-12-06, session 2026-12-05c): see the docstrings of ``test_sabotage_*`` for
the literal observed outputs.
"""

import pytest
from sqlmodel import Session, SQLModel, create_engine

from benchmarks import atlassian_scale_gen as gen
from tests.oracle import Oracle, OracleTuple
from zanzibar.setengine import RoaringSets, SetEngine

JIRA_F, CONF_F, USERS = 0.0003, 0.001, 60


def _mk(world, f=None, **kw):
    kw.setdefault('n_users', USERS)
    return gen.make_world(world, JIRA_F if f is None and world == 'jira' else (CONF_F if f is None else f), **kw)


def _set_engine(world, tuples):
    eng = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(eng)
    se = SetEngine(Session(eng), 'sb', gen.schema_text(world), object_wildcard_shapes=frozenset(), ops=RoaringSets)
    for t in tuples:
        se.add_tuple(*t)           # raises AdmissionRejected on an invalid tuple
    se.session.commit()
    return se


@pytest.mark.parametrize('world', ['jira', 'confluence'])
def test_same_seed_same_tuples_different_seed_differs(world):
    a = gen.tuples_sha(_mk(world))
    assert a == gen.tuples_sha(_mk(world))
    assert a[0] != gen.tuples_sha(_mk(world, seed=7))[0]
    assert a[0] != gen.tuples_sha(_mk(world, profile='scoped'))[0] or world == 'confluence'


@pytest.mark.parametrize('world', ['jira', 'confluence'])
def test_items_scale_with_f_users_do_not(world):
    lo, hi = _mk(world, f=0.0004), _mk(world, f=0.0008)
    n_lo, n_hi = len(list(gen.generate(lo))), len(list(gen.generate(hi)))
    key = 'issues' if world == 'jira' else 'pages'
    assert hi.counts[key] > 1.8 * lo.counts[key] - 40          # spines add a constant to pages
    assert n_hi > 1.3 * n_lo                                # fixed directory/scheme overhead
    assert lo.counts['users'] == hi.counts['users'] == USERS


@pytest.mark.parametrize('world', ['jira', 'confluence'])
@pytest.mark.parametrize('depth', [0, 3])
def test_tuples_unique_and_admission_valid_on_the_set_engine(world, depth):
    w = _mk(world, group_depth=depth)
    ts = list(gen.generate(w))
    assert len(ts) == len(set(ts)), 'the generator emitted a duplicate tuple'
    _set_engine(world, ts)         # every add_tuple admission-validates


@pytest.mark.parametrize('world', ['jira', 'confluence'])
def test_check_mix_is_stratified_and_not_degenerate(world):
    w = _mk(world, n_users=1000)      # security levels only bite with a realistic user count
    ts = list(gen.generate(w))
    se = _set_engine(world, ts)
    qs = (gen.jira_queries if world == 'jira' else gen.confluence_queries)(w, n_checks=800)['checks']
    real = [(c, q) for c, q in qs if c != 'ghost']
    ans = [bool(se.check(*q)) for _, q in real]
    frac = sum(ans) / len(ans)
    assert 0.15 <= frac <= 0.85, frac
    classes = {c for c, _ in real}
    assert len(classes) == 5
    for c in classes:
        assert sum(1 for cc, _ in real if cc == c) >= 100
    # a class with real reach must be neither all-true nor all-false (fix round 1, F5d)
    for c in classes:
        tr = sum(bool(se.check(*q)) for cc, q in real if cc == c) / sum(1 for cc, _ in real if cc == c)
        # space_member (a space role is NOT enough on a restricted page: every restricted
        # ancestor's list must also hold the user) is legitimately about all-deny
        assert 0.0 < tr < 1.0 or c in ('reporter', 'unrestricted_member', 'space_member'), (c, tr)
    assert not any(se.check(*q) for c, q in qs if c == 'ghost')
    # the restriction-shaped class must really exclude people (jira: a security level blocks a
    # random user; confluence: a space role holder is not on the page's list)
    blocking = 'level' if world == 'jira' else 'space_member'
    cls = [bool(se.check(*q)) for c, q in real if c == blocking]
    assert sum(cls) / len(cls) <= 0.7, (blocking, sum(cls) / len(cls))


def test_set_engine_graph_index_and_oracle_agree_on_a_small_jira_slice():
    from benchmarks._harness import build_graph
    w = _mk('jira', f=0.00001, n_users=20)
    ts = list(gen.generate(w))
    se = _set_engine('jira', ts)
    g, _ = build_graph(gen.schema_text('jira'), frozenset(), ts)
    orc = Oracle(gen.schema_text('jira'), [OracleTuple(*t) for t in ts])
    qs = [q for c, q in gen.jira_queries(w, n_checks=60)['checks']]
    for q in qs:
        o = orc.check(*q)
        assert bool(se.check(*q)) == o == bool(g.check(*q)), q


def test_sabotage_dropping_view_open_markers_lowers_the_true_fraction():
    """Generator control (plan section 4.4). Sabotage: ``sabotage_drop_view_open=0.5``
    removes the view_open markers from half of the unrestricted pages. Observed
    2026-12-06 (n_users=60, f=0.001, seed default): the marker count drops and the true
    fraction of the 800-query mix falls strictly, so the mix measures the markers."""
    def run(drop):
        w = _mk('confluence', sabotage_drop_view_open=drop)
        ts = list(gen.generate(w))
        markers = sum(1 for t in ts if t[3] == 'view_open' and t[4] == 'page')
        se = _set_engine('confluence', ts)
        qs = [q for c, q in gen.confluence_queries(w, n_checks=800)['checks'] if c != 'ghost']
        return markers, sum(bool(se.check(*q)) for q in qs) / len(qs)
    m0, f0 = run(0.0)
    m1, f1 = run(0.5)
    assert m1 < m0 and f1 < f0, (m0, f0, m1, f1)


# ---------------------------------------------------------------------------
# Emitted grants vs the Index that labels the query classes (fix round 1, F2)
# ---------------------------------------------------------------------------

def test_jira_reporter_tuples_match_the_index_labels():
    """Pin: every emitted ``reporter`` tuple names ``ix.users[ix.t_reporter[t]]``, the user
    the ``reporter`` / ``level_reporter`` classes are built from. Without it a generator that
    grants the wrong person leaves every other pin green (verifier, 2026-12-06).

    Sabotage A (2026-12-06, session 2026-12-05c): in ``_jira`` the reporter tuple was emitted
    for ``users[(rep + 1) % n_users]`` while ``t_reporter`` kept ``rep``. Before this pin
    that run was rc=0, all green (reporter class 0.981 -> 0.969, level_reporter 0.512 ->
    0.306). With this pin: rc=1, ``AssertionError: 300 reporter tuples disagree with the Index, e.g.
    ['T0', 'T1', 'T2']`` (observed 2026-12-06; generator restored, byte-identical, green)."""
    w = _mk('jira')
    emitted = {t[5]: t[2] for t in gen.generate(w) if t[3] == 'reporter' and t[4] == 'ticket'}
    ix = w.index
    assert len(emitted) == ix.n_issues
    bad = [T for T, u in emitted.items() if u != ix.users[ix.t_reporter[int(T[1:])]]]
    assert not bad, f'{len(bad)} reporter tuples disagree with the Index, e.g. {bad[:3]}'


def test_confluence_restricted_viewer_tuples_match_the_index_lists():
    """Pin: the ``restricted_viewer`` tuples emitted for each page are exactly ``ix.p_list``
    (users as ``('...', 'user', u)``, groups as ``('member', 'group', g)``), and a page
    restricted in the Index carries no ``view_open`` marker. The ``listed`` and
    ``intersection`` classes are built from ``p_list``.

    Sabotage B (2026-12-06): ``restricted_viewer`` user tuples named the next user in the
    directory while ``p_list`` kept the original. Before this pin: rc=0, all green (listed
    class 0.219 -> 0.05). With this pin: rc=1, ``AssertionError: assert {'PG0': {('gr... 'u59')}, ...} == {'PG0': {('gr...
    'u58')}, ...}`` with differing items such as ``{'PG36': {('user', 'u51')}} !=
    {'PG36': {('user', 'u50')}}`` (observed 2026-12-06; restored and green)."""
    w = _mk('confluence')
    got: dict = {}
    open_pages = set()
    for t in gen.generate(w):
        if t[3] == 'restricted_viewer' and t[4] == 'page':
            got.setdefault(t[5], set()).add(('user', t[2]) if t[1] == 'user' else ('group', t[2]))
        elif t[3] == 'view_open' and t[4] == 'page':
            open_pages.add(t[5])
    ix = w.index
    want = {f'PG{p}': set(v) for p, v in ix.p_list.items()}
    assert got == want
    assert not (open_pages & set(got)), 'a restricted page also carries a view_open marker'


def _conf_lists(ts):
    """page -> set of users named on its restricted_viewer or restricted_editor tuples (the
    two ``view_listed`` arms), read from the emitted tuples, not from the Index."""
    named: dict = {}
    for t in ts:
        if t[4] == 'page' and t[3] in ('restricted_viewer', 'restricted_editor'):
            named.setdefault(t[5], []).append(t)
    return named


def test_confluence_space_admin_follows_every_restricted_ancestor():
    """Semantics (docs/tk311-atlassian-semantics-2026-12-05.md row C8; ``confluence.fga``
    ``page.can_view = ((can_view from parent or can_view_pages from space) and view_ok) or ...``):
    a space admin on a restricted page needs the page's list AND every restricted ancestor's list
    (viewer or editor arm). Answers are read from the set engine and the emitted tuples, not from
    the Index's labels: listed on the page and on every restricted ancestor => True; excluded by
    some restricted ancestor (and not named as an editor there either) => False, the V2-2 converse.

    Sabotage (2026-12-06, fix round 2): emitting the ``space`` tuple on every page (the V2-1
    bug) made the converse go red, ``AssertionError: ('u45', 'PG148', 'PG19')``-shaped (observed;
    see the commit message for the literal line)."""
    w = _mk('confluence')
    ts = list(gen.generate(w))
    se = _set_engine('confluence', ts)
    ix = w.index
    named = _conf_lists(ts)
    pos = neg = 0
    for p, lst in ix.p_list.items():
        for a in ix.space_admins[ix.p_space[p]]:
            if ('user', a) not in lst:
                continue
            chain, q = [], p
            while q >= 0:
                if q in ix.p_list:
                    chain.append(q)
                q = ix.p_parent[q]
            excluder = None
            for q in chain:
                direct = {t[2] for t in named[f'PG{q}'] if t[1] == 'user'}
                grp = {u for t in named[f'PG{q}'] if t[1] == 'group' for u in ix.group_users[t[2]]}
                if a not in direct and a not in grp:
                    excluder = q
                    break
            got = bool(se.check('...', 'user', a, 'can_view', 'page', f'PG{p}'))
            if excluder is None:
                assert got, (a, f'PG{p}')
                pos += 1
            else:
                assert not got, (a, f'PG{p}', f'PG{excluder}')
                neg += 1
    assert pos >= 5 and neg >= 3, (pos, neg)


def test_confluence_space_tuple_only_on_root_pages():
    """Pin (V2-1): ``space`` is emitted on ROOT pages only, as ``tests/atlassian_worlds.py``
    does; ``home_space`` is on every page. A ``space`` tuple on a non-root page lets a space
    role holder skip every ancestor's view restriction. Sabotage (fix round 2): emitting
    ``space`` on every page is red here (the count of non-root pages with a space tuple)."""
    w = _mk('confluence')
    ts = list(gen.generate(w))
    ix = w.index
    sp = {t[5]: t[2] for t in ts if t[3] == 'space' and t[4] == 'page'}
    home = {t[5]: t[2] for t in ts if t[3] == 'home_space' and t[4] == 'page'}
    roots = {f'PG{p}' for p in range(ix.n_pages) if ix.p_parent[p] < 0}
    assert set(sp) == roots, f'{len(set(sp) - roots)} non-root pages carry a space tuple'
    assert len(home) == ix.n_pages


@pytest.mark.parametrize('depth', [0, 3])
def test_every_index_field_a_query_class_reads_matches_the_emitted_tuples(depth):
    """Generic emitted-vs-Index cross-check (V2-3): every Index field the query builders read
    (t_project, t_reporter, t_level, proj_role_groups, p_parent, p_space, space roles, group
    membership closure) equals what the emitted tuples say. Sabotage (fix round 2): each of
    t_level (ticket's security_level tuple names the next level), t_project, p_parent, p_space,
    space_groups and group_users was perturbed in the emitter alone; each is red here."""
    wj = _mk('jira', group_depth=depth)
    tj = list(gen.generate(wj))
    ij = wj.index
    proj = {t[5]: t[2] for t in tj if t[3] == 'project' and t[4] == 'ticket'}
    assert proj == {f'T{t}': f'P{ij.t_project[t]}' for t in range(ij.n_issues)}
    lvl = {t[5]: t[2] for t in tj if t[3] == 'security_level' and t[4] == 'ticket'}
    assert lvl == {f'T{t}': f'L{v}' for t, v in ij.t_level.items()}
    rg: dict = {}
    for t in tj:
        if t[4] == 'project' and t[3] in ('role_administrators', 'role_developers', 'role_users') and t[1] == 'group':
            rg.setdefault(t[5], []).append(t[2])
    assert {k: sorted(v) for k, v in rg.items()} == \
        {f'P{p}': sorted(g) for p, g in enumerate(ij.proj_role_groups) if g}
    _check_groups(tj, ij)

    wc = _mk('confluence', group_depth=depth)
    tc = list(gen.generate(wc))
    ic = wc.index
    par = {t[5]: t[2] for t in tc if t[3] == 'parent' and t[4] == 'page'}
    assert par == {f'PG{p}': f'PG{ic.p_parent[p]}' for p in range(ic.n_pages) if ic.p_parent[p] >= 0}
    home = {t[5]: t[2] for t in tc if t[3] == 'home_space' and t[4] == 'page'}
    assert home == {f'PG{p}': f'SP{ic.p_space[p]}' for p in range(ic.n_pages)}
    cg: dict = {}
    ad: dict = {}
    op = set()
    for t in tc:
        if t[4] == 'space' and t[3] == 'perm_add_page' and t[1] == 'group':
            cg.setdefault(t[5], []).append(t[2])
        elif t[4] == 'space' and t[3] == 'perm_admin':
            ad.setdefault(t[5], []).append(t[2])
        elif t[4] == 'space' and t[3] == 'perm_view' and t[1] == 'organization':
            op.add(t[5])
    assert {k: sorted(v) for k, v in cg.items()} == {f'SP{s}': sorted(g) for s, g in enumerate(ic.space_groups)}
    assert {k: sorted(v) for k, v in ad.items()} == {f'SP{s}': sorted(a) for s, a in enumerate(ic.space_admins)}
    assert op == {f'SP{s}' for s, o in enumerate(ic.space_open) if o}
    _check_groups(tc, ic)


def _check_groups(ts, ix):
    """group_users[top] == the users that reach ``top`` through the emitted member tuples."""
    direct: dict = {}
    sub: dict = {}
    for t in ts:
        if t[3] == 'member' and t[4] == 'group':
            (direct if t[1] == 'user' else sub).setdefault(t[5], []).append(t[2])

    def users_of(g):
        out = set(direct.get(g, ()))
        for c in sub.get(g, ()):
            out |= users_of(c)
        return out
    for g in ix.groups:
        assert users_of(g) == set(ix.group_users[g]), g
