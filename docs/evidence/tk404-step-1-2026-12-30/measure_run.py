"""run.py <db name> <kind prefix> [--spy OUT] [--proto] [--json]: insert then delete of one write."""
import argparse, collections, json, os, re, shutil, signal, subprocess, sys, time, warnings
warnings.filterwarnings('ignore')
os.environ.setdefault('ZANZIBAR_MAX_CLOSURE_FANOUT', '0')
from sqlalchemy import event, text
from sqlmodel import Session
from zanzibar import Store
from benchmarks import atlassian_scale_bench as base
from benchmarks.full_scale import STORE

ap = argparse.ArgumentParser()
ap.add_argument('name'); ap.add_argument('kind'); ap.add_argument('--spy'); ap.add_argument('--proto', action='store_true')
ap.add_argument('--dsn'); ap.add_argument('--alike', action='store_true'); ap.add_argument('--precreate', action='store_true'); ap.add_argument('--stmts', action='store_true'); ap.add_argument('--small-reps', type=int, default=0)
a = ap.parse_args()
if a.alike:
    from zanzibar.graphindex import bulkproto as _bp; _bp.install_alike()
if a.precreate:
    from zanzibar.graphindex import bulkproto as _bp2; _bp2.install_precreate()
if a.proto:
    from zanzibar.graphindex import bulkproto
    bulkproto.install()
D = '/var/tmp/bulkspike_data'
plan = json.load(open(f'{D}/{a.name}.plan.json'))
p = next(p for p in plan if p['kind'].startswith(a.kind))
ops = [(op, tuple(raw)) for op, raw in p['reps'][0]['ops']]
if a.dsn:
    from sqlmodel import create_engine
    eng = create_engine(a.dsn)
else:
    work = f'/var/tmp/tk404s1_work/work-{a.name}.sqlite'
    for suf in ('', '-wal', '-shm'):
        if os.path.exists(work + suf): os.remove(work + suf)
    shutil.copy(f'{D}/{a.name}.sqlite', work)
    eng = base.make_engine(work, wal=True)

def key(s):
    s = ' '.join(s.split()); m = re.search(r'(?:from|into|update|join)\s+(zanzibar_\w+)', s, re.I)
    return s.split()[0].upper() + ' ' + (m.group(1) if m else s[:30])
stats = collections.defaultdict(lambda: [0, 0.0]); t0 = [0]
@event.listens_for(eng, 'before_cursor_execute')
def b(*x): t0[0] = time.perf_counter()
@event.listens_for(eng, 'after_cursor_execute')
def af(c, cur, stmt, *x):
    d = stats[key(stmt)]; d[0] += 1; d[1] += time.perf_counter() - t0[0]

def proc(field):
    for line in open('/proc/self/status'):
        if line.startswith(field): return int(line.split()[1]) // 1024

with Session(eng) as s:
    store = Store(s, STORE); s.rollback()
    for half, todo in (('insert', ops), ('delete', [('remove' if o == 'add' else 'add', r) for o, r in reversed(ops)]))[:int(os.environ.get('HALVES', '2'))]:
        mark = s.execute(text('select coalesce(max(id),0) from zanzibar_delta_outbox_v2')).scalar(); s.rollback()
        stats.clear()
        open('/proc/self/clear_refs', 'w').write('5'); rss0 = proc('VmRSS')
        spy = None
        if a.spy:
            spy = subprocess.Popen([os.environ['PYSPY'], 'record', '--pid', str(os.getpid()), '-r', '250', '-f', 'raw', '-o', f'{a.spy}.{half}'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(1.0)
        c0, w0 = time.process_time(), time.time()
        for op, q in todo:
            (store.add_tuple if op == 'add' else store.remove_tuple)(*q)
        cpu, wall = time.process_time() - c0, time.time() - w0
        if spy:
            spy.send_signal(signal.SIGINT); spy.wait()
        rss1 = proc('VmHWM')
        n = s.execute(text('select count(*) from zanzibar_delta_outbox_v2 where id > :m'), {'m': mark}).scalar(); s.rollback()
        total = sum(v[0] for v in stats.values())
        print(f'{a.name} [{p["kind"]}] {half} proto={a.proto} alike={a.alike} precreate={a.precreate} flips={n} cpu={cpu:.2f} wall={wall:.2f} us/pair={wall/max(n,1)*1e6:.1f} stmts={total} sql_s={sum(v[1] for v in stats.values()):.2f} rss_base={rss0} extra_mb={rss1-rss0}', flush=True)
        if a.stmts:
            for k, v in sorted(stats.items(), key=lambda kv: -kv[1][0])[:24]:
                print(f'    {v[0]:8d} {v[1]:8.2f}s  {k}')
        if a.proto:
            print('    proto:', bulkproto.report(), flush=True)
