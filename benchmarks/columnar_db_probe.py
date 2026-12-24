"""The graph index closure in a columnar database, kept with set-based SQL: a prototype, compared with rows.

One algorithm (``SetIndex``), four databases: DuckDB, ClickHouse, SQLite, PostgreSQL. The last two are the control that tells
"columnar" apart from "one statement per step instead of one per pair". Nothing in ``src/`` imports this file.

Everything lives in ONE table ``pair(way, a, b, d, p, v)`` sorted by ``(way, a, b)``, because one INSERT into one table is the
largest thing ClickHouse writes atomically:

====  =============================================  ====  ==================================
way   a, b                                           way   a, b
====  =============================================  ====  ==================================
0     subject, object                                1     object, subject
2     object, star (``user:*`` is a member)          5     star, object
3     object, subject excluded from the star         6     subject, object
4     object, userset recorded without an edge       7     userset, object
9     0, 0: the watermark, in ``p``
====  =============================================  ====  ==================================

``d`` counts direct edges, ``p`` paths, ``v`` direct edges written by the ``and`` / ``but not`` step. The columnar shapes APPEND
signed changes and every read sums them, so a merge or compaction never changes an answer; the row shapes update in place.

Usage (this repo on PYTHONPATH, root and ``src``; ``duckdb`` and ``clickhouse-connect`` from an environment of their own)::

    python -m benchmarks.columnar_db_probe load   BASE.sqlite DIR DB      copy a world built by the shipped index
    python -m benchmarks.columnar_db_probe reads  BASE.sqlite DIR DB
    python -m benchmarks.columnar_db_probe writes BASE.sqlite DIR DB
    python -m benchmarks.columnar_db_probe churn  BASE.sqlite DIR DB      200 small writes, sizes before, after, compacted
    python -m benchmarks.columnar_db_probe history DB SEED N              random history against the shipped index
    python -m benchmarks.columnar_db_probe today-reads | today-writes BASE.sqlite DIR sqlite|DSN    the shipped index

    python -m benchmarks.columnar_db_probe turns  BASE.sqlite DIR DB DB ...   the databases in turn, 5 rounds, in the same minutes

DB is ``duckdb``, ``sqlite``, ``pg:DSN``, ``lake:DSN`` (DuckLake) or ``ch:PORT:SERVERPID:DATABASE`` (the database must exist). In ``turns``
``today`` and ``today:DSN`` are the shipped index, reads only.
"""
# Provenance: TK-350; results in docs/tk350-columnar-database-2026-12-24.md, controls in tests/test_tk350_columnar_db.py.
from __future__ import annotations

import json
import os
import random
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
import uuid
import warnings
from pathlib import Path

from zanzibar.schema.boolean import PClosureLeaf, PDerivedComputed, PDerivedTTU, PExclusion, PIntersection, PUnion

TEMPS = {
    'pend': 'way a b d p v', 'n1': 's o d v', 'k': 'a b p', 't': 's o p', 'f': 's o p', 'f2': 's o p', 'anc': 'a b p',
    'des': 'a b p', 'dl': 's o d p v', 'dirty': 'ent s', 'kent': 'ent whole', 'par': 'ent k pent', 'kn': 'ent whole o k der',
    'm': 'ent k way s', 'ev': 'ent s edge neg upos',
}
OWN = 99                                # the leaf number under which a relation's stored state is read back


class Unsupported(NotImplementedError):
    """A schema shape the prototype does not evaluate."""


def quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def lits(xs) -> str:
    return '(' + ','.join(quote(x) if isinstance(x, str) else str(int(x)) for x in xs) + ')'


# ---------------------------------------------------------------------------
# Databases
# ---------------------------------------------------------------------------

