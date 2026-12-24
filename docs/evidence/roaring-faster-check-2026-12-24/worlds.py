"""The generated worlds that ``timings.py`` asks, built once and kept.

    PYTHONPATH=$PWD:$PWD/src python docs/evidence/roaring-faster-check-2026-12-24/worlds.py DIR [PG-PREFIX] [SIZE...]

For every world and size: the tuples and their log rows, the bitmap view, and in ``DIR/<name>.json`` the
questions ``{kind: [request, ...]}`` and batches ``{size: [[request, ...], ...]}``. With a prefix such as
``postgresql+psycopg2://postgres@127.0.0.1:56111`` each world is a database of its own there (created here),
else a SQLite file. Questions do not depend on the database.
"""
import json, random, sys, time
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel

from benchmarks import atlassian_scale_gen as gen
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import save_schema
from zanzibar.store.bitmap import build_bitmap_view
from zanzibar.store.models import TupleLog

SID = 'w'
PARTS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
LEVELS = (1, 2, 4, 8, 14, 40)


def make_engine(where):
    eng = create_engine(where)
    if eng.dialect.name == 'sqlite':
        @event.listens_for(eng, 'connect')
        def _pragma(dbapi, _):
            dbapi.execute('PRAGMA synchronous=NORMAL')
            dbapi.execute('PRAGMA journal_mode=WAL')
    return eng


def seed(eng, schema, tuples):
    SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        save_schema(s, SID, schema)
        s.commit()
    tbl, now, n, buf = RelationTuple.__table__, time.time(), 0, []
    with eng.begin() as conn:
        def flush():
            if buf:
                conn.execute(tbl.insert(), buf)
                buf.clear()
        for t in tuples:
            buf.append(dict(zip(PARTS, t), store_id=SID, created_at=now))
            n += 1
            if len(buf) == 20_000:
                flush()
        flush()
        cols = 'store_id, ' + ', '.join(PARTS) + ', created_at'
        conn.execute(text(f"insert into {TupleLog.__tablename__} (op, {cols}) select 'ADD', {cols} "
                          f'from {tbl.name} order by id'))
    return n


def questions(w):
    ix, r = w.index, random.Random(5)
    if w.world == 'jira':
        kind, name, n = 'ticket', 'T{}', ix.n_issues
        qs = gen.team_queries if w.profile == 'team' else gen.jira_queries
        by = {'mix': [list(q) for _c, q in qs(w, n_checks=200)['checks']]}
    else:
        kind, name, n = 'page', 'PG{}', ix.n_pages
        at, by = {}, {}
        for p, d in enumerate(ix.p_depth):
            at.setdefault(d, []).append(p)

        def may(p):
            sp = ix.p_space[p]
            can = set(ix.users) if ix.space_open[sp] else (
                set(ix.space_admins[sp]) | {u for g in ix.space_groups[sp] for u in ix.group_users[g]})
            while p >= 0:
                if p in ix.p_list:
                    can &= {u for k, m in ix.p_list[p] for u in ([m] if k == 'user' else ix.group_users[m])}
                p = ix.p_parent[p]
            return sorted(can)
        for d in LEVELS:                        # half of them somebody who may, half anybody
            for p in r.sample(at.get(d, []), min(50, len(at.get(d, [])))):
                can = may(p)
                for u in ([r.choice(can)] if can else []) + [r.choice(ix.users)]:
                    by.setdefault(f'level {d}', []).append(('...', 'user', u, 'can_view', 'page', f'PG{p}'))
    batches = {k: [[('...', 'user', u, 'can_view', kind, name.format(o)) for o in r.sample(range(n), min(k, n))]
                   for u in r.sample(ix.users, 8)] for k in (10, 25, 50, 200, 500)}
    return dict(by=by, batches=batches)


def main(folder, prefix, sizes):
    for world, profile in (('jira', 'open'), ('confluence', 'open')):
        for f in sizes:
            name, t0 = f'{world}_{str(f).replace(".", "")}', time.perf_counter()
            where = f'{prefix}/{name}' if prefix else f'sqlite:///{folder}/{name}.sqlite'
            if prefix:
                with create_engine(f'{prefix}/postgres', isolation_level='AUTOCOMMIT').connect() as c:
                    c.execute(text(f'create database {name}'))
            w = gen.make_world(world, f, profile=profile)
            eng = make_engine(where)
            n = seed(eng, gen.schema_text(world), gen.generate(w))
            build_bitmap_view(Session(eng), SID)
            with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
                c.execute(text('vacuum analyze' if prefix else 'analyze'))
            Path(folder, f'{name}.json').write_text(json.dumps(dict(tuples=n, **questions(w))))
            print(name, n, 'tuples', round(time.perf_counter() - t0), 's', flush=True)


if __name__ == '__main__':
    rest = sys.argv[2:]
    main(sys.argv[1], rest.pop(0) if rest and '://' in rest[0] else '', [float(x) for x in rest] or [1.0])
