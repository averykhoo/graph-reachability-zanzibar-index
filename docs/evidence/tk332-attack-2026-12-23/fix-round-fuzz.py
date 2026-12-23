import random
import sys
import traceback
import warnings

warnings.simplefilter('ignore')
from sqlalchemy import insert
from sqlmodel import Session, SQLModel, create_engine, select

import zanzibar

print('zanzibar', zanzibar.__file__)
assert 'wt-tk332' in zanzibar.__file__
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.bitmapengine import BitmapEngine, BmEntity
from zanzibar.schema import AdmissionRejected
from zanzibar.setengine import ALL_SETOPS
from zanzibar.setengine.models import RelationTuple
from tests.oracle import Oracle, OracleTuple

S = '''
type user
type group
  relations
    define member: [user, user:*, group#member]
type folder
  relations
    define parent: [folder]
    define viewer: [user, group#member]
    define blocked: [user, group#member]
    define see: (viewer or see from parent) but not blocked
type doc
  relations
    define parent: [folder]
    define zone: [folder, folder:*]
    define viewer: [user, user:*, group#member, group:*#member]
    define blocked: [user, group#member]
    define ok: (viewer or see from parent) but not blocked
    define both: viewer and viewer from zone
'''


def db():
    e = create_engine('sqlite://')
    SQLModel.metadata.create_all(e)
    return Session(e)


U = [('...', 'user', u) for u in ('u0', 'u1', 'u2')]
G = [('member', 'group', g) for g in ('g0', 'g1', 'g2')]
STAR = ('...', 'user', '*')
GS, FS, DS = ('g0', 'g1', 'g2'), ('f0', 'f1', 'f2'), ('d0', 'd1', 'd2')
pool = [x + ('member', 'group', g) for g in GS for x in U + G + [STAR]]
pool += [x + (r, 'folder', f) for f in FS for r in ('viewer', 'blocked') for x in U + G]
pool += [('...', 'folder', a, 'parent', 'folder', b) for a in FS for b in FS]
pool += [('...', 'folder', a, 'parent', 'doc', d) for a in FS for d in DS]
pool += [('...', 'folder', a, 'zone', 'doc', d) for a in FS + ('*',) for d in DS]
pool += [x + (r, 'doc', d) for d in DS for r in ('viewer', 'blocked') for x in U + G]
pool += [x + ('viewer', 'doc', d) for d in DS for x in (STAR, ('member', 'group', '*'))]
KEYS = [('group', 'member', GS + ('zz',)), ('folder', 'see', FS + ('zz',)),
        ('doc', 'ok', DS + ('zz',)), ('doc', 'both', DS + ('zz',)), ('doc', 'viewer', DS + ('zz',))]
SUBJ = U + G + [('...', 'user', 'zz'), ('member', 'group', 'zz'), ('see', 'folder', 'f0'), STAR]


def truth(s, sid):
    return {(r.subject_predicate, r.subject_type, r.subject_name, r.relation, r.object_type, r.object_name)
            for r in s.exec(select(RelationTuple).where(RelationTuple.store_id == sid))}


stats = {'cmp': 0, 'true': 0, 'held_ok': 0, 'held_stale': 0}


def compare(eng, present, ctx):
    o = Oracle(S, [OracleTuple(*r) for r in sorted(present)])
    for q in SUBJ:
        res = eng.lookup(*q)
        keys, ex = eng.result_keys(res), eng.excluded_keys(res)
        for t, r, ns in KEYS:
            for n in ns:
                w = o.check(*q, r, t, n)
                g = eng.check(*q, r, t, n)
                k = (t, n, r) in keys or ((t, r) in res.markers and (t, n, r) not in ex)
                stats['cmp'] += 1
                stats['true'] += w
                assert g == w and k == w, (ctx, q, t, r, n, 'oracle', w, 'check', g, 'lookup', k, sorted(present))
    eng.check_invariants()


def fuzz(seed, ops, thr):
    rng = random.Random(seed)
    s = db()
    P, E = {}, {}
    n = dict(rb=0, sp=0, reopen=0, rebuild=0, refused=0)

    def reopen(sid, o=None):
        E[sid] = [BitmapEngine(s, sid, S, set_ops=o or ops, segment_threshold=thr) for _ in 'ab']

    for sid in ('A', 'B'):
        reopen(sid)
        P[sid] = set()
        for t in ('user', 'group', 'folder', 'doc'):    # a ghost row pushes ordinals over a block edge
            s.execute(insert(BmEntity.__table__).values(
                store_id=sid, type=t, name='pad', ordinal=65534 if sid == 'A' else 131070, mentions=0, nonce=0))
    s.commit()
    C = {k: set(v) for k, v in P.items()}
    held = []
    for step in range(140):
        sid = rng.choice('AB')
        me = rng.choice(E[sid])

        def write():
            raw = rng.choice(sorted(P[sid]) if P[sid] and rng.random() < .4 else pool)
            try:
                if raw in P[sid]:
                    if rng.random() < .2:
                        assert rng.choice(E[sid]).add(*raw) is False
                    else:
                        rng.choice(E[sid]).remove(*raw)
                        P[sid].discard(raw)
                else:
                    assert rng.choice(E[sid]).add(*raw) is True
                    P[sid].add(raw)
            except AdmissionRejected:
                n['refused'] += 1

        for _ in range(rng.randrange(1, 4)):
            write()
        k = rng.random()
        if k < .15:
            s.rollback()
            n['rb'] += 1
            P = {a: set(v) for a, v in C.items()}
        elif k < .25:
            keep = set(P[sid])
            s.flush()
            sp = s.begin_nested()
            for _ in range(2):
                write()
            sp.rollback()
            n['sp'] += 1
            P[sid] = keep
        elif k < .7:
            s.commit()
            C = {a: set(v) for a, v in P.items()}
        elif k < .8:
            reopen(sid, rng.choice(ALL_SETOPS))
            n['reopen'] += 1
        elif k < .84:
            me.rebuild()
            n['rebuild'] += 1
        # a result either translates to the names it had, or is refused
        for h_eng, h_res, h_keys in held:
            try:
                assert h_eng.result_keys(h_res) == h_keys, ('held', step)
                stats['held_ok'] += 1
            except StaleLookupIds:
                stats['held_stale'] += 1
        held = [h for h in held if rng.random() < .7]
        r = me.lookup(*rng.choice(U + G))
        held.append((me, r, me.result_keys(r)))
        if step % 9 == 0:
            for x in 'AB':
                assert truth(s, x) == P[x], ('truth', step)
                compare(rng.choice(E[x]), P[x], (seed, step, x))
    s.close()
    return n


if __name__ == '__main__':
    bad = 0
    for seed in range(int(sys.argv[1]), int(sys.argv[2])):
        for i, ops in enumerate(ALL_SETOPS):
            try:
                print(seed, ops.name, fuzz(seed, ops, [8192, 30][(seed + i) % 2]), flush=True)
            except Exception:
                bad += 1
                traceback.print_exc(limit=3)
    print('stats', stats, 'BAD', bad)
    sys.exit(bool(bad))
