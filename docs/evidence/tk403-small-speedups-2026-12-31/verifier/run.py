"""run.py <db name> <kind prefix> [--proto] [--halves 1|2] [--spy OUT] [--keep NAME]: insert then
delete of one write on a COPY of the database. One line a half, then the phases (exclusive wall
seconds, from timers around a few functions)."""
import argparse, collections, functools, json, os, shutil, signal, subprocess, sys, time, warnings
warnings.filterwarnings('ignore')
os.environ.setdefault('ZANZIBAR_MAX_CLOSURE_FANOUT', '0')
from sqlalchemy import event
from sqlmodel import Session
from zanzibar import Store
from zanzibar.graphindex import blocks, overlay, core
from zanzibar.graphindex.processor import DeltaProcessor
from benchmarks import atlassian_scale_bench as base
from benchmarks.full_scale import STORE

ap = argparse.ArgumentParser()
ap.add_argument('name'); ap.add_argument('kind'); ap.add_argument('--proto', action='store_true')
ap.add_argument('--halves', type=int, default=2); ap.add_argument('--spy'); ap.add_argument('--keep', default='work'); ap.add_argument('--bound', type=int)
a = ap.parse_args()

PH: collections.Counter = collections.Counter()
CALLS: collections.Counter = collections.Counter()
stack = []                      # [name, start, time of the children]
def timed(owner, attr, name):
    f = getattr(owner, attr)
    @functools.wraps(f)
    def g(*x, **k):
        stack.append([name, time.perf_counter(), 0.0])
        try:
            return f(*x, **k)
        finally:
            n, t0, kids = stack.pop()
            d = time.perf_counter() - t0
            PH[n] += d - kids
            CALLS[n] += 1
            if stack:
                stack[-1][2] += d
    setattr(owner, attr, g)

if a.bound:
    overlay.PAIRS_IN_MEMORY = a.bound
if a.proto:
    from zanzibar.graphindex import bulkproto
    timed(bulkproto, '_flush', 'set write: flush')
    timed(bulkproto, 'feed_sets', 'tell the cascade (unheard)')
    bulkproto.install()
timed(core.ReachabilityIndex, '_add_direct_edge_unsafe', 'closure of one stored edge')
timed(core.ReachabilityIndex, '_change_edges_from_unreached', 'derived edges into overlay')
timed(blocks, '_read', 'cascade: read operands')
timed(DeltaProcessor, '_decide_piece', 'cascade: decide')
timed(blocks, '_write', 'cascade: write records, nodes, gc')
timed(DeltaProcessor, '_keys_heard', 'cascade: hear and map changes')
timed(overlay.Overlay, '_feed', 'tell the cascade (unheard)')
timed(overlay.Overlay, '_send_edges', 'send pair sets')
timed(overlay.Overlay, '_insert_edges', 'send pair sets')
timed(overlay.Overlay, '_send_records', 'send residues, nodes')
timed(overlay.Overlay, '_send_nodes', 'send residues, nodes')
timed(Session, 'commit', 'commit')

D = '/tmp/claude-0/s/568974596689/scratchpad/v403-Xseg/data'
plan = json.load(open(f'{D}/{a.name}.plan.json'))
p = next(p for p in plan if p['kind'].startswith(a.kind))
ops = [(op, tuple(raw)) for op, raw in p['reps'][0]['ops']]
work = f'{D}/{a.keep}-{a.name}.sqlite'
for suf in ('', '-wal', '-shm'):
    if os.path.exists(work + suf): os.remove(work + suf)
shutil.copy(f'{D}/{a.name}.sqlite', work)
# the databases were built before ``change_seq``: the COPY gets the column, the original is not written
import sqlite3
with sqlite3.connect(work) as _c:
    if 'change_seq' not in [r[1] for r in _c.execute('pragma table_info(zanzibar_store_v2)')]:
        _c.execute('alter table zanzibar_store_v2 add column change_seq BIGINT NOT NULL DEFAULT 0')
eng = base.make_engine(work, wal=True)
stmts = [0, 0.0, 0.0]
@event.listens_for(eng, 'before_cursor_execute')
def b(*x): stmts[2] = time.perf_counter()
@event.listens_for(eng, 'after_cursor_execute')
def af(*x):
    stmts[0] += 1; stmts[1] += time.perf_counter() - stmts[2]

def proc(field):
    for line in open('/proc/self/status'):
        if line.startswith(field): return int(line.split()[1]) // 1024

def size():
    with eng.connect() as c:
        raw = c.connection.dbapi_connection
        cur = raw.cursor()
        cur.execute('pragma wal_checkpoint(truncate)'); cur.fetchall()
        v = [cur.execute(f'pragma {n}').fetchone()[0] for n in ('page_count', 'freelist_count', 'page_size')]
        cur.close()
    return v[0] * v[2] / 1e6, (v[0] - v[1]) * v[2] / 1e6

with Session(eng) as s:
    store = Store(s, STORE); s.rollback()
    size0 = size()
    inverse = [('remove' if o == 'add' else 'add', r) for o, r in reversed(ops)]
    for half, todo in (('insert', ops), ('delete', inverse))[:a.halves]:
        PH.clear(); CALLS.clear(); stmts[0] = 0; stmts[1] = 0.0
        open('/proc/self/clear_refs', 'w').write('5'); rss0 = proc('VmRSS')
        spy = None
        if a.spy:
            spy = subprocess.Popen([os.environ['PYSPY'], 'record', '--pid', str(os.getpid()), '-r', '250', '-f', 'raw', '-o', f'{a.spy}.{half}'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1.0)
        c0, w0 = time.process_time(), time.perf_counter()
        for op, q in todo:
            (store.add_tuple if op == 'add' else store.remove_tuple)(*q)
        cpu, wall = time.process_time() - c0, time.perf_counter() - w0
        if spy:
            spy.send_signal(signal.SIGINT); spy.wait()
        rss1 = proc('VmHWM')
        n_stmts, sql_s = stmts[0], stmts[1]
        now = size()
        print(f'RUN {a.name} [{p["kind"]}] {half} proto={a.proto} bound={a.bound} spy={bool(a.spy)} wall={wall:.2f} cpu={cpu:.2f} stmts={n_stmts} sql_s={sql_s:.2f} rss_base={rss0} extra_mb={rss1-rss0} file_mb={now[0]-size0[0]:.1f} used_mb={now[1]-size0[1]:.1f}', flush=True)
        PH['rest (log, admission, set engine, other)'] = wall - sum(PH.values())
        print('PHASES ' + json.dumps({k: round(v, 2) for k, v in PH.most_common()}), flush=True)
        if a.proto:
            print('    proto:', bulkproto.report(), flush=True)
