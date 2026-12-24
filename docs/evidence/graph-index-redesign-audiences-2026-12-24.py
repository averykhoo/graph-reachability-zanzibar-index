"""How many DISTINCT audiences (viewer sets) exist among issues and pages, and how many a routine write changes.

Evidence for docs/graph-index-redesign-2026-12-24.md. Counts only, no times. Uses the set engine as the evaluator
(``SetEngine.expand`` with one memo shared across objects), so the sets are the product's answers, not a model of them.

  python <this> WORLD PROFILE F [N_USERS] [key=value ...]    e.g.  jira open 0.01   |  jira team 1.0 1000 issue_mult=0.02
An audience is the MemberSet of ``can_view`` restricted to people: (user ids in pos, star shapes, neg ids). Userset
members (``group:g#member`` as a subject) are left out, and so is ``SetEngine._self_relation_corrected``, which only adds
an object's own usersets and costs about 560 checks per object (RUN, profile at f=0.0005); it is switched off below.
"""
import hashlib, json, random, sys
from collections import Counter, defaultdict
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session
from benchmarks import atlassian_scale_gen as gen
from benchmarks.atlassian_scale_bench import seed
from zanzibar.setengine import SetEngine


SetEngine._self_relation_corrected = lambda self, m, *a, **k: m        # see the docstring
USERS = None


def audiences(be, otype, names, rel='can_view'):
    global USERS
    key_of = be.interner.key_of
    memo, out, canon = {}, {}, {}
    for n in names:
        m = be.expand(rel, otype, n, memo)
        a = (frozenset(i for i in m.pos if key_of[i][0] == 'user' and key_of[i][2] == '...'), frozenset(m.stars), frozenset(m.neg))
        out[n] = canon.setdefault(a, a)
    return out


def summarize(aud, groups=None):
    c = Counter(aud.values())
    sizes = sorted(c.values(), reverse=True)
    pairs = sum(len(a[0]) for a in aud.values())                # concrete (person, object) pairs today
    shared = sum(len(a[0]) for a in c)                          # the same people, each distinct audience stored once
    rec = dict(objects=len(aud), distinct=len(c), singletons=sum(1 for s in sizes if s == 1),
               top10_share=round(sum(sizes[:10]) / len(aud), 4), member_pairs=pairs, members_stored_once=shared,
               with_star=sum(1 for a in aud.values() if a[1]), with_neg=sum(1 for a in aud.values() if a[2]))
    if groups:                                                  # base + exceptions: one base per group, diff per object
        by = defaultdict(list)
        for n, a in aud.items():
            by[groups[n]].append(a)
        diff = base_members = 0
        hist = Counter()
        for g, lst in by.items():
            base = Counter(lst).most_common(1)[0][0]
            base_members += len(base[0])
            for a in lst:
                d = len(a[0] ^ base[0]) + len(a[2] ^ base[2]) + (0 if a[1] == base[1] else 1000)
                diff += d
                hist[min(d, 5)] += 1
        rec.update(groups=len(by), base_members=base_members, exception_entries=diff,
                   exception_hist={str(k): v for k, v in sorted(hist.items())})
    return rec


def changed(a, b):
    ch = [n for n in a if a[n] != b.get(n)]
    return dict(objects_changed=len(ch), distinct_old_audiences_changed=len({a[n] for n in ch}),
                distinct_new_audiences=len({b[n] for n in ch}),
                pairs_changed=sum(len(a[n][0] ^ b[n][0]) for n in ch))


