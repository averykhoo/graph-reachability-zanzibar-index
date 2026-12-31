"""fuzz.py <first seed> <n>: the same random ops with and without the prototype, stored state
equal after every op, and checks against tests/oracle.py."""
import os, random, sys, shutil, warnings, collections
warnings.filterwarnings('ignore')
os.environ['BULK_MIN_BLOCK'] = '0'
os.environ['BULK_MIN_PEOPLE'] = '0'
SABOTAGE = os.environ.get('FUZZ_SABOTAGE')
os.environ.setdefault('ZANZIBAR_PARANOIA', os.environ.get('FUZZ_PARANOIA', 'full'))
from sqlmodel import Session
from zanzibar import Store
from zanzibar.graphindex import bulkproto
from benchmarks import atlassian_scale_bench as base
from benchmarks.full_scale import STORE, GraphSide
from tests.oracle import Oracle, t as OT
sys.path.insert(0, os.path.dirname(__file__))
from dump import compare

SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type project
  relations
    define dev: [user, group#member]
    define admin: [user, group#member]
    define open: [user:*]
    define banned: [user, group#member]
    define viewer: (dev or admin or open) but not banned
type ticket
  relations
    define project: [project]
    define owner: [user]
    define level: [group#member, user]
    define marked: [user:*]
    define hidden: marked but not level
    define browse: viewer from project or owner
    define can_view: browse but not hidden
    define can_edit: can_view and dev from project
'''
USERS = ['u%d' % i for i in range(5)]
GROUPS = ['g0', 'g1', 'g2']
PROJECTS = ['p0', 'p1']
TICKETS = ['t%d' % i for i in range(5)]
RELS = {'group': ['member'], 'project': ['dev', 'admin', 'open', 'banned', 'viewer'],
        'ticket': ['owner', 'level', 'hidden', 'browse', 'can_view', 'can_edit']}

def subject(r, userset=True):
    if userset and r.random() < .35:
        return ('member', 'group', r.choice(GROUPS))
    return ('...', 'user', r.choice(USERS))

def random_tuple(r):
    k = r.choice(['gm', 'gm', 'dev', 'dev', 'admin', 'open', 'banned', 'project', 'project', 'owner', 'level', 'marked'])
    if k == 'gm': return (*subject(r), 'member', 'group', r.choice(GROUPS))
    if k in ('dev', 'admin', 'banned'): return (*subject(r), k, 'project', r.choice(PROJECTS))
    if k == 'open': return ('...', 'user', '*', 'open', 'project', r.choice(PROJECTS))
    if k == 'project': return ('...', 'project', r.choice(PROJECTS), 'project', 'ticket', r.choice(TICKETS))
    if k == 'owner': return ('...', 'user', r.choice(USERS), 'owner', 'ticket', r.choice(TICKETS))
    if k == 'level': return (*subject(r), 'level', 'ticket', r.choice(TICKETS))
    return ('...', 'user', '*', 'marked', 'ticket', r.choice(TICKETS))

def make(path):
    for s in ('', '-wal', '-shm'):
        if os.path.exists(path + s): os.remove(path + s)
    eng = base.make_engine(path, wal=False)
    base.seed(eng, STORE, SCHEMA, [])
    with Session(eng) as s:
        GraphSide.build(s)
    s = Session(eng)
    st = Store(s, STORE); s.rollback()
    return eng, s, st

def apply(st, s, op, raw):
    try:
        (st.add_tuple if op == 'add' else st.remove_tuple)(*raw); return 'ok'
    except Exception as e:
        s.rollback(); return type(e).__name__

if os.environ.get('FUZZ_LAYOUT'):
    from zanzibar.graphindex import pairsets, pairfacts
    pairsets.LAYOUT = pairfacts.LAYOUT = pairsets.Layout(out_bits=3, in_bits=2, where_chunks=3)
TOTAL = collections.Counter()
if SABOTAGE == 'feed':                  # one object's change is not told to the cascade
    _feed = bulkproto.feed_sets
    def _feed_short(m, groups):
        first = next(iter(groups))
        _feed(m, {**groups, first: groups[first][1:]})
    bulkproto.feed_sets = _feed_short
first, many = int(sys.argv[1]), int(sys.argv[2])
D = '/var/tmp/bulkspike_data'
ops_done = checks = 0
for seed in range(first, first + many):
    r = random.Random(seed)
    a = make(f'{D}/fz-a-{first}.db'); b = make(f'{D}/fz-b-{first}.db')
    stored = []
    for step in range(60):
        if stored and r.random() < .35:
            op, raw = 'remove', r.choice(stored)
        else:
            op, raw = 'add', random_tuple(r)
            if raw in stored: continue
        x = apply(a[2], a[1], op, raw)
        bulkproto.install()
        try:
            y = apply(b[2], b[1], op, raw)
        finally:
            bulkproto.uninstall()
        assert x == y, (seed, step, op, raw, x, y)
        if x != 'ok': TOTAL[x] += 1; continue
        ops_done += 1
        stored.append(raw) if op == 'add' else stored.remove(raw)
        a[1].rollback(); b[1].rollback()
        n, m, bad = compare(f'{D}/fz-a-{first}.db', f'{D}/fz-b-{first}.db')
        assert not bad, (seed, step, op, raw, bad[:3])
        oracle = Oracle(SCHEMA, [OT(*q) for q in stored])
        for _ in range(12):
            o = r.choice(['ticket', 'ticket', 'project', 'group'])
            q = (*subject(r), r.choice(RELS[o]), o, r.choice({'ticket': TICKETS, 'project': PROJECTS, 'group': GROUPS}[o]))
            checks += 1
            got = b[2].check(*q); b[1].rollback()
            assert got == oracle.check(*q), (seed, step, q, got)
    a[1].close(); b[1].close(); a[0].dispose(); b[0].dispose()
    TOTAL.update(bulkproto.STATS); bulkproto.STATS.clear()
    if seed % 10 == 9 or seed == first + many - 1:
        print('seed', seed, 'ops', ops_done, 'checks', checks, dict(TOTAL), flush=True)