class SetIndex:
    """The closure and the derived relations, kept with a fixed number of statements per step."""

    append = False                      # True: signed rows, summed by every read
    big = 'bigint'
    sizes_of = ('pair', 'node', 'ent')

    def __init__(self, ruleset=None):
        self.ruleset = ruleset
        self.statements = 0
        self.hook = lambda step: None   # tests and the crash run stop a write here
        if ruleset is not None:
            info = ruleset.schema_info
            if info.bridged_in_shapes or info.bridged_out_shapes:
                raise Unsupported('userset or object wildcards (bridge edges)')
            if any(p.scc is not None for p in ruleset.compiled.plans.values()):
                raise Unsupported('a recursive and / but not relation')
            if any(spec.kind == 'derived-userset' for p in ruleset.compiled.plans.values() for spec in p.leaves):
                raise Unsupported('a [T#P] restriction on an and / but not relation')
        self.connect()
        for name, cols in TEMPS.items():
            self.temp(name, cols.split())

    # -- what a dialect provides ------------------------------------------------------------
    def connect(self) -> None: ...
    def raw(self, q: str): ...

    def run(self, q: str) -> list:
        self.statements += 1
        return self.raw(q)

    def temp(self, name, cols):
        self.raw(f"create temporary table {name} ({', '.join(f'{c} {self.big}' for c in cols)})")

    def clear(self, *names):
        for n in names:
            self.run(f'delete from {n}')

    def begin(self):
        self.raw('begin')

    def commit(self):
        self.raw('commit')

    def rollback(self):
        self.raw('rollback')

    def cpu(self) -> float:
        return time.process_time()

    def io_mark(self) -> int:
        return int(Path('/proc/self/io').read_text().split('write_bytes: ')[1].split()[0])

    def settle(self) -> None:
        """What the database does later on its own account (checkpoint, merge), done now."""

    def compact(self) -> None: ...

    def create(self) -> None:
        self.raw('create table pair (way smallint not null, a integer not null, b integer not null, d integer not null, '
                 'p bigint not null, v smallint not null' + self.pair_tail)
        self.raw('create table ent (id integer not null, type text not null, name text not null)')
        self.raw('create table node (id integer not null, ent integer not null, type text not null, predicate text not null, '
                 'wildcard text not null)')

    def index_names(self):
        self.raw('create unique index ent_name on ent (name, type)')
        self.raw('create unique index node_ent on node (ent, predicate, wildcard)')

    pair_tail = ')'

    def open(self):
        got = self.raw('select max(id) from ent'), self.raw('select max(id) from node')
        self.top_ent, self.top_node = (int(g[0][0] or 0) for g in got)

    # -- reading ----------------------------------------------------------------------------
    def cur(self, ways: str, only: str, b_only: str = '', pending: bool = True) -> str:
        """The current pairs of ``ways`` whose ``a`` is in ``only``, this write's own changes included."""
        w = f'where way in ({ways}) and a in ({only})' + (f' and b in ({b_only})' if b_only else '')
        src = f'select way,a,b,d,p from pair {w}' + (f' union all select way,a,b,d,p from pend {w}' if pending else '')
        return f'(select way,a,b,sum(d) as d,sum(p) as p from ({src}) z group by way,a,b having sum(p) > 0)'

    def resolve(self, names) -> dict:
        """``{(type, name, predicate): id}``; a star is ``(type, '*', predicate)``."""
        names = list(names)
        got = self.run('select e.type,e.name,n.predicate,n.id from ent e join node n on n.ent = e.id where e.name in '
                       f'{lits(sorted({n for _, n, _ in names}))} and n.predicate in {lits(sorted({p for _, _, p in names}))}')
        return {(t, n, p): int(i) for t, n, p, i in got}

    def check_many(self, asks) -> list[bool]:
        """``asks``: ``(subject predicate, type, name, relation, object type, name)``, as ``WildcardIndex.check``. Two
        statements for any number of questions."""
        stars = {(q[1], '*', q[0]) for q in asks}
        ids = self.resolve({(q[1], q[2], q[0]) for q in asks} | {(q[4], q[5], q[3]) for q in asks} | stars)
        subj = {ids[k] for q in asks for k in ((q[1], q[2], q[0]), (q[1], '*', q[0])) if k in ids}
        objs = {ids[q[4], q[5], q[3]] for q in asks if (q[4], q[5], q[3]) in ids}
        if not subj or not objs:
            return [False] * len(asks)
        s, o = lits(sorted(subj)), lits(sorted(objs))
        got = {(int(w), int(a), int(b)) for w, a, b in self.run(
            f'select way,a,b from pair where way=0 and a in {s} and b in {o} group by way,a,b having sum(p)>0 union all '
            f'select way,a,b from pair where way in (2,3,4) and a in {o} and b in {s} group by way,a,b having sum(p)>0')}
        out = []
        for q in asks:
            si, oi, w = ids.get((q[1], q[2], q[0]), -1), ids.get((q[4], q[5], q[3]), -1), ids.get((q[1], '*', q[0]), -1)
            out.append((0, si, oi) in got or (0, w, oi) in got or (4, oi, si) in got
                       or ((2, oi, w) in got and (3, oi, si) not in got))
        return out

    def see(self, s_type: str, s_name: str, o_type: str, relation: str) -> set[str]:
        """Names of the ``o_type`` objects the person has ``relation`` on."""
        ids = self.resolve([(s_type, s_name, '...'), (s_type, '*', '...')])
        s, w = ids.get((s_type, s_name, '...'), -1), ids.get((s_type, '*', '...'), -1)
        c = lambda way, a: self.cur(way, a, pending=False)      # noqa: E731
        return {r[0] for r in self.run(
            f"select e.name from (select b from {c('0', f'{s},{w}')} x union all select b from {c('7', str(s))} x union all "
            f"select b from {c('5', str(w))} x where b not in (select b from {c('6', str(s))} y)) r join node n on n.id = r.b "
            f"join ent e on e.id = n.ent where n.type = {quote(o_type)} and n.predicate = {quote(relation)}")}

    def who(self, relation: str, o_type: str, o_name: str, s_type: str) -> tuple[set[str], bool, set[str]]:
        """``(names, everybody, names excepted from everybody)``."""
        o = self.resolve([(o_type, o_name, relation)]).get((o_type, o_name, relation), -1)
        got = self.run(f"select c.way,e.name from {self.cur('1,2,3', str(o), pending=False)} c join node n on n.id=c.b join ent e on "
                       f"e.id=n.ent where n.type={quote(s_type)} and n.predicate='...'")
        return ({n for w, n in got if w == 1 and n != '*'}, any(n == '*' and w in (1, 2) for w, n in got),
                {n for w, n in got if w == 3})

    # -- names ------------------------------------------------------------------------------
    def intern(self, keys) -> dict:
        """Ids of ``(type, name, predicate)``, new ones created."""
        keys = list(dict.fromkeys(keys))
        have = self.resolve(keys)
        missing = [k for k in keys if k not in have]
        if missing:
            ents = {(t, n): int(i) for i, t, n in self.run(
                f'select id,type,name from ent where name in {lits(sorted({n for _, n, _ in missing}))}')}
            fresh, nodes = [], []
            for t, n, p in missing:
                if (t, n) not in ents:
                    self.top_ent += 1
                    ents[t, n] = self.top_ent
                    fresh.append(f'({self.top_ent},{quote(t)},{quote(n)})')
                self.top_node += 1
                have[t, n, p] = self.top_node
                nodes.append(f"({self.top_node},{ents[t, n]},{quote(t)},{quote(p)},{quote('any' if n == '*' else '')})")
            if fresh:
                self.run('insert into ent (id,type,name) values ' + ','.join(fresh))
            self.run('insert into node (id,ent,type,predicate,wildcard) values ' + ','.join(nodes))
        return have

    def ensure(self, wanted: str, predicate: str) -> None:
        """Every entity ``wanted`` selects has its ``predicate`` node."""
        gone = self.run(f'select e.type,e.name from ent e where e.id in ({wanted}) and e.id not in '
                        f'(select ent from node where predicate = {quote(predicate)})')
        if gone:
            self.intern([(t, n, predicate) for t, n in gone])

    # -- writing ----------------------------------------------------------------------------
    def write(self, ops) -> None:
        """``[('add' | 'remove', (subject predicate, type, name, relation, object type, name))]``, one transaction."""
        self.begin()
        try:
            self.apply(ops)
            self.hook('before commit')
            self.commit()
        except BaseException:
            self.rollback()
            raise

    def apply(self, ops) -> None:
        from zanzibar.schema import Entity, RelationalTriple
        self.clear('pend')
        self.touched: set = set()
        edges = {1: {}, -1: {}}
        for op, (sp, st, sn, rel, ot, on) in ops:
            for x in self.ruleset.apply(RelationalTriple(Entity(st, sn), rel, Entity(ot, on), ... if sp == '...' else sp)):
                key = ((x.subject.type, x.subject.name, '...' if x.subject_predicate is ... else x.subject_predicate),
                       (x.object.type, x.object.name, x.relation))
                sign = 1 if op == 'add' else -1
                edges[sign][key] = edges[sign].get(key, 0) + sign
        ids = self.intern([k for e in edges.values() for pair in e for k in pair])
        for sign in (-1, 1):                # removals first: each batch alone keeps the graph free of cycles
            if edges[sign]:
                self.clear('n1')
                self.run('insert into n1 (s,o,d,v) values ' + ','.join(
                    f'({ids[s]},{ids[o]},{n},0)' for (s, o), n in edges[sign].items()))
                self.spread()
        self.hook('closure done, and / but not still old')
        for plan in sorted(self.ruleset.compiled.plans.values(), key=lambda p: p.stratum):
            self.derive(plan)
        self.run('insert into pend (way,a,b,d,p,v) values (9,0,0,0,1,0)')
        self.flush()

    def spread(self) -> None:
        """``n1`` holds changed direct edges, all of one sign. Every changed pair of the closure goes to ``pend``.

        With C the path counts, the empty path included, and N the change, the new counts are C + C T C, where
        T = N + N C N + N C N C N + ...: the only loop, one statement for each new edge a path can chain."""
        self.clear('k', 't', 'dl', 'anc', 'des')
        self.run(f"insert into k (a,b,p) select a,b,p from {self.cur('0', 'select o from n1', 'select s from n1')} c "
                 'union all select distinct o,o,1 from n1 where o in (select s from n1)')
        self.run('insert into t (s,o,p) select s,o,d from n1')
        if self.run('select count(*) from k')[0][0]:
            self.clear('f')
            self.run('insert into f (s,o,p) select s,o,d from n1')
            while True:
                if self.run('select count(*) from f join k on f.o=k.a and f.s=k.b')[0][0]:
                    raise ValueError('cycle')               # else the loop ends: no edge can come twice
                self.clear('f2')
                self.run('insert into f2 (s,o,p) select f.s,n1.o,sum(f.p*k.p*n1.d) from f join k on f.o=k.a join n1 on k.b=n1.s '
                         'group by f.s,n1.o')
                if not self.run('select count(*) from f2')[0][0]:
                    break
                self.run('insert into t (s,o,p) select s,o,p from f2')
                self.clear('f')
                self.run('insert into f (s,o,p) select s,o,p from f2')
        self.run(f"insert into anc (a,b,p) select a,b,p from {self.cur('1', 'select s from t')} c")
        self.run(f"insert into des (a,b,p) select a,b,p from {self.cur('0', 'select o from t')} c")
        self.run('insert into dl (s,o,d,p,v) select s,o,sum(d),sum(p),sum(v) from ('
                 'select s,o,d,0 as p,v from n1 union all select s,o,0,p,0 from t union all '
                 'select anc.b,t.o,0,anc.p*t.p,0 from t join anc on anc.a=t.s union all '
                 'select t.s,des.b,0,t.p*des.p,0 from t join des on des.a=t.o union all '
                 'select anc.b,des.b,0,anc.p*t.p*des.p,0 from t join anc on anc.a=t.s join des on des.a=t.o) z group by s,o')
        self.run('insert into pend (way,a,b,d,p,v) select 0,s,o,d,p,v from dl union all select 1,o,s,d,p,v from dl')
        self.touched |= {tuple(r) for r in self.run(
            'select distinct type,predicate from node where id in (select o from dl)')}

    def derive(self, plan) -> None:
        """Re-evaluate one ``and`` / ``but not`` relation for the (object, person) pairs whose inputs changed, as sets."""
        o_type, rel = plan.key
        leaves = list(enumerate(plan.leaf_nodes))
        same = [n.predicate if isinstance(n, PClosureLeaf) else n.relation for _, n in leaves if not isinstance(n, PDerivedTTU)]
        ttus = [(i, n) for i, n in leaves if isinstance(n, PDerivedTTU)]
        for _, n in ttus:
            if any((pt, n.target_rel) not in self.ruleset.compiled.tainted for pt in n.parent_types):
                raise Unsupported('a from-clause over parents where only some have an and / but not target')
        dirty = []
        if any((o_type, p) in self.touched for p in same):
            dirty.append(f"select n.ent, case when p.way = 2 or s.wildcard <> '' then 0 else p.b end from pend p join node n on n.id=p.a "
                         f"join node s on s.id=p.b where p.way in (1,2,3,4) and n.type={quote(o_type)} and n.predicate in {lits(same)}")
        for _, n in ttus:
            if any((pt, n.target_rel) in self.touched for pt in n.parent_types):
                parents = (f'select e.id from pend p join node n on n.id=p.a join node e on e.ent=n.ent where p.way in (1,2,3,4) and '
                           f"e.predicate='...' and n.type in {lits(n.parent_types)} and n.predicate={quote(n.target_rel)}")
                dirty.append(
                    f"select c.ent, case when p.way = 2 or s.wildcard <> '' then 0 else p.b end from pend p join node n on n.id=p.a "
                    f"join node s on s.id=p.b join node e on e.ent=n.ent and e.predicate='...' join {self.cur('0', parents)} l on l.a=e.id "
                    f'join node c on c.id=l.b where p.way in (1,2,3,4) and l.d > 0 and n.type in {lits(n.parent_types)} and '
                    f'n.predicate={quote(n.target_rel)} and c.type={quote(o_type)} and c.predicate={quote(n.tupleset_rel)}')
            if (o_type, n.tupleset_rel) in self.touched:
                dirty.append(f'select n.ent, 0 from pend p join node n on n.id=p.a where p.way=1 and n.type={quote(o_type)} and '
                             f'n.predicate={quote(n.tupleset_rel)}')
        if not dirty:
            return
        self.clear('dirty', 'kent', 'par', 'kn', 'm', 'ev', 'n1')
        self.run('insert into dirty (ent,s) ' + ' union '.join(dirty) if not self.append else
                 'insert into dirty (ent,s) ' + ' union distinct '.join(dirty))
        self.run('insert into kent (ent,whole) select ent, max(case when s=0 then 1 else 0 end) from dirty group by ent')
        if not self.run('select count(*) from kent')[0][0]:
            return
        self.ensure('select ent from kent', rel)
        for i, n in ttus:
            ts = f'select n.id from node n join kent k on k.ent=n.ent where n.predicate={quote(n.tupleset_rel)}'
            self.run(f"insert into par (ent,k,pent) select n.ent,{i},q.ent from {self.cur('1', ts)} l join node n on n.id=l.a join node q on "
                     f"q.id=l.b where l.d > 0 and q.predicate='...' and q.type in {lits(n.parent_types)}")
            if self.run("select count(*) from node where wildcard <> '' and ent in (select pent from par)")[0][0]:
                raise Unsupported('a stored T:* parent')
            self.ensure(f'select pent from par where k={i}', n.target_rel)
        kn = [f'select k.ent,k.whole,n.id,{OWN},1 from kent k join node n on n.ent=k.ent where n.predicate={quote(rel)}']
        for i, n in leaves:
            if isinstance(n, PDerivedTTU):
                kn.append(f'select k.ent,k.whole,n.id,{i},1 from kent k join par on par.ent=k.ent join node n on n.ent=par.pent where '
                          f'par.k={i} and n.predicate={quote(n.target_rel)}')
            else:
                plain = isinstance(n, PClosureLeaf)
                kn.append(f'select k.ent,k.whole,n.id,{i},{0 if plain else 1} from kent k join node n on n.ent=k.ent where '
                          f'n.predicate={quote(n.predicate if plain else n.relation)}')
        self.run('insert into kn (ent,whole,o,k,der) ' + ' union all '.join(kn))
        stars = "select id from node where wildcard <> ''"
        ttu_ks = lits([i for i, _ in ttus] or [-1])
        self.run(f"insert into m (ent,k,way,s) select kn.ent,kn.k,c.way,c.b from kn join {self.cur('1,2,3,4', 'select o from kn where whole=1')} c "
                 'on c.a=kn.o where kn.whole=1 union all '
                 f"select kn.ent,kn.k,c.way,c.b from kn join {self.cur('1,2,3,4', 'select o from kn where whole=0', f'select s from dirty union all {stars}')} c "
                 f'on c.a=kn.o where kn.whole=0 and (c.b in ({stars}) or (kn.ent,c.b) in (select ent,s from dirty)) union all '
                 f'select ent,k,1,o from kn where k in {ttu_ks} and (whole=1 or (ent,o) in (select ent,s from dirty))')
        number = {id(n): i for i, n in leaves}
        should, cover = self.formula(plan.tree, number, False), self.formula(plan.tree, number, True)
        flag = lambda name, way: ', '.join(         # noqa: E731
            f'max(case when k={i} and way in ({way}) then 1 else 0 end) as {name}{i}' for i, _ in leaves)
        own = lambda name, way: f'max(case when k={OWN} and way={way} then 1 else 0 end) as {name}'     # noqa: E731
        sg = (f"(select ent,s as w,{flag('s', '1,2')},{own('os', 2)} from m where way in (1,2) and s in ({stars}) group by ent,s)")
        g = (f"(select ent,s,{flag('p', '1,4')},{flag('n', '3')},{own('oe', 1)},{own('onn', 3)},{own('ou', 4)} from m where way in (1,3,4) "
             f'and s not in ({stars}) group by ent,s)')
        self.run(
            'insert into ev (ent,s,edge,neg,upos) select ent,s,we-oe,wn-onn,wu-ou from (select g.ent as ent,g.s as s,oe,onn,ou, '
            f"case when {should} and not ({cover}) and n.predicate='...' then 1 else 0 end as we, "
            f'case when ({cover}) and not {should} then 1 else 0 end as wn, '
            f"case when {should} and not ({cover}) and n.predicate<>'...' then 1 else 0 end as wu "
            f"from {g} g join node n on n.id=g.s left join (select id,type,predicate from node where wildcard <> '') w on w.type=n.type and "
            f'w.predicate=n.predicate left join {sg} sg on sg.ent=g.ent and sg.w=w.id) z where we<>oe or wn<>onn or wu<>ou')
        self.run(f'insert into ev (ent,s,edge,neg,upos) select ent,-w,ws-os,0,0 from (select ent,w,os,case when {cover} then 1 else 0 end as ws '
                 f'from {sg} sg) z where ws<>os')
        if not self.run('select count(*) from ev')[0][0]:
            return
        self.touched.add((o_type, rel))
        pub = f'(select ent,id from node where type={quote(o_type)} and predicate={quote(rel)})'
        res = []
        for col, there, back in (('neg', 3, 6), ('upos', 4, 7)):
            res += [f'select {there},o.id,e.s,0,e.{col},0 from ev e join {pub} o on o.ent=e.ent where e.s>0 and e.{col}<>0',
                    f'select {back},e.s,o.id,0,e.{col},0 from ev e join {pub} o on o.ent=e.ent where e.s>0 and e.{col}<>0']
        res += [f'select 2,o.id,-e.s,0,e.edge,0 from ev e join {pub} o on o.ent=e.ent where e.s<0',
                f'select 5,-e.s,o.id,0,e.edge,0 from ev e join {pub} o on o.ent=e.ent where e.s<0']
        self.run('insert into pend (way,a,b,d,p,v) ' + ' union all '.join(res))
        for sign in ('<', '>'):
            self.clear('n1')
            self.run(f'insert into n1 (s,o,d,v) select e.s,o.id,e.edge,e.edge from ev e join {pub} o on o.ent=e.ent where e.s>0 and '
                     f'e.edge {sign} 0')
            if self.run('select count(*) from n1')[0][0]:
                self.spread()

    def formula(self, node, number, star: bool) -> str:
        go = lambda n: self.formula(n, number, star)            # noqa: E731
        if isinstance(node, PUnion):
            return '(' + ' or '.join(map(go, node.children)) + ')'
        if isinstance(node, PIntersection):
            return '(' + ' and '.join(map(go, node.children)) + ')'
        if isinstance(node, PExclusion):
            return f'({go(node.base)} and not {go(node.subtract)})'
        if not isinstance(node, (PClosureLeaf, PDerivedComputed, PDerivedTTU)):
            raise Unsupported(type(node).__name__)
        i = number[id(node)]
        s = f'coalesce(s{i},0)=1'
        return f'({s})' if star else f'(p{i}=1 or ({s} and n{i}=0))'

    NET = 'select way,a,b,sum(d) as d,sum(p) as p,sum(v) as v from pend group by way,a,b having sum(d)<>0 or sum(p)<>0 or sum(v)<>0'

    def flush(self) -> None:
        """This write's net changes into ``pair``."""
        self.run(f'insert into pair (way,a,b,d,p,v) select way,a,b,d,p,v from ({self.NET}) z order by way,a,b')


