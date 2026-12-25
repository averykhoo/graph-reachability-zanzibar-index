"""Does a check get slower when the store gets bigger? Stores of three sizes, all open in ONE fresh process
and asked in turn, so that neither the load of the machine nor what a generator left in memory can differ.

``sizes.py OUT.jsonl [DSN-PREFIX]``; with a prefix, each store is a database of its own on that server,
created here. Each store is built in a child process, which leaves its questions in a file."""
import argparse, json, os, random, statistics, subprocess, sys, tempfile, time
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlmodel import Session
import check_cost as c

SIZES = (.01, .1, 1.0)


def args(dsn):
    return argparse.Namespace(dsn=dsn, group_size=0, persons=False, seed=20261206, checks=150)


def build(world, f, path, dsn):
    a = args(dsn or None)
    w = c.gen.make_world(world, f)
    eng = c.make_engine(a, path)
    n = c.seed(eng, c.gen.schema_text(world), c.tuples_of(w, a))
    c.build_bitmap_view(Session(eng), c.SID)
    c.settle(eng)
    qs = [(str(d) if world == 'confluence' else 'mix', q) for g, _c, d, q in c.questions(w, a)
          if g == ('depth' if world == 'confluence' else 'mix') and d in (0, 1, 4, 8, 14, 40)]
    Path(str(path) + '.json').write_text(json.dumps([n, qs]))


def main(out, prefix):
    for world in ('jira', 'confluence'):
        with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
            stores = {}
            for f in SIZES:
                path, dsn = f'{tmp}/{f}.sqlite', ''
                if prefix:
                    dsn = f'{prefix}/s_{world}_{str(f).replace(".", "")}'
                    with create_engine(f'{prefix}/postgres', isolation_level='AUTOCOMMIT').connect() as k:
                        k.execute(text(f'create database {dsn.rsplit("/", 1)[1]}'))
                subprocess.run([sys.executable, __file__, 'build', world, str(f), path, dsn], check=True)
                n, qs = json.loads(Path(path + '.json').read_text())
                by = {}
                for k, q in qs:
                    by.setdefault(k, []).append(q)
                stores[f] = (n, c.BitmapStore(Session(c.make_engine(args(dsn or None), path)), c.SID), by)
            r = random.Random(1)
            for name in ('shipped', 'driver'):
                with c.form(name):
                    for kind in stores[1.0][2]:
                        ns = {f: ([], []) for f in SIZES}
                        for i in range(630):
                            for f in r.sample(SIZES, 3):
                                q = r.choice(stores[f][2][kind])
                                c0, t0 = time.process_time_ns(), time.perf_counter_ns()
                                stores[f][1].check(*q)
                                if i >= 30:
                                    ns[f][0].append(time.perf_counter_ns() - t0)
                                    ns[f][1].append(time.process_time_ns() - c0)
                        rec = dict(db='pg' if prefix else 'sqlite', world=world, form=name, questions=kind, load=os.getloadavg()[0],
                                   by={f: dict(tuples=stores[f][0], wall=c.spread(ns[f][0]), cpu=c.spread(ns[f][1])) for f in SIZES})
                        with open(out, 'a') as o:
                            o.write(json.dumps(rec) + '\n')
                        print(rec['db'], world, name, kind, round(rec['load'], 1),
                              {f: (v['tuples'], v['wall']['p50'], v['wall']['p99'], v['cpu']['p50']) for f, v in rec['by'].items()}, flush=True)


if sys.argv[1] == 'build':
    build(sys.argv[2], float(sys.argv[3]), sys.argv[4], sys.argv[5])
else:
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else '')
