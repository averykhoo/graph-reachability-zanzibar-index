"""two_writers.py DSN ROUNDS [nolock]: two threads, two sessions, ONE store on PostgreSQL; both change who is in the same nested groups, blocks and folders at once.
At the end every answer equals the oracle on the tuples both committed, the shipped audit finds nothing, and the rows are the shipped code's for those tuples.
``nolock`` takes the store row lock away: the control, which must fail."""
import os, random, sys, threading, time, warnings
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue, routes; glue.install()
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, SQLModel, create_engine
from tests import cascade_world as W
from tests.test_matrix import AdmissionRejected
SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define blocked: [user, group#member]
    define entry: [user, user:*, group#member]
    define view: (entry or view from parent) but not blocked
type doc
  relations
    define parent: [folder]
    define muted: [user]
    define view: view from parent but not muted
'''
dsn, rounds = sys.argv[1], int(sys.argv[2]); nolock = 'nolock' in sys.argv
eng = create_engine(dsn, pool_size=6); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
base = W.World(eng, SCHEMA, paranoia='off')
U = [f'u{i}' for i in range(6)]; first = [('member', 'group', 'g1', 'member', 'group', 'g0'), ('member', 'group', 'g0', 'entry', 'folder', 'f0'), ('...', 'folder', 'f0', 'parent', 'folder', 'f1'), ('...', 'folder', 'f1', 'parent', 'folder', 'f2'), ('...', 'folder', 'f2', 'parent', 'doc', 'd0'), ('...', 'folder', 'f1', 'parent', 'doc', 'd1')]
glue.write(base.widx, base.proc, base.rs, [('add', t) for t in first]); base.session.commit(); stored = set(first); errors = {}
if nolock: seam.RI._lock_store = lambda self: None
gate = threading.Barrier(2)
def worker(k):
    r = random.Random(k); w = W.World.__new__(W.World); w.store_id = 'g'; w.rs = W.parse_openfga_schema(SCHEMA); w.session = Session(eng); w.widx = W.WildcardIndex(W.ReachabilityIndex(w.session, store_id='g'), w.rs.schema_info); w.proc = W.DeltaProcessor(w.widx, w.rs.compiled)
    # each thread owns half of the PEOPLE; the objects are shared, so both change the same objects' rows, nodes and residues
    mine = [W.bare(u, rel, o) for u in U[k::2] for rel, o in (('member', 'group:g0'), ('member', 'group:g1'), ('blocked', 'folder:f1'), ('entry', 'folder:f2'), ('muted', 'doc:d0'))] + [('...', 'user', '*', 'entry', 'folder', f'f{k}')]; have = set()
    for i in range(rounds):
        try: gate.wait(5)
        except threading.BrokenBarrierError: pass
        ts = r.sample(mine, r.randint(1, 3)); ops = [('remove' if t in have else 'add', t) for t in ts]
        try: routes.send(w, ops, r.choice(routes.NAMES)); time.sleep(r.random() * .004); w.session.commit()
        except BaseException as e:
            w.session.rollback(); w.proc._bumped.clear(); errors[type(e).__name__] = errors.get(type(e).__name__, 0) + 1; continue
        for o, t in ops: (have.add if o == 'add' else have.discard)(t)
    stored.update(have); w.session.close()
ts = [threading.Thread(target=worker, args=(k,)) for k in (0, 1)]; [t.start() for t in ts]; [t.join() for t in ts]
base.session.rollback(); base.session.expire_all(); base.stored = stored
grid = [(p, t, n, rel, ot, o) for p, t, n in [('...', 'user', u) for u in U] + [('...', 'user', '*'), ('...', 'user', 'stranger'), ('member', 'group', 'g1')] for ot, rel, os_ in (('folder', 'view', ('f0', 'f1', 'f2')), ('doc', 'view', ('d0', 'd1')), ('group', 'member', ('g0', 'g1'))) for o in os_]
allow, deny = base.diffs(grid)
twin = W.World(eng, SCHEMA, store_id='twin', paranoia='off'); twin.widx.idx._plain = True; twin.run(*[('add', t) for t in sorted(stored)])
same = base.rows()[1:] == twin.rows()[1:]
try: base.audit(); audit = 'clean'
except BaseException as e: audit = type(e).__name__
print(dict(rounds=rounds, lock=not nolock, calls=seam.STAT['calls'], errors=errors, stale_allow=len(allow), wrong_deny=len(deny), facts=len(grid), edges_and_residues_equal_a_fresh_store=same, audit=audit)); ok = not (errors or allow or deny) and same and audit == 'clean'; print('GREEN' if ok else 'RED')