class Duck(SetIndex):
    append = True

    def __init__(self, path, ruleset=None, threads=1, read_only=False):
        self.path, self.threads, self.read_only = Path(path), threads, read_only
        super().__init__(ruleset)

    def connect(self):
        import duckdb
        self.con = duckdb.connect(str(self.path), read_only=self.read_only, config=dict(threads=self.threads, memory_limit='2GB'))

    def raw(self, q):
        return self.con.execute(q).fetchall()

    def settle(self):
        self.raw('checkpoint')

    def compact(self):
        """Sorted again and summed, in a new file: a DuckDB file does not shrink."""
        self.raw('checkpoint')
        new = self.path.with_suffix('.new')
        new.unlink(missing_ok=True)
        self.raw(f"attach '{new}' as fresh")
        self.raw('create table fresh.pair as select way,a,b,sum(d)::integer as d,sum(p)::bigint as p,sum(v)::smallint as v from pair '
                 'group by way,a,b having sum(p)<>0 order by way,a,b')
        for t in ('ent', 'node'):
            self.raw(f'create table fresh.{t} as select * from {t} order by id')
        self.raw('create unique index ent_name on fresh.ent (name, type)')
        self.raw('create unique index node_ent on fresh.node (ent, predicate, wildcard)')
        self.raw('checkpoint fresh')
        self.raw('detach fresh')
        self.close()
        new.replace(self.path)
        self.__init__(self.path, self.ruleset, self.threads)
        self.open()

    def close(self):
        self.con.close()

    def size(self) -> dict:
        """The whole file, plus the write-ahead log."""
        wal = Path(f'{self.path}.wal')
        return dict(total=self.path.stat().st_size + (wal.stat().st_size if wal.exists() else 0))

    def rows(self, table, rows, cols):
        import pyarrow as pa
        src = pa.table({c: pa.array(v) for c, v in zip(cols, zip(*rows))})
        self.con.register('src', src)
        self.raw(f"insert into {table} select {','.join(cols)} from src")
        self.con.unregister('src')


