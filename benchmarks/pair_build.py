"""The bulk build's two writers of pairs, measured: time, memory, temporary disk, final size;
and a check that the pair tables hold the right answers.

    python -m benchmarks.pair_build seed  --world jira --f 0.1 --db sqlite --at /dir/jira.sqlite
    python -m benchmarks.pair_build build --form sets --db sqlite --at /dir/jira.sqlite
    python -m benchmarks.pair_build seed  --world jira --f 0.1 --db pg --at postgresql+psycopg2://.../seeded

``seed`` writes the world's tuples into an empty database. ``build`` builds the graph index in
it, once, in one transaction, and prints one JSON line; give each build a fresh copy of the
seeded database (a copy of the file, or ``create database x template seeded``). One build per
process, so that the memory figure is the build's. A watchdog ends the process when its memory
passes ``--max-rss-gb`` or the disk under ``--disk`` has less than ``--min-free-gb`` free.

``check`` reads a ``--form sets`` build of a Jira world and exits 1 on anything wrong:

* the two directions hold the same pairs: count and checksums of subject and object ids;
* for sampled tickets, ``tests/oracle.py`` over the stored tuples walked back from the ticket
  says who may do what, and the pair tables and residues must say the same, ``has``, ``counts``
  and ``reached`` alike. A sample that only allows or only denies is a failure too.

It adds an index on the stored tuples' objects to the database, for its walk. ``compare``
exits 1 unless two ``check`` runs (SQLite, PostgreSQL) counted the same pairs and rows.

    python -m benchmarks.pair_build check --db sqlite --at /dir/jira.sqlite --counts-out a.json
    python -m benchmarks.pair_build compare a.json b.json

Results and the commands of the full-size run: docs/tk367-pair-builder-2026-12-26.md (TK-367).
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import random
import shutil
import sys
import threading
import time
import warnings
from pathlib import Path

from pyroaring import BitMap
from sqlalchemy import create_engine, text
from sqlmodel import Session

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from zanzibar.graphindex import bulk_build as bulk_module
from zanzibar.graphindex import closure_stream, pairsets
from zanzibar.graphindex.models import Node, ReachFamily, ReachIn, ReachOut, ReachWhere, Residue
from zanzibar.store import build as store_build
from zanzibar.store import build_index

STORE = 's'
GB = 1 << 30


def status_mb(pid: int | str, key: str) -> float:
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith(key + ':'):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


class Watch(threading.Thread):
    """Samples twice a second; ends the process when a limit is passed."""

    def __init__(self, disk: str, max_rss_gb: float, min_free_gb: float):
        super().__init__(daemon=True)
        self.disk, self.max_rss, self.min_free = disk, max_rss_gb * 1024, min_free_gb * GB
        self.free_at_start = self.least_free = shutil.disk_usage(disk).free
        self.backend: int | None = None
        self.server_anon = 0.0
        self.stop = threading.Event()

    def look(self) -> None:
        free = shutil.disk_usage(self.disk).free
        self.least_free = min(self.least_free, free)
        if self.backend:
            self.server_anon = max(self.server_anon, status_mb(self.backend, 'RssAnon'))
        rss = status_mb('self', 'VmRSS')
        if rss > self.max_rss or free < self.min_free:
            print(json.dumps(dict(aborted=True, rss_mb=round(rss), free_gb=round(free / GB, 1))),
                  flush=True)
            os._exit(3)     # the open transaction is never committed

    def run(self) -> None:
        while not self.stop.wait(0.5):
            self.look()


def engine_of(db: str, at: str):
    return base.make_engine(Path(at), False) if db == 'sqlite' else create_engine(at)


def seed(a) -> None:
    world = gen.make_world(a.world, a.f, profile=a.profile)
    eng = engine_of(a.db, a.at)
    t = time.time()
    n = base.seed(eng, STORE, gen.schema_text(a.world), gen.generate(world))
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
        c.execute(text('analyze'))
    print(json.dumps(dict(seeded=a.world, f=a.f, profile=a.profile, tuples=n,
                          seconds=round(time.time() - t, 1))))


def timed(spent: dict, name: str, real):
    def call(*args, **kwargs):
        t = time.perf_counter()
        try:
            return real(*args, **kwargs)
        finally:
            spent[name] = spent.get(name, 0.0) + time.perf_counter() - t
    return call


def sizes(db: str, eng, at: str) -> dict:
    """MB per table with its indexes, and the whole database."""
    with eng.connect() as c:
        if db == 'pg':
            out = {name: size / 2**20 for name, size in c.execute(text(
                "select c.relname, pg_total_relation_size(c.oid) from pg_class c join "
                "pg_namespace n on n.oid = c.relnamespace where n.nspname = 'public' "
                "and c.relkind = 'r' and c.relname like 'zanzibar%'"))}
            out['database'] = c.execute(
                text('select pg_database_size(current_database())')).scalar_one() / 2**20
        else:
            out = {'database': os.path.getsize(at) / 2**20}
            try:
                for name, size in c.execute(text(
                        'select m.tbl_name, sum(s.pgsize) from dbstat s join sqlite_master m '
                        'on m.name = s.name group by m.tbl_name')):
                    out[name] = size / 2**20
            except Exception:       # noqa: BLE001 - a SQLite without dbstat
                pass
    return {k: round(v, 1) for k, v in out.items() if v >= 0.05}


def server_temp(eng) -> tuple[int, int]:
    """``(files, bytes)`` of the temporary files PostgreSQL itself wrote for this database."""
    time.sleep(1)       # the statistics of a closed connection arrive a moment later
    with eng.connect() as c:
        return tuple(c.execute(text('select temp_files, temp_bytes from pg_stat_database '
                                    'where datname = current_database()')).one())


def build(a) -> None:
    eng = engine_of(a.db, a.at)
    before = sizes(a.db, eng, a.at)
    temp_before = server_temp(eng) if a.db == 'pg' else None
    watch = Watch(a.disk, a.max_rss_gb, a.min_free_gb)
    spent: dict = {}
    waiting_bytes: dict = {}
    real_batches, real_nodes = bulk_module._Waiting.batches, bulk_module._write_nodes

    def batches(self):
        self._close_batch()
        waiting_bytes[id(self)] = self.file.tell()
        return real_batches(self)

    def write_nodes(session, *args):
        if a.db == 'pg':
            watch.backend = session.connection().exec_driver_sql(
                'select pg_backend_pid()').scalar_one()
        return real_nodes(session, *args)

    bulk_module._Waiting.batches = batches
    closure_stream.ClosureBuilder.run = timed(spent, 'closure', closure_stream.ClosureBuilder.run)
    bulk_module._write_nodes = timed(spent, 'nodes', write_nodes)
    bulk_module._write_residues = timed(spent, 'residues', bulk_module._write_residues)
    for writer in (bulk_module.PairRows, bulk_module.PairSetRows):
        for name in ('write', 'finish'):
            setattr(writer, name, timed(spent, 'pairs', getattr(writer, name)))
    store_build.bulk_build = functools.partial(bulk_module.bulk_build,
                                               pair_sets=a.form == 'sets')
    watch.start()
    wall, cpu = time.time(), time.process_time()
    with Session(eng) as s:
        report = build_index(s, STORE)
        assert report.constructor == 'bulk'
    wall, cpu = time.time() - wall, time.process_time() - cpu
    watch.look()
    watch.stop.set()
    peak = status_mb('self', 'VmHWM')
    temp = None
    if temp_before:
        eng.dispose()
        temp = [now - was for now, was in zip(server_temp(eng), temp_before, strict=True)]
    after = sizes(a.db, eng, a.at)
    with eng.connect() as c:
        rows = {t: c.execute(text(f'select count(*) from {t}')).scalar_one() for t in (
            'zanzibar_node_v2', 'zanzibar_edge_v2', 'zanzibar_reach_in_v2', 'zanzibar_reach_out_v2',
            'zanzibar_reach_family_v2', 'zanzibar_reach_where_v2', 'zanzibar_residue_v2')}
        pairs = rows['zanzibar_edge_v2']
        if a.form == 'sets':        # the members of every reach_in row
            pairs = sum(len(pairsets.decode_in(body).members) for body, in c.execution_options(
                yield_per=1000).execute(text('select body from zanzibar_reach_in_v2')))
    print(json.dumps(dict(
        db=a.db, form=a.form, at=a.at, wall_s=round(wall, 1), client_cpu_s=round(cpu, 1),
        phase_s={k: round(v, 1) for k, v in spent.items()}, peak_rss_mb=round(peak),
        server_backend_anon_mb=round(watch.server_anon) if a.db == 'pg' else None,
        server_temp_files=temp and temp[0], server_temp_mb=temp and round(temp[1] / 2**20, 1),
        waiting_file_mb=round(sum(waiting_bytes.values()) / 2**20, 1),
        disk_used_peak_mb=round((watch.free_at_start - watch.least_free) / 2**20),
        grown_mb=round(after['database'] - before['database'], 1), pairs=pairs, sizes_mb=after,
        rows=rows)),
        flush=True)


def _bit_planes(width: int) -> list:
    """For each bit ``k`` of an offset below ``2**width``: the offsets that have it."""
    out = []
    for k in range(width):
        members = BitMap()
        for start in range(1 << k, 1 << width, 2 << k):
            members.add_range(start, start + (1 << k))
        out.append(members)
    return out


def totals(connection) -> dict:
    """``(pairs, sum of subjects, sum of objects, sum of subject x object)`` of each direction.
    A pair in one direction and not the other, or under another id there, changes them."""
    layout = pairsets.LAYOUT
    planes = _bit_planes(layout.in_bits)
    masks = [sum(1 << i for i in range(1 << layout.out_bits) if i >> k & 1)
             for k in range(layout.out_bits)]
    streamed = connection.execution_options(yield_per=1000)
    into, out = [0, 0, 0, 0], [0, 0, 0, 0]
    seen: dict = {}
    for obj, chunk, body in streamed.execute(
            text('select object_id, chunk, body from zanzibar_reach_in_v2')):
        body = bytes(body)
        got = seen.get(body)
        if got is None:
            members = pairsets.decode_in(body).members
            if len(seen) >= 200_000:
                seen.clear()
            got = seen[body] = (len(members), sum(members.intersection_cardinality(p) << k
                                                  for k, p in enumerate(planes)))
        n, subjects = got[0], got[1] + got[0] * (chunk << layout.in_bits)
        for i, v in enumerate((n, subjects, n * obj, obj * subjects)):
            into[i] += v
    for subject, chunk, body in streamed.execute(
            text('select subject_id, chunk, body from zanzibar_reach_out_v2')):
        mask = pairsets.decode_bits(body)
        n = mask.bit_count()
        objects = sum((mask & m).bit_count() << k for k, m in enumerate(masks))
        objects += n * (chunk << layout.out_bits)
        for i, v in enumerate((n, n * subject, objects, subject * objects)):
            out[i] += v
    return dict(reach_in=into, reach_out=out)


def sample(session, store: str, tickets: int, users: int, seed_: int = 3) -> dict:
    """The sampled questions of ``check``: the oracle over each ticket's own tuples against the
    pair tables and residues of ``store``."""
    from tests.oracle import Oracle, OracleTuple

    def q(sql: str, **values):
        return session.execute(text(sql), dict(values, s=store)).all()

    def names(where: str) -> list:
        return sorted(n for n, in q('select distinct object_name from zanzibar_relation_tuple '
                                    f"where store_id = :s and object_type = 'ticket' and {where}"))

    def node(predicate: str, type_: str, name: str) -> int | None:
        got = q('select id from zanzibar_node_v2 where store_id = :s and predicate = :p and '
                "type = :t and name = :n and wildcard = ''", p=predicate, t=type_, n=name)
        return got[0][0] if got else None

    every, leveled = names("relation = 'project'"), names("relation = 'security_level'")
    people = sorted(n for n, in q(
        "select distinct subject_name from zanzibar_relation_tuple where store_id = :s and "
        "subject_type = 'user' and subject_name <> '*'"))
    r = random.Random(seed_)
    pairs, schema = pairsets.PairSets(session, store), gen.schema_text('jira')
    seen: dict = dict(tickets=0, questions=0, allow=0, deny=0, stored_pairs=0, problems=[])

    def wrong(what: str, *where) -> None:
        seen['problems'].append(' '.join(map(str, (what, *where))))

    for i in range(tickets):
        ticket = r.choice(leveled) if i % 3 == 0 and leveled else r.choice(every)
        todo, met, facts = [('ticket', ticket)], {('ticket', ticket)}, []
        while todo:                     # the stored tuples, walked back from the ticket
            type_, name = todo.pop()
            for sp, st, sn, rel in q(
                    'select subject_predicate, subject_type, subject_name, relation from '
                    'zanzibar_relation_tuple where store_id = :s and object_type = :t and '
                    'object_name = :n', t=type_, n=name):
                facts.append(OracleTuple(sp, st, sn, rel, type_, name))
                if st != 'user' and (st, sn) not in met:
                    met.add((st, sn))
                    todo.append((st, sn))
        oracle = Oracle(schema, facts)
        named = [f.subject_name for f in facts if f.object_type == 'ticket'
                 and f.subject_type == 'user' and f.subject_name != '*']
        seen['tickets'] += 1
        for relation in ('can_view', 'can_edit', 'browse'):
            obj = node(relation, 'ticket', ticket)
            found = q('select stars, neg, upos from zanzibar_residue_v2 where object_node_id = :o',
                      o=obj) if obj else []
            stars, neg, upos = map(json.loads, found[0]) if found else ([], [], [])
            for user in sorted({*r.sample(people, min(users, len(people))), *named}):
                x = node('...', 'user', user)
                key = [(x, obj)] if obj and x else []
                pair = bool(key) and pairs.has(key)
                if pair != bool(key and key[0] in pairs.counts(key)):
                    wrong('reach_in and reach_out disagree', user, relation, ticket)
                if pair and obj not in pairs.reached(x, 'ticket', relation):
                    wrong('not reached', user, relation, ticket)
                got = pair or (['user', '...'] in stars and x not in neg) or x in upos
                want = oracle.check('...', 'user', user, relation, 'ticket', ticket)
                if got != want:
                    wrong('answer', got, 'oracle', want, user, relation, ticket)
                seen['questions'] += 1
                seen['allow' if want else 'deny'] += 1
                seen['stored_pairs'] += pair
    return seen


def check_store(session, store: str, tickets: int, users: int) -> dict:
    """Everything ``check`` asks of one build; ``problems`` is empty when it is right."""
    both = totals(session.connection())
    out = sample(session, store, tickets, users)
    if both['reach_in'] != both['reach_out']:
        out['problems'].append(f'the two directions differ: {both}')
    if not out['allow'] or not out['deny']:
        out['problems'].append('the sample has no ALLOW or no DENY: it says nothing')
    rows = {m.__tablename__.removeprefix('zanzibar_').removesuffix('_v2'):
            session.execute(text(f'select count(*) from {m.__tablename__}')).scalar_one() for m in
            (Node, Residue, ReachIn, ReachOut, ReachFamily, ReachWhere)}
    out['counts'] = dict(rows, pairs=both['reach_in'][0])
    return out


def check(a) -> None:
    eng = engine_of(a.db, a.at)
    with eng.begin() as c:
        c.execute(text('create index if not exists ix_zanzibar_tk367_check on '
                       'zanzibar_relation_tuple (object_type, object_name)'))
    if a.db == 'pg':
        with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
            c.execute(text('analyze'))
    t = time.time()
    with Session(eng) as s:
        out = check_store(s, STORE, a.tickets, a.users)
    if a.counts_out:
        Path(a.counts_out).write_text(json.dumps(out['counts']))
    problems = out.pop('problems')
    print(json.dumps(dict(check=a.db, seconds=round(time.time() - t, 1), wrong=len(problems),
                          first=problems[:5], **out)), flush=True)
    if problems:
        sys.exit(1)


def compare(a) -> None:
    one, other = (json.loads(Path(p).read_text()) for p in (a.one, a.other))
    differ = sorted(k for k in {*one, *other} if one.get(k) != other.get(k))
    print(json.dumps(dict(compare=[a.one, a.other], differ=differ, one=one, other=other)),
          flush=True)
    if differ:
        sys.exit(1)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog='python -m benchmarks.pair_build')
    sub = p.add_subparsers(dest='what', required=True)
    for name in ('seed', 'build'):
        q = sub.add_parser(name)
        q.add_argument('--db', choices=('sqlite', 'pg'), required=True)
        q.add_argument('--at', required=True, help='SQLite file, or PostgreSQL URL')
        if name == 'seed':
            q.add_argument('--world', choices=('jira', 'confluence'), required=True)
            q.add_argument('--f', type=float, required=True)
            q.add_argument('--profile', default='open')
        else:
            q.add_argument('--form', choices=('rows', 'sets'), required=True)
            q.add_argument('--disk', default='/var/tmp', help='the file system to watch')
            q.add_argument('--max-rss-gb', type=float, default=11)
            q.add_argument('--min-free-gb', type=float, default=10)
    q = sub.add_parser('check')
    q.add_argument('--db', choices=('sqlite', 'pg'), required=True)
    q.add_argument('--at', required=True, help='SQLite file, or PostgreSQL URL')
    q.add_argument('--tickets', type=int, default=100)
    q.add_argument('--users', type=int, default=8, help='drawn per ticket, beside its own')
    q.add_argument('--counts-out')
    q = sub.add_parser('compare')
    q.add_argument('one')
    q.add_argument('other')
    a = p.parse_args(argv)
    warnings.simplefilter('ignore')
    {'seed': seed, 'build': build, 'check': check, 'compare': compare}[a.what](a)


if __name__ == '__main__':
    sys.exit(main())
