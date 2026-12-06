"""Seeded generator of Atlassian-tenant-shaped worlds for the TK-314 scale benchmark.

Plan: docs/tk314-scale-benchmark-2026-12-06.md section 1. Built for the two fixtures
``tests/fga_schemas/jira.fga`` and ``tests/fga_schemas/confluence.fga`` (read from disk by
``schema_text``, never copied).

A world is a PURE FUNCTION of ``(world, f, seed, profile, group_depth, ...)``: randomness
comes only from a local ``random.Random(seed)``, never the global RNG. ``generate`` is a
Python generator of raw septuples ``(subject_predicate, subject_type, subject_name,
relation, object_type, object_name)`` (the shape ``benchmarks/scale_bench.py`` uses) and
fills ``World.index`` as a side effect, so a 4.8M-tuple world is streamed, never held
(consume it ONCE, to the end, then read ``world.index``).

Users stay at ``n_users`` (default 1,000) at every scale ``f``: items scale, people do not.

Groups: ``group_depth == 0`` is the FLAT, Cloud-shaped directory (60 groups). A positive
``group_depth`` builds NESTED groups (``group#member`` inside ``group``), a DATA CENTER
feature (Cloud groups are flat; ASK-14 is open): 12 top groups, fan-out 3 per level (2 when
depth > 3, so the leaf count stays under the user count), users only in leaves.
"""

from __future__ import annotations

import hashlib
import random
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

SCHEMA_DIR = Path(__file__).resolve().parent.parent / 'tests' / 'fga_schemas'

Raw = tuple  # (subject_predicate, subject_type, subject_name, relation, object_type, object_name)


def schema_text(world: str) -> str:
    return (SCHEMA_DIR / f'{world}.fga').read_text()


@dataclass
class World:
    world: str
    f: float
    seed: int
    profile: str
    group_depth: int
    n_users: int
    counts: dict = field(default_factory=dict)
    index: 'Index | None' = None
    knobs: dict = field(default_factory=dict)


@dataclass
class Index:
    """What the query builders need, built by the generator (queries are built by
    construction from this, not by sampling tuples blindly)."""
    users: list
    groups: list                      # assignable (top) groups
    group_users: dict                 # assignable group -> users reached (transitive)
    user_groups: dict                 # user -> set of assignable groups reached
    leaf_groups: list = None          # groups users sit in directly (== groups when flat)
    # jira
    t_project: array = None
    t_reporter: array = None
    t_level: dict = None              # ticket -> level number
    proj_role_groups: list = None     # project -> [group,...] (all roles)
    n_projects: int = 0
    n_issues: int = 0
    # confluence
    p_parent: array = None            # page -> parent page or -1
    p_depth: array = None             # root = 1
    p_space: array = None
    p_list: dict = None               # restricted page -> [(kind, name)] viewer list
    p_spine: set = None               # pages on a deep spine
    n_pages: int = 0
    n_spaces: int = 0
    space_admins: list = None
    space_groups: list = None
    space_open: list = None           # space -> perm_view open to org


def _zipf_weights(n: int, s: float) -> list:
    return [1.0 / ((k + 1) ** s) for k in range(n)]


def _cum(ws: list) -> list:
    out, t = [], 0.0
    for w in ws:
        t += w
        out.append(t)
    return out


# ---------------------------------------------------------------------------
# Directory (users, flat or nested groups)
# ---------------------------------------------------------------------------