class Lake(Duck):
    """DuckLake: pairs in Parquet files, the list of files (and very small inserts) in a PostgreSQL catalog. Many processes may write.

    Two inserts never conflict there, so two writers would each add pairs from an old picture of the graph. ``guarded``: every
    write also updates one row of ``turn``, which makes the second commit fail; ``write`` then starts again."""

    def __init__(self, dsn, files, ruleset=None, threads=1, guarded=True):
        self.dsn, self.files, self.guarded, self.retries = dsn, Path(files), guarded, 0
        super().__init__(files, ruleset, threads)

    def connect(self):
        import duckdb
        self.files.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(config=dict(threads=self.threads, memory_limit='2GB'))
        self.raw('load ducklake')
        self.raw('load postgres')
        self.raw(f"attach 'ducklake:postgres:{self.dsn}' as lake (data_path '{self.files}/')")
        self.raw('use lake')

    def create(self):
        self.raw("call lake.set_option('parquet_compression', 'zstd')")
        super().create()
        self.raw('create or replace table turn (n bigint)')
        self.raw('insert into turn values (0)')

    def index_names(self): ...              # DuckLake has no unique indexes

    def write(self, ops):
        import duckdb
        for _ in range(100):
            try:
                self.begin()
                if self.guarded:
                    self.open()             # ids another process gave out since
                    self.raw('update turn set n = n + 1')
                self.apply(ops)
                self.hook('before commit')
                return self.commit()
            except duckdb.TransactionException:
                self.retries += 1
                try:
                    self.rollback()
                except duckdb.TransactionException:
                    pass                    # the failed commit already ended it
            except BaseException:
                self.rollback()
                raise
        raise RuntimeError('100 conflicts in a row')

    def cpu(self):
        return time.process_time() + server_cpu(self.dsn)

    def io_mark(self):
        return SetIndex.io_mark(self) + server_written(self.dsn)

    def settle(self):
        self.raw("call ducklake_flush_inlined_data('lake')")
        self.raw("call ducklake_merge_adjacent_files('lake')")
        self.raw("call ducklake_expire_snapshots('lake', older_than => now())")
        self.raw("call ducklake_cleanup_old_files('lake', cleanup_all => true)")
        server_checkpoint(self.dsn)

    def compact(self):
        """Sorted again and summed."""
        self.begin()
        self.raw('create table fresh as select way,a,b,sum(d)::integer as d,sum(p)::bigint as p,sum(v)::smallint as v from pair '
                 'group by way,a,b having sum(p)<>0 order by way,a,b')
        self.raw('drop table pair')
        self.raw('alter table fresh rename to pair')
        self.commit()
        self.settle()

    def size(self):
        import psycopg2
        con = psycopg2.connect(self.dsn)
        cur = con.cursor()
        cur.execute("select sum(pg_total_relation_size(oid)) from pg_class where relkind='r' and relname like 'ducklake%'")
        catalog = int(cur.fetchone()[0])
        con.close()
        files = [f.stat().st_size for f in self.files.rglob('*.parquet')]
        return dict(total=sum(files) + catalog, files=sum(files), n_files=len(files), catalog=catalog)


def server_pids(dsn) -> list[int]:
    """The processes of a PostgreSQL server on this machine."""
    if dsn not in server_pids.top:
        import psycopg2
        con = psycopg2.connect(dsn)
        server_pids.top[dsn] = int(Path(f'/proc/{con.get_backend_pid()}/stat').read_text().rsplit(')', 1)[1].split()[1])
        con.close()
    top = server_pids.top[dsn]
    return [top] + [int(x) for x in Path(f'/proc/{top}/task/{top}/children').read_text().split()]


server_pids.top = {}


def server_written(dsn) -> int:
    """Bytes every process of the server sent to disk: log and data files, as ``write_bytes`` counts them for the others."""
    out = 0
    for pid in server_pids(dsn):
        try:
            out += int(Path(f'/proc/{pid}/io').read_text().split('write_bytes: ')[1].split()[0])
        except FileNotFoundError:
            pass
    return out


