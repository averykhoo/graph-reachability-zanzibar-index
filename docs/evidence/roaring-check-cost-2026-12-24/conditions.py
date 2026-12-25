"""What the timings of check_cost.py and sizes.py take for granted, measured.

    conditions.py run OUT.jsonl [DSN-PREFIX [WORLD]]   everything but ``memory``; stores of 0.01 and 1.0 of full size
    conditions.py memory OUT.jsonl                     the generator's memory; SQLite
    conditions.py opening OUT.jsonl                    how much of an opening is the schema; SQLite

With a prefix each store is a database of its own on that server, created here; the server needs
``shared_preload_libraries=pg_stat_statements``. The parts, each written as lines of its own:

``warm``     the same questions on one long-lived store, on a store opened for each check, and on an engine and
             a connection made for each check; in turn, in random order. ``open`` is the opening alone.
``grants``   root pages added here, whose viewer list names 1 to 1,000 groups.
``server``   how many statements the DATABASE saw per check: pg_stat_statements, or sqlite3's trace callback.
``split``    where the time of a check goes, from a few clock reads per statement (no profiler, which would inflate
             Python code): from the start of ``BitmapView._scan`` to ``Session.execute``, inside it, inside the driver.
``memory``   one small store asked by three processes in turn: two plain ones, and one that first ran the full-size
             generator and holds what it leaves behind, as check_cost.py does.
"""
import argparse, gc, json, os, random, re, statistics, subprocess, sys, tempfile, time
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlmodel import Session

import check_cost as c
from zanzibar.bitmapengine.storage import BitmapView

SIZES, GRANTS = (.01, 1.0), (1, 10, 100, 300, 1000)
KINDS = {'jira': ('mix',), 'confluence': ('1', '4', '8')}


def args(dsn):
    return argparse.Namespace(dsn=dsn or None, group_size=0, persons=False, seed=20261206, checks=150)


def with_hubs(w, a):
    yield from c.tuples_of(w, a)
    if w.world == 'confluence':
        for i in range(max(GRANTS)):
            yield ('...', 'user', f'hub{i}', 'member', 'group', f'hg{i}')
        for n in GRANTS:
            yield ('...', 'space', 'SP0', 'space', 'page', f'HUB{n}')
            for i in range(n):
                yield ('member', 'group', f'hg{i}', 'restricted_viewer', 'page', f'HUB{n}')
            yield ('...', 'user', f'hub{n - 1}', 'perm_view', 'space', 'SP0')
            yield ('...', 'user', f'hub{n - 1}', 'member', 'organization', 'org1')


def build(world, f, path, dsn):
    a, w = args(dsn), c.gen.make_world(world, f)
    eng = c.make_engine(a, path)
    n = c.seed(eng, c.gen.schema_text(world), with_hubs(w, a))
    c.build_bitmap_view(Session(eng), c.SID)
    c.settle(eng)
    by = {}
    for g, _c, d, q in c.questions(w, a):
        k = 'mix' if world == 'jira' else str(d) if g == 'depth' else ''
        if k in KINDS[world]:
            by.setdefault(k, []).append(q)
    r = random.Random(3)
    if world == 'confluence':
        for m in GRANTS:
            by[f'HUB{m}'] = [('...', 'user', u, 'can_view', 'page', f'HUB{m}')
                             for u in [f'hub{m - 1}'] + r.sample(w.index.users, 4)]
    Path(path + '.json').write_text(json.dumps([n, by]))


def clock(fn, *a):
    t0 = time.perf_counter_ns()
    got = fn(*a)
    return time.perf_counter_ns() - t0, got


def run(out, prefix, only=''):
    db = 'pg' if prefix else 'sqlite'

    def emit(what, **rec):
        rec = dict(what=what, db=db, load=round(os.getloadavg()[0], 2), **rec)
        with open(out, 'a') as o:
            o.write(json.dumps(rec) + '\n')
        print(rec, flush=True)

    for world in ([only] if only else ['jira', 'confluence']):
        for f in SIZES:
            with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
                path, dsn = f'{tmp}/w.sqlite', ''
                if prefix:
                    name = f'c_{world}_{str(f).replace(".", "")}'
                    dsn = f'{prefix}/{name}'
                    with create_engine(f'{prefix}/postgres', isolation_level='AUTOCOMMIT').connect() as k:
                        k.execute(text(f'drop database if exists {name}'))
                        k.execute(text(f'create database {name}'))
                subprocess.run([sys.executable, __file__, 'build', world, str(f), path, dsn], check=True)
                n, by = json.loads(Path(path + '.json').read_text())
                one(emit, dict(world=world, f=f, tuples=n), args(dsn), path, by, small=f < 1)
                if prefix:
                    with create_engine(f'{prefix}/postgres', isolation_level='AUTOCOMMIT').connect() as k:
                        k.execute(text(f'drop database {name} with (force)'))


