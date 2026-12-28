"""TK-312 verifier probe: recursive schemas OUTSIDE the builder's generator family.
Random op sequences through ParityEngine (4-way, paranoia, oracle parity, I9 audit per op).
usage: python probe_rec.py <schema-key> <seed-start> <n-seeds> <n-ops>"""
import random, sys, warnings, traceback
sys.path.insert(0, '.')
from tests.parity import ParityEngine

SCHEMAS = {
# recursion through a derived USERSET restriction (group nesting), data cycles of groups
'grp': ('''
type user
type group
  relations
    define ok: [user]
    define member: ([user] or [group#member]) and ok
type doc
  relations
    define viewer: [group#member]
''', ['u1', 'u2'], ['g1', 'g2', 'g3'],
     lambda U, G: [('...', 'user', u, r, 'group', g) for u in U for g in G for r in ('ok', 'member')]
     + [('member', 'group', a, 'member', 'group', b) for a in G for b in G]
     + [('member', 'group', g, 'viewer', 'doc', 'd1') for g in G]),
# userset restriction + star + but not outside the loop
'grpstar': ('''
type user
type group
  relations
    define ok: [user, user:*]
    define blocked: [user]
    define member: ([user] or [group#member]) and ok
    define eff: member but not blocked
''', ['u1', 'u2'], ['g1', 'g2', 'g3'],
     lambda U, G: [('...', 'user', u, r, 'group', g) for u in U + ['*'] for g in G for r in ('ok',)]
     + [('...', 'user', u, r, 'group', g) for u in U for g in G for r in ('member', 'blocked')]
     + [('member', 'group', a, 'member', 'group', b) for a in G for b in G]),
# TTU recursion where the entry is a userset of a recursive group (two SCCs, groups lower)
'mixed': ('''
type user
type group
  relations
    define ok: [user]
    define member: ([user] or [group#member]) and ok
type page
  relations
    define parent: [page]
    define entry: [user, group#member]
    define vok: [user, group#member]
    define view: (entry or view from parent) and vok
''', ['u1', 'u2'], ['g1', 'g2'],
     lambda U, G: [('...', 'user', u, r, 'group', g) for u in U for g in G for r in ('ok', 'member')]
     + [('member', 'group', a, 'member', 'group', b) for a in G for b in G]
     + [('...', 'user', u, r, 'page', p) for u in U for p in ('p1', 'p2', 'p3') for r in ('entry', 'vok')]
     + [('member', 'group', g, r, 'page', p) for g in G for p in ('p1', 'p2', 'p3') for r in ('entry', 'vok')]
     + [('...', 'page', a, 'parent', 'page', b) for a in ('p1', 'p2', 'p3') for b in ('p1', 'p2', 'p3')]),
# recursion via computed + intersection inner, relation in SCC read by a userset on another type
'inner': ('''
type user
type folder
  relations
    define parent: [folder]
    define entry: [user]
    define ok: [user]
    define view: entry or (view from parent and ok)
    define edit: view and ok
type doc
  relations
    define in: [folder]
    define reader: [folder#view, folder#edit]
    define see: (view from in or reader) and reader
''', ['u1', 'u2'], ['f1', 'f2', 'f3'],
     lambda U, F: [('...', 'user', u, r, 'folder', f) for u in U for f in F for r in ('entry', 'ok')]
     + [('...', 'folder', a, 'parent', 'folder', b) for a in F for b in F]
     + [('...', 'folder', f, 'in', 'doc', 'd1') for f in F]
     + [(p, 'folder', f, 'reader', 'doc', 'd1') for f in F for p in ('view', 'edit')]),
}

import os
if os.environ.get('PROBE_SAB') == 'noclear':
    import zanzibar.graphindex.processor as _P
    _P.DeltaProcessor._clear_derived_key = lambda self, key: False
    print('SABOTAGE noclear active')
def main():
    key, s0, n, nops = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    text, U, G, poolf = SCHEMAS[key]
    pool = poolf(U, G)
    fails = 0
    for seed in range(s0, s0 + n):
        rng = random.Random(seed)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            pe = ParityEngine(text, grid_cap=200)
        assert pe.graph is not None, pe.graph_drop_reason
        live, log = [], []
        try:
            for _ in range(nops):
                if live and rng.random() < 0.35:
                    raw = rng.choice(live)
                    log.append(('-', raw))
                    if pe.remove_tuple(*raw):
                        live.remove(raw)
                else:
                    raw = rng.choice(pool)
                    log.append(('+', raw))
                    if pe.add_tuple(*raw):
                        live.append(raw)
            # lookup_reverse on userset subject grid
            pe.graph.proc.audit_fixpoint() if getattr(pe.graph, 'proc', None) else None
        except Exception as e:
            fails += 1
            print(f'FAIL key={key} seed={seed} after {len(log)} ops: {type(e).__name__}: {str(e)[:600]}')
            print('  ops:', log[-12:])
        finally:
            try: pe.close()
            except Exception: pass
    print(f'DONE key={key} seeds={s0}..{s0+n-1} ops={nops} fails={fails}')

main()