def server_cpu(dsn) -> float:
    """CPU of every client connection's process and the parent, ended ones included."""
    top, *rest = server_pids(dsn)
    f = Path(f'/proc/{top}/stat').read_text().rsplit(')', 1)[1].split()
    ticks = sum(map(int, f[11:15]))
    for pid in rest:
        try:
            f = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        except FileNotFoundError:
            continue
        ticks += int(f[11]) + int(f[12])
    return ticks / os.sysconf('SC_CLK_TCK')


def server_checkpoint(dsn) -> None:
    import psycopg2
    con = psycopg2.connect(dsn)
    con.autocommit = True
    con.cursor().execute('checkpoint')
    con.close()


class Lite(SetIndex):
    pair_tail = ', primary key (way, a, b)) without rowid'

    def __init__(self, path, ruleset=None):
        self.path = Path(path)
        super().__init__(ruleset)

    def connect(self):
        self.con = sqlite3.connect(str(self.path), isolation_level=None)
        for p in ('journal_mode=wal', 'synchronous=full', 'cache_size=-262144', 'temp_store=memory'):
            self.con.execute(f'pragma {p}')

    def raw(self, q):
        return self.con.execute(q).fetchall()

    def begin(self):
        self.raw('begin immediate')

    def flush(self):
        self.run(f'insert into pair (way,a,b,d,p,v) select way,a,b,d,p,v from ({self.NET}) z where true order by way,a,b '
                 'on conflict (way,a,b) do update set d=pair.d+excluded.d, p=pair.p+excluded.p, v=pair.v+excluded.v')
        self.run('delete from pair where (way,a,b) in (select way,a,b from pend where p<0) and p=0')

    def settle(self):
        self.raw('pragma wal_checkpoint(truncate)')

    def compact(self):
        self.raw('vacuum')
        self.settle()

    def close(self):
        self.con.close()

    def size(self):
        got = dict(self.raw('select name, sum(pgsize) from dbstat group by name'))
        pair = got.get('pair', 0)
        return dict(total=self.path.stat().st_size, pair=pair, names=sum(v for k, v in got.items() if k.startswith(('ent', 'node'))))

    def rows(self, table, rows, cols):
        self.con.executemany(f"insert into {table} ({','.join(cols)}) values ({','.join('?' * len(cols))})", rows)


class Pg(Lite):
    pair_tail = ', primary key (way, a, b))'

    def __init__(self, dsn, ruleset=None):
        self.dsn = dsn
        SetIndex.__init__(self, ruleset)

    def connect(self):
        import psycopg2
        self.con = psycopg2.connect(self.dsn)
        self.con.autocommit = True
        self.cursor = self.con.cursor()
        self.pid = self.con.get_backend_pid()

    def raw(self, q):
        self.cursor.execute(q)
        return self.cursor.fetchall() if self.cursor.description else []

    def begin(self):
        self.raw('begin')

    def cpu(self):
        f = Path(f'/proc/{self.pid}/stat').read_text().rsplit(')', 1)[1].split()
        return time.process_time() + (int(f[11]) + int(f[12])) / os.sysconf('SC_CLK_TCK')

    def io_mark(self):
        return server_written(self.dsn)

    def run(self, q):
        out = super().run(q)
        name = q.split(None, 3)[2] if q.startswith('insert into ') else ''
        if name in TEMPS:                   # without statistics PostgreSQL plans a scan of the whole table
            self.raw(f'analyze {name}')
        return out

    def clear(self, *names):
        self.run(f"truncate {', '.join(names)}")

    def settle(self):
        server_checkpoint(self.dsn)

    def compact(self):
        for t in self.sizes_of:
            self.raw(f'vacuum (full, analyze) {t}')
            self.raw(f'vacuum {t}')

    def size(self):
        got = {t: int(self.raw(f"select pg_total_relation_size('{t}')")[0][0]) for t in self.sizes_of}
        return dict(total=sum(got.values()), pair=got['pair'], names=got['ent'] + got['node'])

    def rows(self, table, rows, cols):
        import io
        text = io.StringIO('\n'.join('\t'.join(map(str, r)) for r in rows) + '\n')
        self.cursor.copy_expert(f"copy {table} ({','.join(cols)}) from stdin", text)


class Click(SetIndex):
    """ClickHouse. No transaction: names first (harmless alone), then ONE insert into ``pair``, the watermark in it."""

    append, big = True, 'Int64'

    def __init__(self, port, ruleset=None, pid=None, fsync=True, database='default'):
        self.port, self.pid, self.fsync, self.database = int(port), pid, fsync, database
        super().__init__(ruleset)

    def connect(self):
        import clickhouse_connect
        self.con = clickhouse_connect.get_client(
            host='127.0.0.1', port=self.port, database=self.database, session_id=uuid.uuid4().hex, settings=dict(
                max_threads=1, max_insert_threads=1, max_memory_usage=2_000_000_000, join_use_nulls=1, prefer_column_name_to_alias=1,
                max_query_size=10_000_000, async_insert=0))

    def raw(self, q):
        head = q.lstrip().split(None, 1)[0].lower()
        if head in ('select', 'with'):
            return self.con.query(q).result_rows
        self.con.command(q)
        return []

    def temp(self, name, cols):
        self.raw(f"create temporary table {name} ({', '.join(f'{c} Int64' for c in cols)}) engine = Memory")

    def clear(self, *names):
        for n in names:
            self.run(f'truncate table {n}')

    def begin(self): ...
    def commit(self): ...
    def rollback(self): ...

    def create(self):
        safe = ', fsync_after_insert=1, fsync_part_directory=1' if self.fsync else ''
        self.raw('create table pair (way UInt8 codec(ZSTD), a UInt32 codec(Delta,ZSTD), b UInt32 codec(Delta,ZSTD), d Int32 codec(ZSTD), '
                 f'p Int64 codec(ZSTD), v Int16 codec(ZSTD)) engine = SummingMergeTree order by (way,a,b) settings index_granularity=8192{safe}')
        self.raw(f'create table ent (id UInt32, type LowCardinality(String), name String) engine=MergeTree order by (name,type) settings index_granularity=8192{safe}')
        self.raw('create table node (id UInt32, ent UInt32, type LowCardinality(String), predicate LowCardinality(String), '
                 f'wildcard LowCardinality(String)) engine=MergeTree order by (ent,predicate) settings index_granularity=8192{safe}')

    def index_names(self): ...

    def _proc(self, file):
        return Path(f'/proc/{self.pid}/{file}').read_text()

    def cpu(self):
        f = self._proc('stat').rsplit(')', 1)[1].split()
        return time.process_time() + (int(f[11]) + int(f[12])) / os.sysconf('SC_CLK_TCK')

    def io_mark(self):
        return int(self._proc('io').split('write_bytes: ')[1].split()[0])

    def compact(self):
        for t in self.sizes_of:
            self.raw(f'optimize table {t} final')

    settle = compact

    def close(self):
        self.con.close()

    def size(self):
        got = dict(self.raw("select table, sum(bytes_on_disk) from system.parts where active and database=currentDatabase() group by table"))
        return dict(total=sum(got.values()), pair=got.get('pair', 0), names=got.get('ent', 0) + got.get('node', 0),
                    parts=int(self.raw("select count() from system.parts where active and table='pair' and database=currentDatabase()")[0][0]))

    def rows(self, table, rows, cols):
        self.con.insert(table, rows, column_names=cols)


def open_db(db: str, d: Path, ruleset=None) -> SetIndex:
    if db == 'duckdb':
        return Duck(d / 'set.duckdb', ruleset)
    if db == 'sqlite':
        return Lite(d / 'set.sqlite', ruleset)
    if db.startswith('pg:'):
        return Pg(db[3:], ruleset)
    if db.startswith('lake:'):
        return Lake(db[5:], d / 'lake', ruleset)
    _, port, pid, name = db.split(':')
    return Click(port, ruleset, int(pid), database=name)


# ---------------------------------------------------------------------------
# Worlds built by the shipped index
# ---------------------------------------------------------------------------

def jira_rules():
    from benchmarks.atlassian_scale_gen import schema_text
    from zanzibar.schema import parse_openfga_schema
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return parse_openfga_schema(schema_text('jira'))