def one(emit, base, a, path, by, small):
    eng = c.make_engine(a, path)
    sess = Session(eng)
    store = c.BitmapStore(sess, c.SID)
    if small:                                               # answers, against the set engine
        se = c.SetEngine(sess, c.SID, c.gen.schema_text(base['world']))
        asked = [q for qs in by.values() for q in qs]
        wrong = [q for q in asked if se.check(*q) != store.check(*q)]
        sess.rollback()
        emit('answers', **base, asked=len(asked), wrong=len(wrong))
        assert not wrong, wrong[:3]

    def fresh_store(q):
        with Session(eng) as s:
            return c.BitmapStore(s, c.SID).check(*q)

    def fresh_engine(q):
        e = c.make_engine(a, path)
        with Session(e) as s:
            got = c.BitmapStore(s, c.SID).check(*q)
        e.dispose()
        return got

    def only_open(_q):
        with Session(eng) as s:
            c.BitmapStore(s, c.SID)

    def as_trial(fn):
        def ask(q):
            with c.form('driver'):
                return fn(q)
        return ask
    ways = {'same store': lambda q: store.check(*q), 'store per check': fresh_store, 'engine per check': fresh_engine,
            'open': only_open, 'trial, same store': as_trial(lambda q: store.check(*q)),
            'trial, store per check': as_trial(fresh_store), 'trial, engine per check': as_trial(fresh_engine)}
    r = random.Random(1)
    for kind, qs in by.items():
        if kind.startswith('HUB'):
            continue
        ns = {k: [] for k in ways}
        for i in range(160):
            q = r.choice(qs)
            for k in r.sample(list(ways), len(ways)):
                took, _ = clock(ways[k], q)
                if i >= 10:
                    ns[k].append(took)
        emit('warm', **base, questions=kind, by={k: c.spread(v) for k, v in ns.items()})

    server(emit, base, a, eng, store, by)

    hubs = [k for k in by if k.startswith('HUB')]
    if hubs:
        ceng = c.make_engine(a, path, count=True)
        cs, ns = c.BitmapStore(Session(ceng), c.SID), {k: [] for k in ['1', *hubs]}
        for i in range(210):
            for k in r.sample(list(ns), len(ns)):
                took, _ = clock(store.check, *r.choice(by[k]))
                if i >= 10:
                    ns[k].append(took)
        for k, v in ns.items():
            logs = [c.counted(cs, lambda s, q=q: s.check(*q)) for q in by[k]]
            emit('grants', **base, page='ordinary root pages' if k == '1' else 'root page', groups=None if k == '1' else int(k[3:]),
                 allow=sum(g for g, _ in logs), asked=len(logs), ms=c.spread(v),
                 statements=statistics.fmean(len(x) for _, x in logs),
                 rows=round(statistics.fmean(sum(e[2] for e in x) for _, x in logs), 1),
                 bytes=round(statistics.fmean(sum(e[3] for e in x) for _, x in logs)))
    split(emit, base, eng, store, by)


def server(emit, base, a, eng, store, by):
    for kind, qs in by.items():
        if kind.startswith('HUB'):
            continue
        if a.dsn:
            with create_engine(a.dsn, isolation_level='AUTOCOMMIT').connect() as k:
                k.execute(text('create extension if not exists pg_stat_statements'))
                k.execute(text('select pg_stat_statements_reset()'))
                for q in qs:
                    store.check(*q)
                seen = [(s, m) for s, m in k.execute(text(
                    'select query, calls from pg_stat_statements join pg_database d on d.oid = dbid '
                    'where d.datname = current_database()')) if 'pg_stat' not in s]
        else:
            seen, conns = [], []

            def trace(dbapi, _rec, _proxy):
                conns.append(dbapi)
                dbapi.set_trace_callback(lambda s: seen.append((s, 1)))
            event.listen(eng, 'checkout', trace)
            for q in qs:
                store.check(*q)
            event.remove(eng, 'checkout', trace)
            for x in conns:
                x.set_trace_callback(None)
        ends = sum(m for s, m in seen if re.match('BEGIN|ROLLBACK|COMMIT', s, re.I))
        emit('server', **base, questions=kind, statements=round((sum(m for _, m in seen) - ends) / len(qs), 2),
             begin_and_rollback=round(ends / len(qs), 2))