def main():
    world, profile, f = sys.argv[1], sys.argv[2], float(sys.argv[3])
    rest = sys.argv[4:]
    n_users = int(rest[0]) if rest and '=' not in rest[0] else 1000
    knobs = {k: float(v) for k, v in (x.split('=') for x in rest if '=' in x)}
    w = gen.make_world(world, f, profile=profile, n_users=n_users, **knobs)
    eng = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    n = seed(eng, 's', gen.schema_text(world), gen.generate(w), record=False)
    sess = Session(eng)
    be = SetEngine(sess, 's', gen.schema_text(world), object_wildcard_shapes=frozenset())
    ix = w.index
    out = dict(world=world, profile=profile, f=f, users=w.n_users, tuples=n, counts=w.counts)
    r = random.Random(7)
    if world == 'jira':
        names = [f'T{t}' for t in range(ix.n_issues)]
        groups = {f'T{t}': (ix.t_project[t], (ix.t_level or {}).get(t, -1)) for t in range(ix.n_issues)}
        a0 = audiences(be, 'ticket', names)
        out['can_view'] = summarize(a0, groups)
        out['can_edit'] = summarize(audiences(be, 'ticket', names, 'can_edit'), groups)
        writes = {}
        users_in = [u for u in ix.users]
        allg = sorted(ix.group_users)
        bysize = sorted(allg, key=lambda g: len(ix.group_users[g]))
        for label, g in (('smallest_group', bysize[0]), ('median_group', bysize[len(bysize) // 2]), ('largest_group', bysize[-1])):
            u = next(x for x in r.sample(users_in, len(users_in)) if x not in set(ix.group_users[g]))
            be.add_tuple('...', 'user', u, 'member', 'group', g)
            writes[f'add_member_{label}'] = changed(a0, audiences(be, 'ticket', names))
            be.remove_tuple('...', 'user', u, 'member', 'group', g)
        p = ix.t_project[0]
        g = r.choice(allg)
        be.add_tuple('member', 'group', g, 'role_users', 'project', f'P{p}')
        writes['share_project_with_group'] = dict(changed(a0, audiences(be, 'ticket', names)), group_size=len(ix.group_users[g]))
        be.remove_tuple('member', 'group', g, 'role_users', 'project', f'P{p}')
        # a new issue: is its audience one that already exists?
        hits = 0
        existing = set(a0.values())
        for i in range(50):
            T, t = f'NEW{i}', r.randrange(ix.n_issues)
            be.add_tuple('...', 'project', f'P{ix.t_project[t]}', 'project', 'ticket', T)
            be.add_tuple('...', 'user', r.choice(ix.users), 'reporter', 'ticket', T)
            be.add_tuple('...', 'user', r.choice(ix.users), 'assignee', 'ticket', T)
            hits += audiences(be, 'ticket', [T])[T] in existing
        writes['new_issue_audience_already_exists'] = f'{hits} of 50'
        out['writes'] = writes
    else:
        names = [f'PG{p}' for p in range(ix.n_pages)]
        a0 = audiences(be, 'page', names)
        if not any(a[0] or a[1] for a in a0.values()):
            raise SystemExit('page names guessed wrong: every audience is empty')
        groups = {f'PG{p}': ix.p_space[p] for p in range(ix.n_pages)}
        out['can_view'] = summarize(a0, groups)
        out['can_edit'] = summarize(audiences(be, 'page', names, 'can_edit'), groups)
        writes = {}
        allg = sorted(ix.group_users)
        bysize = sorted(allg, key=lambda g: len(ix.group_users[g]))
        for label, g in (('smallest_group', bysize[0]), ('median_group', bysize[len(bysize) // 2]), ('largest_group', bysize[-1])):
            u = next(x for x in r.sample(ix.users, len(ix.users)) if x not in set(ix.group_users[g]))
            be.add_tuple('...', 'user', u, 'member', 'group', g)
            writes[f'add_member_{label}'] = changed(a0, audiences(be, 'page', names))
            be.remove_tuple('...', 'user', u, 'member', 'group', g)
        # restrict a page that has the largest subtree among 30 sampled unrestricted pages
        kids = Counter(ix.p_parent)
        cand = [p for p in r.sample(range(ix.n_pages), min(300, ix.n_pages)) if p not in ix.p_list]
        p = max(cand, key=lambda q: kids.get(q, 0))
        P = f'PG{p}'
        u = r.choice(ix.users)
        for st in ('user', 'anonymous'):
            try:
                be.remove_tuple('...', st, '*', 'view_open', 'page', P)
            except Exception as e:                              # noqa: BLE001
                writes.setdefault('note', []).append(f'{st}: {type(e).__name__}')
        be.add_tuple('...', 'user', u, 'restricted_viewer', 'page', P)
        writes['restrict_page'] = dict(changed(a0, audiences(be, 'page', names)), direct_children=kids.get(p, 0))
        out['writes'] = writes
    print(json.dumps(out, indent=1))


main()