def shipped_state(con) -> tuple[list, list, list]:
    """``(entities, nodes, pair rows)`` of the shipped index in the sqlite3 connection ``con``."""
    nodes = con.execute("select id,type,name,predicate,wildcard from zanzibar_node where store_id='gidx' order by id").fetchall()
    ents: dict = {}
    for _, t, n, _, _ in nodes:
        ents.setdefault((t, n), len(ents) + 1)
    star = {(t, p): i for i, t, n, p, w in nodes if w == 'any'}
    pairs = []
    for s, o, d, p, v in con.execute('select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge '
                                     "where store_id='gidx'"):
        pairs += [(0, s, o, d, p, v), (1, o, s, d, p, v)]
    for o, stars, neg, upos in con.execute("select object_node_id,stars,neg,upos from zanzibar_residue where store_id='gidx'"):
        for way, back, ids in ((2, 5, [star[tuple(x)] for x in json.loads(stars)]), (3, 6, json.loads(neg)), (4, 7, json.loads(upos))):
            for s in ids:
                pairs += [(way, o, s, 0, 1, 0), (back, s, o, 0, 1, 0)]
    pairs.sort()
    return [(i, t, n) for (t, n), i in ents.items()], [(i, ents[t, n], t, p, w) for i, t, n, p, w in nodes], pairs


def load(ix: SetIndex, base: Path) -> None:
    con = sqlite3.connect(f'file:{base}?mode=ro', uri=True)
    ents, nodes, pairs = shipped_state(con)
    con.close()
    for t in ix.sizes_of:
        ix.raw(f"drop table if exists {t}")
    ix.create()
    ix.begin()
    ix.rows('ent', ents, ['id', 'type', 'name'])
    ix.rows('node', nodes, ['id', 'ent', 'type', 'predicate', 'wildcard'])
    for i in range(0, len(pairs), 1_000_000):
        ix.rows('pair', pairs[i:i + 1_000_000], ['way', 'a', 'b', 'd', 'p', 'v'])
    ix.commit()
    ix.index_names()
    ix.compact()
    ix.open()


def named(ents, nodes, pairs) -> dict:
    """The state by name, so that two indexes with different ids can be compared."""
    ent = {int(i): (t, n) for i, t, n in ents}
    name = {int(i): (*ent[int(e)], p) for i, e, _, p, _ in nodes}
    return {(int(w), name[int(a)], name[int(b)]): (int(d), int(p), int(v)) for w, a, b, d, p, v in pairs if int(w) != 9}


def state_of(ix: SetIndex) -> dict:
    return named(ix.raw('select id,type,name from ent'), ix.raw('select id,ent,type,predicate,wildcard from node'),
                 ix.raw('select way,a,b,sum(d),sum(p),sum(v) from pair group by way,a,b having sum(p)<>0 or sum(d)<>0 or sum(v)<>0'))


def assert_same(ix: SetIndex, shipped: Path) -> int:
    con = sqlite3.connect(shipped)
    want = named(*shipped_state(con))
    con.close()
    got = state_of(ix)
    if got != want:
        wrong = sorted(k for k in got.keys() | want.keys() if got.get(k) != want.get(k))
        raise AssertionError(f'{len(wrong)} of {len(want)} facts differ; first {wrong[0]}: set form {got.get(wrong[0])}, shipped {want.get(wrong[0])}')
    return len(want)


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------

def spread_of(xs) -> list:
    """``[median, lowest, highest]``."""
    return [round(statistics.median(xs), 6), round(min(xs), 6), round(max(xs), 6)]


def timed(f, cpu, reps: int = 7) -> dict:
    wall, busy = [], []
    for _ in range(reps):
        c, t = cpu(), time.perf_counter()
        f()
        wall.append(time.perf_counter() - t)
        busy.append(cpu() - c)
    return dict(wall=spread_of(wall), cpu=spread_of(busy))


def questions(base: Path, seed: int = 7) -> dict:
    con = sqlite3.connect(f'file:{base}?mode=ro', uri=True)
    r = random.Random(seed)
    users = sorted(x for x, in con.execute("select distinct name from zanzibar_node where type='user' and predicate='...' and name<>'*'"))
    tickets = sorted(x for x, in con.execute("select distinct name from zanzibar_node where type='ticket' and predicate='can_view'"))
    con.close()
    asks = [('...', 'user', r.choice(users), 'can_view', 'ticket', r.choice(tickets)) for _ in range(1000)]
    return dict(asks=asks, users=r.sample(users, 7), tickets=r.sample(tickets, 7))


def write_plan(base: Path) -> list:
    """The routine writes recorded beside the world: ``[(kind, ops)]``, the first of each kind first."""
    rec = json.loads((base.parent / 'build.json').read_text())
    return [(w['kind'], [(op, tuple(raw)) for op, raw in w['ops']]) for w in rec['writes']]


def back(ops) -> list:
    return [('remove' if op == 'add' else 'add', raw) for op, raw in reversed(ops)]


def small_writes(base: Path, n: int = 200, seed: int = 5) -> list:
    """``n`` writes in the mix of a working day: issues, assignees, team members in and out."""
    con = sqlite3.connect(f'file:{base}?mode=ro', uri=True)
    r = random.Random(seed)
    rows = {x for x in con.execute('select subject_predicate,subject_type,subject_name,relation,object_type,object_name from zanzibar_relation_tuple')}
    con.close()
    users = sorted({x[2] for x in rows if x[1] == 'user' and x[2] != '*'})
    projects = sorted({x[2] for x in rows if x[3] == 'project'})
    tickets = sorted({x[5] for x in rows if x[3] == 'project'})
    groups = sorted({x[5] for x in rows if x[3] == 'member' and x[4] == 'group'})
    out = []
    while len(out) < n:
        k = r.random()
        if k < .4:
            t = f'NW{len(out)}'
            ops = [('add', ('...', 'project', r.choice(projects), 'project', 'ticket', t)), ('add', ('...', 'user', r.choice(users), 'reporter', 'ticket', t))]
        elif k < .7:
            x = ('...', 'user', r.choice(users), 'assignee', 'ticket', r.choice(tickets))
            ops = [('remove' if x in rows else 'add', x)]
        else:
            x = ('...', 'user', r.choice(users), 'member', 'group', r.choice(groups))
            ops = [('remove' if x in rows else 'add', x)]
        for op, x in ops:
            (rows.add if op == 'add' else rows.discard)(x)
        out.append(ops)
    return out


def shipped_writer(path: Path | str, rules, sync: str = 'FULL'):
    """``(apply(ops), session, engine)`` of the shipped index, checks of its own invariants off."""
    from sqlalchemy import event
    from sqlmodel import Session, create_engine
    from benchmarks.atlassian_scale_bench import Writer
    from zanzibar.graphindex.processor import DeltaProcessor
    from zanzibar.store.schema_io import open_graph_index
    pg = isinstance(path, str)
    eng = create_engine(path if pg else f'sqlite:///{path}')
    if not pg:
        @event.listens_for(eng, 'connect')
        def _pragma(dbapi, _):
            for p in ('journal_mode=wal', f'synchronous={sync}', 'cache_size=-262144'):
                dbapi.execute(f'pragma {p}')
    sess = Session(eng)
    widx, _ = open_graph_index(sess, 'gidx', ruleset=rules)
    return Writer('graph', widx, sess, rules, DeltaProcessor(widx, rules.compiled)), sess, eng


