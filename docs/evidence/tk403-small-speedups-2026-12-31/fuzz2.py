"""fuzz2.py <first seed> <n> <out>: random ops on one tree (PYTHONPATH), one line an op with its
result and a hash of every graph index table; checks against tests/oracle.py. Run on two trees
and compare the two files."""
import os, random, sys, shutil, warnings, collections
warnings.filterwarnings('ignore')
os.environ.setdefault('ZANZIBAR_PARANOIA', os.environ.get('FUZZ_PARANOIA', 'full'))
from sqlmodel import Session
from zanzibar import Store
import hashlib, sqlite3
from benchmarks import atlassian_scale_bench as base
from benchmarks.full_scale import STORE, GraphSide
from tests.oracle import Oracle, t as OT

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

def digest(path):
    h, per = hashlib.sha256(), []
    with sqlite3.connect(path) as c:
        for (t,) in c.execute("select name from sqlite_master where type='table' order by name"):
            if any(x in t for x in ('reach', 'where', 'family', 'node', 'residue', 'edge', 'entity')):
                rows = sorted(map(repr, c.execute(f'select * from {t}')))
                per.append(t)
                h.update(f'{t}:{len(rows)}:{rows}'.encode())
    return h.hexdigest()[:20], per

first, many, out = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], 'w')
D = '/var/tmp/bulkspike_data'
ops_done = checks = 0
TOTAL = collections.Counter()
for seed in range(first, first + many):
    r = random.Random(seed)
    name = f'{D}/fz2-{os.getpid()}.db'
    a = make(name)
    stored = []
    for step in range(60):
        if stored and r.random() < .35:
            op, raw = 'remove', r.choice(stored)
        else:
            op, raw = 'add', random_tuple(r)
            if raw in stored: continue
        x = apply(a[2], a[1], op, raw)
        a[1].rollback()
        d, per = digest(name)
        print(seed, step, op, raw, x, d, file=out)
        if x != 'ok': TOTAL[x] += 1; continue
        ops_done += 1
        stored.append(raw) if op == 'add' else stored.remove(raw)
        oracle = Oracle(SCHEMA, [OT(*q) for q in stored])
        for _ in range(12):
            o = r.choice(['ticket', 'ticket', 'project', 'group'])
            q = (*subject(r), r.choice(RELS[o]), o, r.choice({'ticket': TICKETS, 'project': PROJECTS, 'group': GROUPS}[o]))
            checks += 1
            got = a[2].check(*q); a[1].rollback()
            assert got == oracle.check(*q), (seed, step, q, got)
    a[1].close(); a[0].dispose()
    for s_ in ('', '-wal', '-shm'):
        if os.path.exists(name + s_): os.remove(name + s_)
print('ops', ops_done, 'checks', checks, 'refused', dict(TOTAL), 'tables', per)