def _directory(r: random.Random, n_users: int, depth: int, n_flat: int = 60):
    users = [f'u{i}' for i in range(n_users)]
    n_grouped = max(1, int(n_users * 0.95))      # the last 5% belong to no group
    grouped = users[:n_grouped]
    tuples: list = []
    group_users: dict = {}
    if depth <= 0:
        ws = _zipf_weights(n_flat, 0.7)
        tot = sum(ws)
        target = 40.0 * n_flat
        for k in range(n_flat):
            size = max(3, min(len(grouped), int(round(ws[k] / tot * target))))
            mem = r.sample(grouped, size)
            g = f'g{k}'
            group_users[g] = mem
            for u in mem:
                tuples.append(('...', 'user', u, 'member', 'group', g))
        tops = [f'g{k}' for k in range(n_flat)]
        leaves_all = list(tops)
    else:
        n_top = 12
        fan = 3 if depth <= 3 else 2
        nxt = [n_top]
        tops = [f'g{k}' for k in range(n_top)]
        children: dict = {}
        leaves_of: dict = {}

        def build(name: str, level: int) -> list:
            if level == depth:
                leaves_of[name] = [name]
                return [name]
            leaves = []
            kids = []
            for _ in range(fan):
                kid = f'g{nxt[0]}'
                nxt[0] += 1
                kids.append(kid)
                tuples.append(('member', 'group', kid, 'member', 'group', name))
                leaves.extend(build(kid, level + 1))
            children[name] = kids
            leaves_of[name] = leaves
            return leaves

        for t in tops:
            build(t, 0)
        all_leaves = [l for t in tops for l in leaves_of[t]]
        leaves_all = all_leaves
        leaf_users: dict = {l: [] for l in all_leaves}
        for u in grouped:
            for l in r.sample(all_leaves, 1 if r.random() < 0.5 else 2):
                leaf_users[l].append(u)
                tuples.append(('...', 'user', u, 'member', 'group', l))
        for t in tops:
            seen: dict = {}
            for l in leaves_of[t]:
                for u in leaf_users[l]:
                    seen[u] = None
            group_users[t] = list(seen)
    user_groups: dict = {}
    for g, mem in group_users.items():
        for u in mem:
            user_groups.setdefault(u, set()).add(g)
    return users, tops, group_users, user_groups, tuples, leaves_all


# ---------------------------------------------------------------------------
# Jira
# ---------------------------------------------------------------------------

