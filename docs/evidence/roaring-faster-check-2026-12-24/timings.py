"""Checks before and after, asked in turn: one process per source tree, the same question to each, one at a time.

    PYTHONPATH=$PWD:$PWD/src python docs/evidence/roaring-faster-check-2026-12-24/timings.py OUT.jsonl WORLD \
        DATABASE-URL QUESTIONS.json before=TREE after=TREE [--part check|fresh|many|reverse] [--asks N]

``check``: one store kept open. ``fresh``: a session and a store object opened anew for each check. ``many``:
``check_many`` of one person and k objects taken at random. ``reverse``: ``expand`` of a question's object.
Every answer of one tree is compared with the other's. The clock is read inside the asked process. Statements are
counted in a pass of their own, not in the timed one.
"""
import json, os, random, statistics, subprocess, sys, time


def worker(url):
    import warnings
    warnings.simplefilter('ignore')
    from sqlalchemy import create_engine, event
    from sqlmodel import Session
    from zanzibar.store.bitmap import BitmapStore

    eng, sent = create_engine(url), []
    kept = BitmapStore(Session(eng), 'w')

    def note(_c, _cur, statement, *_x):
        sent.append(statement)

    def fresh(q):
        with Session(eng) as s:
            return BitmapStore(s, 'w').check(*q)

    def expand(q):
        got = kept.expand(*q[3:])
        return [sorted(map(list, x)) for x in (got.keys, got.markers, got.excluded_keys)]
    ask = dict(check=lambda q: kept.check(*q), fresh=fresh, reverse=expand,
               many=lambda b: kept.check_many([tuple(q) for q in b]))
    counting = False
    print('ready', flush=True)
    for line in sys.stdin:
        part, count, q = json.loads(line)
        if count != counting:
            (event.listen if count else event.remove)(eng, 'before_cursor_execute', note)
            counting = count
        sent.clear()
        t0 = time.perf_counter_ns()
        got = ask[part](q)
        took = time.perf_counter_ns() - t0
        print(json.dumps([took, len(sent), got]), flush=True)


def main():
    a = sys.argv[1:]
    asks = int(a[a.index('--asks') + 1]) if '--asks' in a else 600
    parts = a[a.index('--part') + 1].split(',') if '--part' in a else ['check', 'fresh', 'many', 'reverse']
    out, world, url, asked = a[:4]
    trees = dict(x.split('=', 1) for x in a[4:] if '=' in x and not x.startswith('-'))
    data = json.load(open(asked))
    who = {k: subprocess.Popen([sys.executable, '-W', 'ignore', __file__, 'worker', url], text=True, cwd=t,
                               env={**os.environ, 'PYTHONPATH': f'{t}:{t}/src'}, stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE) for k, t in trees.items()}
    for p in who.values():
        assert p.stdout.readline() == 'ready\n'

    def ask(k, *q):
        who[k].stdin.write(json.dumps(q) + '\n')
        who[k].stdin.flush()
        return json.loads(who[k].stdout.readline())
    r = random.Random(1)
    try:
        for part in parts:
            by = {k: v for k, v in data['batches'].items()} if part == 'many' else data['by']
            for kind, qs in by.items():
                ns, st = {k: [] for k in who}, {k: [] for k in who}
                for q in qs[:100]:
                    got = {k: ask(k, part, True, q) for k in who}
                    assert len({json.dumps(g[2]) for g in got.values()}) == 1, (part, q)
                    for k, g in got.items():
                        st[k].append(g[1])
                n = max(40, asks // 10) if part == 'many' else asks // 3 if part == 'reverse' else asks
                for _ in range(n):
                    q = r.choice(qs)
                    got = {k: ask(k, part, False, q) for k in r.sample(list(who), len(who))}
                    assert len({json.dumps(g[2]) for g in got.values()}) == 1, (part, q)
                    for k, g in got.items():
                        ns[k].append(g[0] / 1e6)
                rec = dict(world=world, tuples=data['tuples'], db='pg' if 'postgres' in url else 'sqlite', part=part,
                           kind=kind, asks=n, load=round(os.getloadavg()[0], 1), by={k: dict(
                               p50=round(statistics.median(v), 2), p99=round(sorted(v)[int(.99 * len(v))], 2),
                               statements=round(statistics.fmean(st[k]), 1), most=max(st[k])) for k, v in ns.items()})
                with open(out, 'a') as o:
                    o.write(json.dumps(rec) + '\n')
                print(world, rec['db'], part, kind, 'load', rec['load'], ' | '.join(
                    f"{k} {v['p50']}/{v['p99']} st {v['statements']} (most {v['most']})" for k, v in rec['by'].items()), flush=True)
    finally:
        for p in who.values():
            p.stdin.close()
            p.wait()


if __name__ == '__main__':
    worker(sys.argv[2]) if sys.argv[1] == 'worker' else main()