TINY = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type project
  relations
    define dev: [user, group#member]
    define flag: [user:*]
    define gone: [user, user:*]
    define viewer: (dev and flag) but not gone
type ticket
  relations
    define project: [project]
    define extra: [user, group#member, user:*]
    define blocked: [user, user:*]
    define can_view: (viewer from project or extra) but not blocked
    define can_edit: can_view and extra
'''


def tiny_rules():
    from zanzibar.schema import parse_openfga_schema
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return parse_openfga_schema(TINY)


def tiny_op(r: random.Random, rows: set):
    u, g = lambda: f'u{r.randrange(5)}', lambda: f'g{r.randrange(4)}'       # noqa: E731
    p, t = f'p{r.randrange(2)}', f't{r.randrange(3)}'
    who = lambda: ('...', 'user', u()) if r.random() < .6 else ('member', 'group', g())     # noqa: E731
    star = lambda s: ('...', 'user', '*') if r.random() < .3 else s                         # noqa: E731
    x = r.choice([lambda: (*who(), 'member', 'group', g()), lambda: (*who(), 'dev', 'project', p), lambda: ('...', 'user', '*', 'flag', 'project', p),
                  lambda: (*star(('...', 'user', u())), 'gone', 'project', p), lambda: ('...', 'project', p, 'project', 'ticket', t),
                  lambda: (*star(who()), 'extra', 'ticket', t), lambda: (*star(('...', 'user', u())), 'blocked', 'ticket', t)])()
    return ('remove' if x in rows else 'add'), x


def history(make, seed: int, n: int, workdir: Path, every: int = 1) -> int:
    """A random history through the shipped index and the set form; every fact compared after each ``every`` writes."""
    from sqlmodel import Session, SQLModel, create_engine
    from zanzibar.graphindex.models import IndexStore
    from zanzibar.graphindex.core import AdmissionRejected
    from zanzibar.store import build_index
    from benchmarks.atlassian_scale_bench import seed as seed_db
    rules, r, rows, seen = tiny_rules(), random.Random(seed), set(), 0
    path = workdir / 'shipped.sqlite'
    eng = create_engine(f'sqlite:///{path}')
    SQLModel.metadata.create_all(eng)
    first = {('...', 'user', 'u0', 'member', 'group', 'g0')}
    seed_db(eng, 'src', TINY, sorted(first))
    with Session(eng) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        build_index(s, 'src', index_store_id='gidx', bulk=True)
        s.commit()
        assert s.get(IndexStore, 'gidx') is not None
    eng.dispose()
    rows |= first
    ix = make(rules)
    load(ix, path)
    writer, sess, eng = shipped_writer(path, rules, 'OFF')
    done = 0
    while done < n:
        ops, after = [], set(rows)
        a, b = r.sample(range(4), 2)
        chain = [('...', 'user', f'u{r.randrange(5)}', 'member', 'group', f'g{a}'), ('member', 'group', f'g{a}', 'member', 'group', f'g{b}'),
                 ('member', 'group', f'g{b}', 'dev', 'project', f'p{r.randrange(2)}')]      # one path through three changed edges
        for x in chain if r.random() < .25 else [None] * r.choice((1, 1, 2, 4)):
            op, x = ('remove' if x in after else 'add', x) if x else tiny_op(r, after)
            if any(y == x for _, y in ops):
                continue
            (after.add if op == 'add' else after.discard)(x)
            ops.append((op, x))
        ops.sort(key=lambda z: z[0], reverse=True)      # removals first, as the set form does
        try:
            writer.apply(ops)
        except (AdmissionRejected, ValueError) as e:
            assert 'cycle' in str(e), e
            sess.rollback()
            try:
                ix.write(ops)
            except ValueError as e2:
                assert 'cycle' in str(e2), e2
            else:
                raise AssertionError(f'the shipped index refused a cycle, the set form took it: {ops}')
            continue
        ix.write(ops)
        rows, done = after, done + 1
        if done % every == 0:
            seen += assert_same(ix, path)
    sess.close()
    eng.dispose()
    history.last = ix, rows
    return seen


def pg_copy(base: Path, dsn: str) -> None:
    """Every table of a world on SQLite, on PostgreSQL."""
    import io
    import psycopg2
    from sqlmodel import SQLModel, create_engine
    import zanzibar.store.models, zanzibar.setengine.models, zanzibar.graphindex.models   # noqa: F401, E401
    eng = create_engine(dsn)
    SQLModel.metadata.drop_all(eng)
    SQLModel.metadata.create_all(eng)
    src = sqlite3.connect(f'file:{base}?mode=ro', uri=True)
    con = psycopg2.connect(dsn.replace('+psycopg2', ''))
    cur = con.cursor()
    for t in SQLModel.metadata.sorted_tables:
        cols = [c.name for c in t.columns]
        if not src.execute('select 1 from sqlite_schema where name=?', (t.name,)).fetchone():
            continue
        flags = [i for i, c in enumerate(t.columns) if str(c.type) == 'BOOLEAN']
        rows = src.execute(f"select {','.join(cols)} from {t.name}")
        while chunk := rows.fetchmany(100_000):
            buf = io.StringIO()
            for row in chunk:
                row = list(row)
                for i in flags:
                    row[i] = bool(row[i])
                buf.write('\t'.join('\\N' if x is None else str(x).replace('\\', '\\\\').replace('\t', '\\t').replace('\n', '\\n') for x in row) + '\n')
            buf.seek(0)
            cur.copy_expert(f"copy {t.name} ({','.join(cols)}) from stdin", buf)
        if 'id' in cols and str(t.columns['id'].type) == 'INTEGER':
            cur.execute(f"select setval(pg_get_serial_sequence('{t.name}','id'), (select coalesce(max(id),1) from {t.name}))")
    con.commit()
    con.autocommit = True
    cur.execute('vacuum analyze')
    con.close()
    eng.dispose()


def run_writes(apply, cpu, io, settle, base: Path, reps: int = 5, kinds=()) -> list:
    """Each write and then its reverse, ``reps`` times, so that every write starts from the same state."""
    out = []
    for kind, ops in write_plan(base)[:4]:
        if kinds and kind not in kinds:
            continue
        got: dict = {'do': ([], [], []), 'undo': ([], [], [])}
        for _ in range(reps):
            for step, todo in (('do', ops), ('undo', back(ops))):
                a, c, t = io(), cpu(), time.perf_counter()
                apply(todo)
                for xs, x in zip(got[step], (time.perf_counter() - t, cpu() - c, io() - a)):
                    xs.append(x)
        settle()
        apply(ops)
        a = io()
        settle()
        later = io() - a
        apply(back(ops))
        for step, (wall, busy, wrote) in got.items():
            out.append(dict(kind=kind, step=step, wall=spread_of(wall), cpu=spread_of(busy), bytes=spread_of(wrote)))
            if step == 'do':
                out[-1]['settle_bytes'] = later
            print(json.dumps(out[-1]), flush=True)
    return out


def plain(url: str) -> str:
    return url.replace('+psycopg2', '')


def turns(base: Path, d: Path, dbs: list, rounds: int = 5) -> dict:
    """CPU and wall seconds, ``[median, lowest, highest]``: every database answers every question once per round."""
    rules, q, jobs, undo = jira_rules(), questions(base), {}, {}
    plan = write_plan(base)[:4]
    for db in dbs:
        if db.startswith('today'):
            url = db[6:]
            path = d / 'today.sqlite'
            if not url:
                shutil.copyfile(base, path)
            w, sess, _ = shipped_writer(url or path, rules)
            pid = sess.connection().connection.driver_connection.get_backend_pid() if url else None
            cpu = (lambda pid=pid: Pg.cpu(type('x', (), dict(pid=pid)))) if url else time.process_time
            job = dict(check_1=lambda k, w=w: [w.be.check(*a) for a in q['asks'][20 * k:][:20]],
                       check_100=lambda k, w=w: [w.be.check(*a) for a in q['asks'][100 * k:][:100]],
                       check_1000=lambda k, w=w: [w.be.check(*a) for a in q['asks']],
                       see=lambda k, w=w: w.be._forward_names('...', 'user', q['users'][k % 7], 'ticket', 'can_view'),
                       who=lambda k, w=w: w.be._reverse_names('can_view', 'ticket', q['tickets'][k % 7], 'user', '...'))
        else:
            ix = open_db(db, d, rules)
            ix.open()
            cpu = ix.cpu
            job = dict(check_1=lambda k, i=ix: [i.check_many([a]) for a in q['asks'][20 * k:][:20]],
                       check_100=lambda k, i=ix: i.check_many(q['asks'][100 * k:][:100]),
                       check_1000=lambda k, i=ix: i.check_many(q['asks']), see=lambda k, i=ix: i.see('user', q['users'][k % 7], 'ticket', 'can_view'),
                       who=lambda k, i=ix: i.who('can_view', 'ticket', q['tickets'][k % 7], 'user'))
            for kind, ops in plan:
                job[kind] = lambda k, i=ix, ops=ops: i.write(ops)
                undo[kind, db] = lambda i=ix, ops=ops: i.write(back(ops))       # at once, or the next round adds what is there
        jobs[db] = job, cpu
    out: dict = {}
    for name in jobs[dbs[-1]][0]:
        for k in range(rounds + 1):         # round 0 warms up
            for db, (job, cpu) in jobs.items():
                if name in job:
                    c, t = cpu(), time.perf_counter()
                    job[name](k)
                    n = 20 if name == 'check_1' else 1
                    took = (cpu() - c) / n, (time.perf_counter() - t) / n
                    if k:
                        out.setdefault((name, db), []).append(took)
                    if (name, db) in undo:
                        undo[name, db]()
    for (name, db), xs in out.items():
        print(json.dumps(dict(what=name, db=db.split(':')[0] + ('-pg' if db.startswith('today:') else ''), cpu=spread_of([x[0] for x in xs]),
                              wall=spread_of([x[1] for x in xs]))), flush=True)
    return out


def main(argv) -> None:
    cmd, *rest = argv
    if cmd == 'history':
        db, seed, n = rest
        d = Path(tempfile.mkdtemp())
        make = lambda rules: open_db(db, d, rules)      # noqa: E731
        print(json.dumps(dict(db=db.split(':')[0], seed=seed, writes=int(n), facts_compared=history(make, int(seed), int(n), d))))
        shutil.rmtree(d)
        return
    base, d, db = Path(rest[0]), Path(rest[1]), rest[2]
    d.mkdir(parents=True, exist_ok=True)
    rules = jira_rules()
    if cmd == 'turns':
        turns(base, d, rest[2:])
    elif cmd == 'load':
        ix = open_db(db, d, rules)
        load(ix, base)
        print(json.dumps(dict(db=db.split(':')[0], size=ix.size())))
    elif cmd == 'reads':
        ix = open_db(db, d, rules)
        q = questions(base)
        box = [ix]

        def jobs():
            t = iter(range(10**9))
            i = box[0]
            return dict(check_1=lambda: i.check_many(q['asks'][next(t) % 1000:][:1]), check_100=lambda: i.check_many(q['asks'][:100]),
                        check_1000=lambda: i.check_many(q['asks']), see=lambda: i.see('user', q['users'][next(t) % 7], 'ticket', 'can_view'),
                        who=lambda: i.who('can_view', 'ticket', q['tickets'][next(t) % 7], 'user'))

        def reopen():
            box[0].close()
            box[0] = open_db(db, d, rules)
            return jobs()
        print(json.dumps(read_report(jobs, reopen, lambda: box[0].cpu())))
        i = box[0]
        print(json.dumps(dict(answers=answers_digest(i.check_many(q['asks']), [sorted(i.see('user', u, 'ticket', 'can_view')) for u in q['users']]))))
    elif cmd == 'writes':
        ix = open_db(db, d, rules)
        ix.open()
        run_writes(ix.write, ix.cpu, ix.io_mark, ix.settle, base, reps=int(rest[3]) if len(rest) > 3 else 5, kinds=rest[4:])
    elif cmd == 'churn':
        ix = open_db(db, d, rules)
        ix.open()
        size = dict(before=ix.size())
        a, t, c = ix.io_mark(), time.perf_counter(), ix.cpu()
        for ops in small_writes(base):
            ix.write(ops)
        size.update(wall=round(time.perf_counter() - t, 2), cpu=round(ix.cpu() - c, 2), wrote=ix.io_mark() - a, after=ix.size(), statements=ix.statements)
        ix.settle()
        size['settled'] = ix.size()
        a = ix.io_mark()
        t = time.perf_counter()
        ix.compact()
        size.update(compact_s=round(time.perf_counter() - t, 2), compacted=ix.size())
        print(json.dumps(size))
    elif cmd in ('today-reads', 'today-writes', 'today-churn'):
        pg = db != 'sqlite'
        work = d / 'today.sqlite'
        if not pg:
            shutil.copyfile(base, work)
        writer, sess, eng = shipped_writer(db if pg else work, rules)
        pid = sess.connection().connection.driver_connection.get_backend_pid() if pg else None
        cpu = (lambda: Pg.cpu(type('x', (), dict(pid=pid)))) if pg else time.process_time
        sess.commit()
        if cmd == 'today-reads':
            q = questions(base)
            box = [(writer.be, sess, eng)]

            def jobs():
                t = iter(range(10**9))
                w = box[0][0]
                return dict(check_1=lambda: w.check(*q['asks'][next(t) % 1000]), check_100=lambda: [w.check(*a) for a in q['asks'][:100]],
                            check_1000=lambda: [w.check(*a) for a in q['asks']],
                            see=lambda: w._forward_names('...', 'user', q['users'][next(t) % 7], 'ticket', 'can_view'),
                            who=lambda: w._reverse_names('can_view', 'ticket', q['tickets'][next(t) % 7], 'user', '...'))

            def reopen():
                box[0][1].close()
                box[0][2].dispose()
                wr, s, e = shipped_writer(db if pg else work, rules)
                nonlocal pid
                pid = s.connection().connection.driver_connection.get_backend_pid() if pg else None
                box[0] = (wr.be, s, e)
                return jobs()
            print(json.dumps(read_report(jobs, reopen, cpu)))
            w = box[0][0]
            print(json.dumps(dict(answers=answers_digest([w.check(*a) for a in q['asks']],
                                                         [sorted(w._forward_names('...', 'user', u, 'ticket', 'can_view')[0]) for u in q['users']]))))
        elif cmd == 'today-writes':
            def io():
                return server_written(plain(db)) if pg else SetIndex.io_mark(None)

            def settle():
                if pg:
                    return server_checkpoint(plain(db))
                sess.commit()
                with eng.connect() as c:
                    c.exec_driver_sql('pragma wal_checkpoint(truncate)')
            run_writes(writer.apply, cpu, io, settle, base, reps=int(rest[3]) if len(rest) > 3 else 5, kinds=rest[4:])
        else:
            t, c = time.perf_counter(), cpu()
            for ops in small_writes(base):
                writer.apply(ops)
            print(json.dumps(dict(wall=round(time.perf_counter() - t, 1), cpu=round(cpu() - c, 1), bytes=work.stat().st_size if not pg else None)))
    else:
        raise SystemExit(__doc__)


def answers_digest(checks, sees) -> str:
    import hashlib
    return f'{sum(checks)} of {len(checks)} allowed, {sum(map(len, sees))} seen, ' + hashlib.sha256(repr((list(map(bool, checks)), sees)).encode()).hexdigest()[:12]


def read_report(jobs, reopen, cpu) -> dict:
    """Warm: median, lowest, highest of 7. After reopening: the first question on a new connection, 5 times."""
    out = {}
    for name in ('check_1', 'check_100', 'check_1000', 'see', 'who'):
        first = []
        for _ in range(5):
            job = reopen()[name]
            t = time.perf_counter()
            job()
            first.append(time.perf_counter() - t)
        warm = jobs()[name]
        warm()
        inner = 20 if name == 'check_1' else 1
        got = timed(lambda: [warm() for _ in range(inner)], cpu)
        out[name] = {k: [round(x / inner, 6) for x in v] for k, v in got.items()} | dict(reopened=spread_of(first))
    return out


if __name__ == '__main__':
    main(sys.argv[1:])