def _jira(w: World, r: random.Random) -> Iterator[Raw]:
    f, prof = w.f, w.profile
    n_users = w.n_users
    users, tops, group_users, user_groups, dtuples, leaves_all = _directory(r, n_users, w.group_depth)
    n_issues = max(5, int(round(1_000_000 * f)))
    n_proj = max(5, int(round(800 * f)))
    n_lv = max(3, int(round(150 * f ** 0.5)))
    n_scheme = 25
    for t in dtuples:
        yield t
    for u in users:
        yield ('...', 'user', u, 'member', 'organization', 'J')

    open_p = prof == 'open'
    for s in range(n_scheme):
        S = f'S{s}'
        # role / issue-role flags
        pflag = 0.85 if open_p else 0.9
        for rel in ('browse_to_administrators', 'browse_to_developers', 'browse_to_users', 'browse_to_lead'):
            if r.random() < pflag:
                yield ('...', 'user', '*', rel, 'permission_scheme', S)
        for rel in ('browse_to_reporter', 'browse_to_assignee'):
            if r.random() < (0.7 if open_p else 0.5):
                yield ('...', 'user', '*', rel, 'permission_scheme', S)
        for rel in ('edit_to_developers', 'edit_to_reporter', 'edit_to_assignee', 'create_to_developers'):
            if r.random() < 0.8:
                yield ('...', 'user', '*', rel, 'permission_scheme', S)
        if open_p and r.random() < 0.7:
            yield ('member', 'organization', 'J', 'browse_grant', 'permission_scheme', S)
        if open_p and r.random() < 0.1:
            yield ('...', 'user', '*', 'browse_public', 'permission_scheme', S)
            yield ('...', 'anonymous', '*', 'browse_public', 'permission_scheme', S)
        if (not open_p) and r.random() < 0.3:
            yield ('member', 'group', r.choice(tops), 'browse_grant', 'permission_scheme', S)
        if open_p and r.random() < 0.3:
            yield ('member', 'group', r.choice(tops), 'browse_grant', 'permission_scheme', S)
        if r.random() < 0.5:
            yield ('member', 'organization', 'J', 'edit_grant', 'permission_scheme', S)
        if r.random() < 0.5:
            yield ('member', 'organization', 'J', 'create_grant', 'permission_scheme', S)

    proj_role_groups: list = []
    for p in range(n_proj):
        P = f'P{p}'
        yield ('...', 'organization', 'J', 'organization', 'project', P)
        yield ('...', 'permission_scheme', f'S{r.randrange(n_scheme)}', 'scheme', 'project', P)
        yield ('...', 'user', r.choice(users), 'lead', 'project', P)
        pg: list = []
        for role in ('role_administrators', 'role_developers', 'role_users'):
            gs = r.sample(tops, min(len(tops), r.randint(1, 3)))
            pg.extend(gs)
            for g in gs:
                yield ('member', 'group', g, role, 'project', P)
            for u in r.sample(users, r.randint(0, 5)):
                yield ('...', 'user', u, role, 'project', P)
        proj_role_groups.append(pg)

    for l in range(n_lv):
        L = f'L{l}'
        lvm: dict = {}
        for _ in range(r.randint(1, 4)):
            if r.random() < 0.5:
                lvm[('...', 'user', r.choice(users))] = None
            else:
                lvm[('member', 'group', r.choice(tops))] = None
        for sp_, st_, sn_ in lvm:
            yield (sp_, st_, sn_, 'member', 'security_level', L)
        for rel in ('to_developers', 'to_reporter', 'to_assignee'):
            if r.random() < 0.5:
                yield ('...', 'user', '*', rel, 'security_level', L)

    ws = _cum(_zipf_weights(n_proj, 1.1))
    t_project = array('i', r.choices(range(n_proj), cum_weights=ws, k=n_issues))
    t_reporter = array('i')
    t_level: dict = {}
    rr, rrand = r.random, r.randrange
    parents = 0
    for t in range(n_issues):
        T = f'T{t}'
        yield ('...', 'project', f'P{t_project[t]}', 'project', 'ticket', T)
        rep = rrand(n_users)
        t_reporter.append(rep)
        yield ('...', 'user', users[rep], 'reporter', 'ticket', T)
        if rr() < 0.85:
            yield ('...', 'user', users[rrand(n_users)], 'assignee', 'ticket', T)
        if t > 0 and rr() < 0.12:
            parents += 1
            yield ('...', 'ticket', f'T{rrand(t)}', 'parent', 'ticket', T)
        if rr() < 0.03:
            lv = rrand(n_lv)
            t_level[t] = lv
            yield ('...', 'security_level', f'L{lv}', 'security_level', 'ticket', T)
            yield ('...', 'user', '*', 'has_level', 'ticket', T)
            yield ('...', 'anonymous', '*', 'has_level', 'ticket', T)

    w.counts.update(issues=n_issues, projects=n_proj, schemes=n_scheme, levels=n_lv,
                    leveled_issues=len(t_level), subtasks=parents, users=n_users)
    w.index = Index(users=users, groups=tops, leaf_groups=leaves_all, group_users=group_users, user_groups=user_groups,
                    t_project=t_project, t_reporter=t_reporter, t_level=t_level,
                    proj_role_groups=proj_role_groups, n_projects=n_proj, n_issues=n_issues)


# ---------------------------------------------------------------------------
# Confluence
# ---------------------------------------------------------------------------

