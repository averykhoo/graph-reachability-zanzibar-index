"""DuckLake with a PostgreSQL catalog under the prototype's set-based write: two processes, stale pairs, the source's transaction.

    python lake.py race|busy|readers|source DSN       DSN names an empty PostgreSQL database; one mode per database
"""
import json, os, random, shutil, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from benchmarks import columnar_db_probe as c

mode, dsn = sys.argv[1:3]
WORLDS = Path(os.environ['TK350_WORLDS'])
TOP = Path(os.environ.get('TK350_WORK') or tempfile.mkdtemp(dir='/var/tmp'))
U, G, P = ('...', 'user', 'u0'), ('member', 'group', 'g0'), ('dev', 'project', 'p0')
LEAVE, SHARE = [('remove', (*U, 'member', 'group', 'g0'))], [('add', (*G, *P))]


def child(*args):
    return subprocess.Popen([sys.executable, __file__, mode, dsn, *map(str, args)], stdout=subprocess.PIPE, text=True, env=dict(os.environ, TK350_WORK=str(TOP)))


def lake(rules, guarded=True):
    return c.Lake(dsn, TOP / 'files', rules, guarded=guarded)


def meet(me, k):
    """Wait until the other process is here too."""
    (TOP / f'{k}-{me}').touch()
    t = time.time()
    while not (TOP / f'{k}-{1 - me}').exists() and time.time() - t < 20:
        time.sleep(.005)


def reload(ref, ix, tmp):
    con = ref.raw('select id,type,name from ent'), ref.raw('select id,ent,type,predicate,wildcard from node'), ref.raw('select way,a,b,d,p,v from pair where way<>9')
    for t in ix.sizes_of:
        ix.raw(f'drop table if exists {t}')
    ix.create(); ix.begin()
    for t, rows, cols in zip(('ent', 'node', 'pair'), con, ('id type name', 'id ent type predicate wildcard', 'way a b d p v')):
        if rows:
            ix.rows(t, rows, cols.split())
    ix.commit(); ix.open()


def tiny_ref(name):
    ref = c.Lite(TOP / name, c.tiny_rules()); ref.create(); ref.index_names(); ref.open()
    ref.write([('add', (*U, 'member', 'group', 'g0')), ('add', ('...', 'user', 'u9', *P))])
    return ref


if mode == 'race' and len(sys.argv) > 3:
    me, guarded, k = map(int, sys.argv[3:])
    ix = lake(c.tiny_rules(), bool(guarded)); ix.open(); once = []
    def hook(at):
        if at == 'before commit' and not once:
            once.append(1); meet(me, k)
    ix.hook = hook
    ix.write((LEAVE, SHARE)[me]); print(ix.retries)
elif mode == 'race':
    for guarded in (0, 1):
        wrong = allowed = retries = 0
        for k in range(10):
            ref = tiny_ref(f'ref{guarded}{k}'); ix = lake(c.tiny_rules()); reload(ref, ix, TOP)
            ps = [child(me, guarded, f'{guarded}{k}') for me in (0, 1)]
            for p in ps:
                retries += int(p.communicate()[0] or -99)
            for ops in (LEAVE, SHARE):
                ref.write(ops)
            a, b = c.state_of(ix), c.state_of(ref); wrong += a != b
            ask = ('...', 'user', 'u0', 'dev', 'project', 'p0')
            assert ref.check_many([ask]) == [False]; allowed += ix.check_many([ask])[0]
            ix.close(); ref.close()
        print(json.dumps(dict(run='u0 leaves g0 while g0 gets access to p0, in two processes at once', guarded=bool(guarded), races=10, closures_wrong=wrong,
                              u0_still_allowed=allowed, commits_retried=retries)), flush=True)
elif mode == 'busy':
    base = WORLDS / 'open-u40/base.sqlite'; rules = c.jira_rules()
    todo = [ops for ops in c.small_writes(base, 40)]
    if len(sys.argv) > 3:
        me = int(sys.argv[3]); ix = lake(rules); ix.open(); ts = []; own = 0
        meet(me, 'go')
        for ops in todo:
            if sum(map(ord, repr(ops[0][1]))) % 2 != me:     # the same tuple always goes to the same process
                continue
            t = time.perf_counter(); ix.write(ops); ts.append(time.perf_counter() - t)
        print(json.dumps(dict(writes=len(ts), retries=ix.retries, wall_median=round(statistics.median(ts), 3))))
    else:
        ref = c.Lite(TOP / 'ref', rules); c.load(ref, base); ix = lake(rules); c.load(ix, base)
        ps = [child(0), child(1)]; print([p.communicate()[0].strip() for p in ps])
        for ops in todo:
            ref.write(ops)
        a, b = c.state_of(ix), c.state_of(ref)
        print(json.dumps(dict(run='two writer processes, 40 random writes, Jira world', facts=len(b), differ=len(a.items() ^ b.items()))))
elif mode == 'readers' and len(sys.argv) > 3:
    ix = lake(c.tiny_rules()); ix.open(); print('ready', flush=True)
    ask = ('...', 'user', 'u0', 'member', 'group', 'g0')
    for line in sys.stdin:
        t = time.perf_counter(); got = ix.check_many([ask])[0]; print(json.dumps([got, time.perf_counter() - t]), flush=True)
elif mode == 'readers':
    ref = tiny_ref('ref'); ix = lake(c.tiny_rules()); reload(ref, ix, TOP); stale = 0; ts = []
    p = subprocess.Popen([sys.executable, __file__, mode, dsn, 'child'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, TK350_WORK=str(TOP)))
    p.stdout.readline()
    for k in range(40):
        t = time.perf_counter(); ix.write([('add' if k % 2 else 'remove', LEAVE[0][1])]); ts.append(time.perf_counter() - t)
        p.stdin.write('x\n'); p.stdin.flush(); stale += json.loads(p.stdout.readline())[0] != bool(k % 2)
    p.stdin.close(); p.wait()
    print(json.dumps(dict(run='another process asks right after each write', stale=stale, of=40, write_wall_median=round(statistics.median(ts), 3))))
else:
    import psycopg2
    ix = lake(None); ix.create()
    ix.raw(f"attach '{dsn}' as src (type postgres)"); ix.raw('create table src.public.app_tuple (x int)')
    ix.begin(); ix.raw('insert into src.public.app_tuple values (1)')
    try:
        ix.raw('insert into pair values (0,1,1,1,1,0)'); print('both written')
    except Exception as e:
        print('source tuple and index in one transaction: REFUSED:', str(e)[:260])
shutil.rmtree(TOP, ignore_errors=True) if len(sys.argv) == 3 else None