def split(emit, base, eng, store, by):
    t, at = dict(build=0, execute=0, driver=0), dict(scan=0, cursor=0)
    scan, execute = BitmapView._scan, Session.execute

    def _scan(*x, **k):
        at['scan'] = time.perf_counter_ns()
        return scan(*x, **k)

    def _execute(*x, **k):
        t0 = time.perf_counter_ns()
        if at['scan']:
            t['build'] += t0 - at['scan']
            at['scan'] = 0
        try:
            return execute(*x, **k)
        finally:
            t['execute'] += time.perf_counter_ns() - t0

    def before(*_x):
        at['cursor'] = time.perf_counter_ns()

    def after(*_x):
        t['driver'] += time.perf_counter_ns() - at['cursor']
    BitmapView._scan, Session.execute = _scan, _execute
    event.listen(eng, 'before_cursor_execute', before)
    event.listen(eng, 'after_cursor_execute', after)
    try:
        for kind, qs in by.items():
            if kind.startswith('HUB'):
                continue
            for q in qs[:20]:
                store.check(*q)
            t.update(build=0, execute=0, driver=0)
            total = sum(clock(store.check, *qs[i % len(qs)])[0] for i in range(300))
            emit('split', **base, questions=kind, mean_ms=round(total / 300e6, 2), building_the_statement=round(t['build'] / total, 3),
                 rest_of_sqlalchemy_execute=round((t['execute'] - t['driver']) / total, 3),
                 driver_and_database=round(t['driver'] / total, 3),
                 everything_else=round((total - t['build'] - t['execute']) / total, 3))
    finally:
        BitmapView._scan, Session.execute = scan, execute
        event.remove(eng, 'before_cursor_execute', before)
        event.remove(eng, 'after_cursor_execute', after)


def worker(path, heavy):
    held = None
    if heavy:
        held = c.gen.make_world('confluence', 1.0)
        for _ in c.gen.generate(held):
            pass
    gc.collect()
    gc.disable()
    store = c.BitmapStore(Session(c.make_engine(args(''), path)), c.SID)
    print(int(re.search(r'VmRSS:\s+(\d+)', Path('/proc/self/status').read_text())[1]) // 1024, flush=True)
    for line in sys.stdin:
        q = json.loads(line)
        c0 = time.process_time_ns()
        took, _ = clock(store.check, *q)
        print(took, time.process_time_ns() - c0, flush=True)
    del held


def memory(out):
    with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
        path = f'{tmp}/w.sqlite'
        subprocess.run([sys.executable, __file__, 'build', 'confluence', '0.01', path, ''], check=True)
        n, by = json.loads(Path(path + '.json').read_text())
        who = {k: subprocess.Popen([sys.executable, __file__, 'worker', path, h], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, text=True)
               for k, h in (('plain', ''), ('plain again', ''), ('after the full-size generator', '1'))}
        try:
            mb = {k: int(p.stdout.readline()) for k, p in who.items()}
            r = random.Random(1)
            for kind in ('1', '8'):
                ns = {k: ([], []) for k in who}
                for i in range(330):
                    q = json.dumps(r.choice(by[kind])) + '\n'
                    for k in r.sample(list(who), 3):
                        who[k].stdin.write(q)
                        who[k].stdin.flush()
                        got = who[k].stdout.readline().split()
                        if i >= 30:
                            for x, v in zip(ns[k], got):
                                x.append(int(v))
                rec = dict(what='memory', db='sqlite', tuples=n, questions=kind, load=round(os.getloadavg()[0], 2),
                           by={k: dict(rss_mb=mb[k], wall=c.spread(v[0]), cpu=c.spread(v[1])) for k, v in ns.items()})
                with open(out, 'a') as o:
                    o.write(json.dumps(rec) + '\n')
                print(rec, flush=True)
        finally:
            for p in who.values():
                p.stdin.close()
                p.wait()


def opening(out):
    import zanzibar.store.bitmap as module
    inner = module.BitmapSchema
    for world in ('jira', 'confluence'):
        with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
            build(world, .001, f'{tmp}/w.sqlite', '')
            eng, whole, part = c.make_engine(args(''), f'{tmp}/w.sqlite'), [], []

            def timed(*x, **k):
                took, got = clock(lambda: inner(*x, **k))
                part.append(took)
                return got
            module.BitmapSchema = timed
            for _ in range(300):
                with Session(eng) as s:
                    whole.append(clock(c.BitmapStore, s, c.SID)[0])
            module.BitmapSchema = inner
            rec = dict(what='opening', db='sqlite', world=world, load=round(os.getloadavg()[0], 2),
                       whole=c.spread(whole), reading_the_schema_text_into_a_plan=c.spread(part))
            with open(out, 'a') as o:
                o.write(json.dumps(rec) + '\n')
            print(rec, flush=True)


if __name__ == '__main__':
    mode, rest = sys.argv[1], sys.argv[2:]
    if mode == 'build':
        build(rest[0], float(rest[1]), rest[2], rest[3])
    elif mode == 'worker':
        worker(rest[0], bool(rest[1]))
    elif mode == 'opening':
        opening(rest[0])
    elif mode == 'memory':
        memory(rest[0])
    else:
        run(*(rest + [''])[:3])