def _confluence(w: World, r: random.Random) -> Iterator[Raw]:
    f = w.f
    n_users = w.n_users
    share = w.knobs.get('restricted_share', 0.5)
    overlap = w.knobs.get('overlap', 0.6)
    drop_open = w.knobs.get('sabotage_drop_view_open', 0.0)    # sabotage knob (plan 4.4)
    users, tops, group_users, user_groups, dtuples, leaves_all = _directory(r, n_users, w.group_depth)
    n_pages = max(20, int(round(600_000 * f)))
    n_sp = max(4, int(round(400 * f ** 0.5)))
    spine_len = 40
    n_spine = max(2, n_sp // 20)
    for t in dtuples:
        yield t
    O = 'org1'
    for u in users:
        yield ('...', 'user', u, 'member', 'organization', O)
    yield ('...', 'user', '*', 'anonymous_enabled', 'organization', O)
    yield ('...', 'anonymous', '*', 'anonymous_enabled', 'organization', O)
    yield ('...', 'anonymous', '*', 'anonymous_visitor', 'organization', O)

    space_admins, space_groups, space_open = [], [], []
    for s in range(n_sp):
        S = f'SP{s}'
        yield ('...', 'organization', O, 'organization', 'space', S)
        gs = r.sample(tops, min(len(tops), r.randint(1, 3)))
        for g in gs:
            # DC raw permissions (TK-323, D5/D6): a collaborator group holds View and Add page
            yield ('member', 'group', g, 'perm_view', 'space', S)
            yield ('member', 'group', g, 'perm_add_page', 'space', S)
        ads = r.sample(users, r.randint(1, 2))
        for u in ads:
            yield ('...', 'user', u, 'perm_view', 'space', S)
            yield ('...', 'user', u, 'perm_add_page', 'space', S)
            yield ('...', 'user', u, 'perm_admin', 'space', S)
        op = r.random() < 0.20
        if op:
            yield ('member', 'organization', O, 'perm_view', 'space', S)
        if r.random() < 0.02:
            yield ('...', 'user', '*', 'anonymous_open', 'space', S)
            yield ('...', 'anonymous', '*', 'anonymous_open', 'space', S)
        space_admins.append(ads)
        space_groups.append(gs)
        space_open.append(op)

    sp_w = _cum(_zipf_weights(n_sp, 1.0))
    page_space_pick = r.choices(range(n_sp), cum_weights=sp_w, k=n_pages)
    spine_spaces = set(range(0, n_sp, max(1, n_sp // n_spine)))
    spine_spaces = set(sorted(spine_spaces)[:n_spine]) or {0}
    while len(spine_spaces) < n_spine:
        spine_spaces.add(r.randrange(n_sp))

    p_parent = array('i')
    p_depth = array('i')
    p_space = array('i')
    p_list: dict = {}
    p_spine: set = set()
    space_pages: dict = {}
    restricted_n = 0
    leaf_cut = 14
    editors_n = 0

    def principal_list(parent_list):
        if parent_list is not None and r.random() < overlap:
            k = r.randint(1, len(parent_list))
            return r.sample(parent_list, k)
        out = []
        for _ in range(r.randint(1, 4)):
            if r.random() < 0.7:
                out.append(('user', r.choice(users)))
            else:
                out.append(('group', r.choice(tops)))
        return list(dict.fromkeys(out))

    def emit_page(i, sp, par, spine):
        nonlocal restricted_n, editors_n
        P = f'PG{i}'
        # `space` on ROOT pages only (as tests/atlassian_worlds.py does): confluence.fga's
        # can_view is ((can_view from parent or can_view_pages from space) and view_ok), so a
        # `space` tuple on a non-root page would let every space-role holder skip each
        # ancestor's view restriction (semantics row C8 expects DENY). home_space stays everywhere.
        if par < 0:
            yield ('...', 'space', f'SP{sp}', 'space', 'page', P)
        yield ('...', 'space', f'SP{sp}', 'home_space', 'page', P)
        if par >= 0:
            yield ('...', 'page', f'PG{par}', 'parent', 'page', P)
        par_restricted = par >= 0 and par in p_list
        pr = (0.75 if par_restricted else 0.25) if share == 0.5 else share
        restricted = spine or (r.random() < pr)
        edit_restricted = False
        if restricted:
            restricted_n += 1
            lst = principal_list(p_list.get(par) if par_restricted else None)
            p_list[i] = lst
            for kind, name in lst:
                if kind == 'user':
                    yield ('...', 'user', name, 'restricted_viewer', 'page', P)
                else:
                    yield ('member', 'group', name, 'restricted_viewer', 'page', P)
            if r.random() < 0.40:
                edit_restricted = True
                editors_n += 1
                yield ('...', 'user', r.choice(users), 'restricted_editor', 'page', P)
        else:
            if not (drop_open and r.random() < drop_open):
                yield ('...', 'user', '*', 'view_open', 'page', P)
                yield ('...', 'anonymous', '*', 'view_open', 'page', P)
        if not edit_restricted:
            yield ('...', 'user', '*', 'edit_open', 'page', P)
            yield ('...', 'anonymous', '*', 'edit_open', 'page', P)

    i = 0
    for sp in page_space_pick:
        pages = space_pages.setdefault(sp, [])
        if not pages or r.random() < 0.05:
            par = -1
        else:
            k = len(pages)
            # half uniform over the space's earlier pages (random recursive tree),
            # half among the last five (editing a recent branch): mean depth near 5
            par = pages[r.randrange(k)] if r.random() < 0.5 else pages[k - 1 - r.randrange(min(5, k))]
            while p_depth[par] >= leaf_cut:
                par = p_parent[par]
                if par < 0:
                    break
        d = 1 if par < 0 else p_depth[par] + 1
        p_parent.append(par)
        p_depth.append(d)
        p_space.append(sp)
        pages.append(i)
        yield from emit_page(i, sp, par, False)
        i += 1
    for sp in sorted(spine_spaces):
        par = -1
        for lvl in range(spine_len):
            p_parent.append(par)
            p_depth.append(lvl + 1)
            p_space.append(sp)
            p_spine.add(i)
            yield from emit_page(i, sp, par, True)
            par = i
            i += 1
    n_total_pages = i
    # blogposts: 5% extra, flat, unrestricted
    n_blog = n_total_pages // 20
    for b in range(n_blog):
        B = f'BL{b}'
        sp = r.randrange(n_sp)
        yield ('...', 'space', f'SP{sp}', 'space', 'blogpost', B)
        yield ('...', 'user', '*', 'view_open', 'blogpost', B)
        yield ('...', 'anonymous', '*', 'view_open', 'blogpost', B)
        yield ('...', 'user', '*', 'edit_open', 'blogpost', B)
        yield ('...', 'anonymous', '*', 'edit_open', 'blogpost', B)

    depth_hist = {'1-3': 0, '4-8': 0, '9-14': 0, '15-40': 0}
    for d in p_depth:
        depth_hist['1-3' if d <= 3 else '4-8' if d <= 8 else '9-14' if d <= 14 else '15-40'] += 1
    w.counts.update(pages=n_total_pages, spaces=n_sp, spines=len(spine_spaces), restricted_pages=restricted_n,
                    restricted_editor_pages=editors_n, blogposts=n_blog, users=n_users,
                    mean_depth=round(sum(p_depth) / max(1, len(p_depth)), 2), depth_hist=depth_hist)
    w.index = Index(users=users, groups=tops, leaf_groups=leaves_all, group_users=group_users, user_groups=user_groups,
                    p_parent=p_parent, p_depth=p_depth, p_space=p_space, p_list=p_list, p_spine=p_spine,
                    n_pages=n_total_pages, n_spaces=n_sp, space_admins=space_admins,
                    space_groups=space_groups, space_open=space_open)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def make_world(world: str, f: float, seed: int = 20261206, profile: str = 'open',
               group_depth: int = 0, n_users: int = 1000, **knobs) -> World:
    if world not in ('jira', 'confluence'):
        raise ValueError(world)
    if profile not in ('open', 'scoped'):
        raise ValueError(profile)
    return World(world, f, seed, profile, group_depth, n_users, knobs=dict(knobs))


def generate(w: World) -> Iterator[Raw]:
    """Stream the world's tuples (consume once, to the end; ``w.index`` and ``w.counts`` are
    filled when the stream is exhausted)."""
    r = random.Random(w.seed)
    yield from (_jira if w.world == 'jira' else _confluence)(w, r)


def tuples_sha(w: World, limit: int | None = None) -> tuple[str, int]:
    """sha256 of the first ``limit`` tuples (all when None) and the number hashed."""
    h = hashlib.sha256()
    n = 0
    for t in generate(w):
        h.update(repr(t).encode())
        n += 1
        if limit is not None and n >= limit:
            break
    return h.hexdigest(), n


# ---------------------------------------------------------------------------
# Query sets (built by construction from the Index)
# ---------------------------------------------------------------------------

def _pick_users(ix: Index, r: random.Random, n_lookup: int = 30):
    """Stratified lookup subjects: 5 heavy (most groups), 15 typical, 5 groupless
    (restricted-only), 5 nested/second-tier (members of the biggest top groups)."""
    ranked = sorted(ix.users, key=lambda u: (-len(ix.user_groups.get(u, ())), u))
    heavy = ranked[:5]
    grouped = [u for u in ix.users if u in ix.user_groups]
    groupless = [u for u in ix.users if u not in ix.user_groups][:5]
    mid = [u for u in grouped if u not in heavy]
    typical = r.sample(mid, min(15, len(mid)))
    rest = [u for u in mid if u not in typical]
    big = max(ix.group_users, key=lambda g: len(ix.group_users[g]))
    nested = [u for u in ix.group_users[big] if u not in heavy and u not in typical][:5]
    if len(nested) < 5 and rest:
        nested += r.sample(rest, min(len(rest), 5 - len(nested)))
    return [('heavy', u) for u in heavy] + [('typical', u) for u in typical] + \
           [('groupless', u) for u in groupless] + [('nested', u) for u in nested]


def jira_queries(w: World, n_checks: int = 5000, n_reverse: int = 100, seed: int | None = None) -> dict:
    ix, r = w.index, random.Random((seed if seed is not None else w.seed) + 1)
    q = n_checks // 5
    out = []
    ten = ix.n_issues
    leveled = list(ix.t_level)
    for _ in range(q):                                     # reporter pairs
        t = r.randrange(ten)
        out.append(('reporter', ('...', 'user', ix.users[ix.t_reporter[t]], 'can_view', 'ticket', f'T{t}')))
    for _ in range(q):                                     # holders of a project role group
        t = r.randrange(ten)
        gs = ix.proj_role_groups[ix.t_project[t]]
        mem = ix.group_users[r.choice(gs)]
        out.append(('role_group', ('...', 'user', r.choice(mem), 'can_view', 'ticket', f'T{t}')))
    for _ in range(q):                                     # security-level tickets, random user
        t = r.choice(leveled) if leveled else r.randrange(ten)
        out.append(('level', ('...', 'user', r.choice(ix.users), 'can_view', 'ticket', f'T{t}')))
    for _ in range(q):                                     # security-level tickets, their reporter
        t = r.choice(leveled) if leveled else r.randrange(ten)
        out.append(('level_reporter', ('...', 'user', ix.users[ix.t_reporter[t]], 'can_view', 'ticket', f'T{t}')))
    while len(out) < n_checks:                             # random pairs
        t = r.randrange(ten)
        out.append(('random', ('...', 'user', r.choice(ix.users), 'can_view', 'ticket', f'T{t}')))
    for g in range(3):                                     # ghost anchors: never visible
        out.append(('ghost', ('...', 'user', f'ghost{g}', 'can_view', 'ticket', f'T{r.randrange(ten)}')))
    lookups = _pick_users(ix, r) + [('ghost', 'ghost0')]
    rev = []
    for i in range(n_reverse):
        t = r.choice(leveled) if (leveled and i % 4 == 0) else r.randrange(ten)
        rev.append(('level' if t in ix.t_level else 'plain', ('can_view', 'ticket', f'T{t}')))
    return dict(checks=out, lookups=lookups, reverses=rev)


def _page_chain(ix: Index, p: int) -> list:
    out = []
    while p >= 0:
        out.append(p)
        p = ix.p_parent[p]
    return out


def _depth_bucket(d: int) -> str:
    return '1-3' if d <= 3 else '4-8' if d <= 8 else '9-14' if d <= 14 else '15-40'


def confluence_queries(w: World, n_checks: int = 5000, n_reverse: int = 100, seed: int | None = None) -> dict:
    ix, r = w.index, random.Random((seed if seed is not None else w.seed) + 1)
    q = n_checks // 5
    restricted = list(ix.p_list)
    spine = sorted(ix.p_spine)
    allp = ix.n_pages
    out = []

    def user_of(kind, name):
        return name if kind == 'user' else r.choice(ix.group_users[name])

    def expanded(p):
        return {n for k, n in ix.p_list[p] if k == 'user'} |             {u for k, n in ix.p_list[p] if k == 'group' for u in ix.group_users[n]}

    def space_users(sp):
        if ix.space_open[sp]:
            return set(ix.users)
        return set(ix.space_admins[sp]) | {u for g in ix.space_groups[sp] for u in ix.group_users[g]}

    def chain_users(p):
        """users who can view page p by construction: a space role in p's space (the root page
        reads ``can_view_pages from space``), on p's list AND on every restricted ancestor's list."""
        cand = expanded(p) & space_users(ix.p_space[p])
        q_ = ix.p_parent[p]
        while q_ >= 0 and cand:
            if q_ in ix.p_list:
                cand &= expanded(q_)
            q_ = ix.p_parent[q_]
        return sorted(cand)

    for i in range(q):                                    # listed on the page itself; every other one
        p = r.choice(restricted)                          # is picked to pass every ancestor's list too
        good = []
        for _try in range(40 if i % 2 == 0 else 0):
            good = chain_users(p)
            if good:
                break
            p = r.choice(restricted)
        if good:
            u = r.choice(good)
        else:
            kind, name = r.choice(ix.p_list[p])
            u = user_of(kind, name)
        out.append(('listed', ('...', 'user', u, 'can_view', 'page', f'PG{p}')))
    for _ in range(q):                                    # space role holder, probably NOT listed
        p = r.choice(restricted)
        gs = ix.space_groups[ix.p_space[p]]
        out.append(('space_member', ('...', 'user', r.choice(ix.group_users[r.choice(gs)]),
                                      'can_view', 'page', f'PG{p}')))
    for _ in range(q):                                    # intersection: listed here, ancestor's list may exclude
        p = r.choice(spine if (spine and r.random() < 0.5) else restricted)
        kind, name = r.choice(ix.p_list[p])
        out.append(('intersection', ('...', 'user', user_of(kind, name), 'can_view', 'page', f'PG{p}')))
    for _ in range(q):                                    # space role holder on an UNRESTRICTED page
        p = r.randrange(allp)
        while p in ix.p_list:
            p = r.randrange(allp)
        gs = ix.space_groups[ix.p_space[p]]
        out.append(('unrestricted_member', ('...', 'user', r.choice(ix.group_users[r.choice(gs)]),
                                            'can_view', 'page', f'PG{p}')))
    while len(out) < n_checks:
        p = r.randrange(allp)
        out.append(('random', ('...', 'user', r.choice(ix.users), 'can_view', 'page', f'PG{p}')))
    for g in range(3):
        out.append(('ghost', ('...', 'user', f'ghost{g}', 'can_view', 'page', f'PG{r.randrange(allp)}')))
    lookups = _pick_users(ix, r) + [('ghost', 'ghost0')]
    rev = []
    for i in range(n_reverse):
        p = r.choice(spine) if i % 5 == 0 else (r.choice(restricted) if i % 2 else r.randrange(allp))
        rev.append(('restricted' if p in ix.p_list else 'open', ('can_view', 'page', f'PG{p}')))
    return dict(checks=out, lookups=lookups, reverses=rev)


def check_bucket(w: World, query: tuple) -> str:
    """Depth bucket of a confluence check (jira: 'ticket')."""
    if w.world == 'jira':
        return 'ticket'
    p = int(query[5][2:])
    return _depth_bucket(w.index.p_depth[p])
