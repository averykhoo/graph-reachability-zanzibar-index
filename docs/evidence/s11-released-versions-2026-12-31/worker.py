"""One step of the S11 run, under whichever ``zanzibar`` the calling interpreter gets.

    python -I worker.py --repo REPO --dsn DSN --code installed|SRC CMD ...

``--code SRC`` puts that source tree first on ``sys.path`` (the current code); ``installed``
leaves the path alone (a release's own venv). Every process prints the version and the file it
imported, and refuses to run if they are not what ``--code`` says.
"""
import argparse
import json
import random
import sys
import warnings
from pathlib import Path

warnings.simplefilter('ignore')
sys.path.insert(1, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import worlds as W

ALT = 'plain-alt'       # a second index of the store 'plain', under its own id


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument('--repo', required=True)
    p.add_argument('--dsn', required=True)
    p.add_argument('--code', required=True)
    p.add_argument('cmd')
    p.add_argument('rest', nargs='*')
    p.add_argument('--stores', default='')
    p.add_argument('--alt', action='store_true')
    p.add_argument('--first-built', default='', help='stores to build_index, not rebuild_index')
    return p.parse_args()


A = parse_args()
if A.code != 'installed':
    sys.path.insert(0, A.code)

import zanzibar                                              # noqa: E402
import zanzibar.store                                        # noqa: E402,F401  (its models)
from sqlalchemy import inspect, text                         # noqa: E402
from sqlmodel import Session, SQLModel, create_engine, select  # noqa: E402

here = Path(zanzibar.__file__).resolve()
expected_root = Path(sys.prefix if A.code == 'installed' else A.code).resolve()
print(f'    [{A.cmd}] zanzibar {zanzibar.__version__} {here}')
if expected_root not in here.parents:
    sys.exit(f'wrong code: {here} is not under {expected_root}')

engine = create_engine(A.dsn)
ORACLE, WORLDS = W.load(A.repo)
STORES = [s for s in A.stores.split(',') if s]


def stored(session, sid):
    from zanzibar.setengine.models import RelationTuple
    rows = session.exec(select(RelationTuple).where(RelationTuple.store_id == sid)).all()
    return sorted(
        (f'{r.subject_type}:{r.subject_name}'
         + ('' if r.subject_predicate == '...' else f'#{r.subject_predicate}'), r.relation,
         f'{r.object_type}:{r.object_name}') for r in rows)


def open_store(session, sid, create=False):
    from zanzibar.store import Store
    w = WORLDS[sid]
    if create:
        return Store(session, sid, schema=w.schema, object_wildcard_shapes=w.shapes)
    return Store(session, sid)


def write(seed, count):
    """``count`` seeded adds and removes per store, through ``Store``."""
    for sid in STORES:
        w = WORLDS[sid]
        rng = random.Random(f'{sid}/{seed}')
        with Session(engine) as session:
            store = open_store(session, sid)
            have = set(stored(session, sid))
            added = removed = 0
            for _ in range(count):
                if have and rng.random() < 0.45:
                    t = rng.choice(sorted(have))
                    store.remove_tuple(*t)
                    have.discard(t)
                    removed += 1
                else:
                    free = [t for t in w.universe if t not in have]
                    if free:
                        t = rng.choice(free)
                        store.add_tuple(*t)
                        have.add(t)
                        added += 1
            if set(stored(session, sid)) != have:
                sys.exit(f'{sid}: the stored tuples are not the ones written')
            print(f'    {sid}: +{added} -{removed}, {len(have)} stored, lag {store.lag()}')


def init(seed):
    """New stores, each with a seeded part of its universe, written through ``Store``."""
    for sid in STORES:
        w = WORLDS[sid]
        rng = random.Random(f'{sid}/init/{seed}')
        first = rng.sample(w.universe, int(len(w.universe) * w.initial))
        with Session(engine) as session:
            store = open_store(session, sid, create=True)
            for t in first:
                store.add_tuple(*t)
            print(f'    {sid}: created, {len(first)} tuples of {len(w.universe)}')


def keys_of(session, ids):
    from zanzibar.graphindex import Node
    ids = list(ids)
    out = set()
    for n in session.exec(select(Node).where(Node.id.in_(ids))).all():
        out.add((n.type, n.name, n.predicate))
    if len(out) != len(ids):
        raise RuntimeError(f'{len(ids)} node ids name {len(out)} nodes')
    return out


def answers(subjects, objects, check, lookup, lookup_reverse, keys, excluded):
    """The grid by three routes: each a list, one string of '0'/'1' per subject (``check``,
    ``lookup``) or per object (``reverse``)."""
    out = {'check': [], 'lookup': [], 'reverse': []}
    for s in subjects:
        out['check'].append(''.join(
            '1' if check(*s, r, t, n) else '0' for t, n, r in objects))
        res = lookup(*s)
        got, neg = keys(res), excluded(res)
        out['lookup'].append(''.join(
            '1' if (t, n, r) in got or ((t, r, 'all') in res.markers and (t, n, r) not in neg)
            else '0' for t, n, r in objects))
    for t, n, r in objects:
        res = lookup_reverse(r, t, n)
        got, neg = keys(res), excluded(res)
        out['reverse'].append(''.join(
            '1' if (st, sn, sp) in got or ((st, sp, 'any') in res.markers
                                           and (st, sn, sp) not in neg)
            else '0' for sp, st, sn in subjects))
    return out


def dump(path):
    """Every store's grid from the graph index itself (``index``, no fallback) and from
    ``Store`` (``api``), with the stored tuples."""
    from zanzibar.store.schema_io import open_graph_index
    out = {}
    ids = STORES + ([ALT] if A.alt else [])
    for index_id in ids:
        sid = 'plain' if index_id == ALT else index_id
        w = WORLDS[sid]
        subjects, objects = w.grid(ORACLE)
        d = out[index_id] = {'world': sid}
        with Session(engine) as session:
            d['tuples'] = stored(session, sid)
            widx, _ = open_graph_index(session, index_id)

            def keys(res):
                return keys_of(session, res.node_ids) | set(getattr(res, 'implicit_keys', ()))

            def excluded(res):
                return (keys_of(session, res.excluded_node_ids)
                        | set(getattr(res, 'implicit_excluded_keys', ())))

            d['index'] = answers(subjects, objects, widx.check, widx.lookup,
                                 widx.lookup_reverse, keys, excluded)
            session.rollback()
        if index_id == ALT:
            continue
        with Session(engine) as session:
            store = open_store(session, sid)
            d['lag'] = store.lag()
            fallbacks = [0]
            real = store.source.check

            def counted(*a, **k):
                fallbacks[0] += 1
                return real(*a, **k)

            store.source.check = counted
            try:
                d['api'] = answers(subjects, objects, store.check, store.lookup,
                                   store.lookup_reverse, store.result_keys, store.excluded_keys)
            except zanzibar.LookupNotFresh as exc:
                d['api'] = {'check': [''.join(
                    '1' if store.check(*s, r, t, n) else '0' for t, n, r in objects)
                    for s in subjects]}
                d['refused'] = type(exc).__name__
            d['fallbacks'] = fallbacks[0]
    Path(path).write_text(json.dumps(out))


def build():
    """The CHANGELOG's "Upgrading" steps 2 and 3, after showing that an unbuilt store is
    refused (and that the refusal writes nothing is checked by the caller's row dumps)."""
    from zanzibar.store import build_index
    SQLModel.metadata.create_all(engine)
    for sid in STORES:
        with Session(engine) as session:
            try:
                open_store(session, sid)
            except Exception as exc:
                print(f'    {sid}: open before build_index raises {type(exc).__name__}')
            else:
                sys.exit(f'{sid}: opened before build_index')
    for sid in STORES:
        with Session(engine) as session:
            report = build_index(session, sid)
            print(f'    build_index({sid!r}): applied_log_id {report.cursor.applied_log_id}')
    if A.alt:
        with Session(engine) as session:
            build_index(session, 'plain', index_store_id=ALT)
            print(f'    build_index(\'plain\', index_store_id={ALT!r})')


def build_alt():
    from zanzibar.store import build_index
    with Session(engine) as session:
        build_index(session, 'plain', index_store_id=ALT)
        print(f'    build_index(\'plain\', index_store_id={ALT!r})')


def rebuild():
    """``rebuild_index`` for every store (``build_index`` for those named by --first-built)."""
    from zanzibar.store import build_index, rebuild_index
    first = set(A.first_built.split(','))
    for sid in STORES:
        with Session(engine) as session:
            fn = build_index if sid in first else rebuild_index
            fn(session, sid)
            print(f'    {fn.__name__}({sid!r})')
    if A.alt:
        with Session(engine) as session:
            rebuild_index(session, 'plain', index_store_id=ALT)
            print(f'    rebuild_index(\'plain\', index_store_id={ALT!r})')


def state(path):
    """The stored state of each store's index, node ids mapped to names (current code). Runs
    the library's whole audit first."""
    from zanzibar.graphindex import Node, stored_pairs
    from zanzibar.graphindex.invariants import check_invariants, check_residue_hygiene
    from zanzibar.graphindex.models import IndexEntity, Residue
    from zanzibar.store.schema_io import open_graph_index
    out = {}
    for sid in STORES:
        with Session(engine) as session:
            _widx, ruleset = open_graph_index(session, sid)
            try:
                check_invariants(session, sid, ruleset.schema_info)
                check_residue_hygiene(session, sid, ruleset.schema_info)
                audit = 'clean'
            except Exception as exc:
                audit = f'{type(exc).__name__}: {str(exc)[:200]}'
            nodes = {n.id: (n.type, n.name, n.predicate, n.wildcard)
                     for n in session.exec(select(Node).where(Node.store_id == sid)).all()}
            node_rows = sorted(
                [*nodes[n.id], n.implicit, n.reference_count]
                for n in session.exec(select(Node).where(Node.store_id == sid)).all())
            pairs = sorted([nodes[p.subject_id], nodes[p.object_id], p.direct_edge_count,
                            p.indirect_edge_count] for p in stored_pairs(session, sid))
            residues = sorted(
                [nodes[r.object_node_id], r.relation, sorted(json.loads(r.stars)),
                 sorted(nodes[i] for i in json.loads(r.neg)),
                 sorted(nodes[i] for i in json.loads(r.upos))]
                for r in session.exec(select(Residue).where(Residue.store_id == sid)).all())
            names = sorted([e.type, e.name] for e in session.exec(
                select(IndexEntity).where(IndexEntity.store_id == sid)).all())
            out[sid] = {'audit': audit, 'nodes': node_rows, 'pairs': pairs,
                        'residues': residues, 'names': names}
            session.rollback()
    Path(path).write_text(json.dumps(out))


def load(path):
    """A new database: the tuples of a dump, added one at a time through ``Store``."""
    data = json.loads(Path(path).read_text())
    SQLModel.metadata.create_all(engine)
    for sid in STORES:
        with Session(engine) as session:
            store = open_store(session, sid, create=True)
            for t in data[sid]['tuples']:
                store.add_tuple(*t)


def drop():
    """Drop this version's index tables (every table of its metadata that ends in _v2)."""
    import zanzibar.graphindex.models    # noqa: F401
    import zanzibar.store.models         # noqa: F401
    mine = [t for n, t in SQLModel.metadata.tables.items() if n.endswith('_v2')]
    SQLModel.metadata.drop_all(engine, tables=mine)
    left = [n for n in inspect(engine).get_table_names() if n.endswith('_v2')]
    print(f'    dropped {len(mine)} tables; tables ending in _v2 left: {left}')


def plant(how):
    """Damage the current code's index of the store 'plain' (a sabotage): take one stored direct
    pair out of all four pair tables (``pair``), or delete one ``reach_in`` row (``row``)."""
    from zanzibar.graphindex import Node, stored_pairs
    from zanzibar.graphindex.pairsets import PairSets
    with Session(engine) as session:
        nodes = {n.id: (n.type, n.name, n.predicate) for n in
                 session.exec(select(Node).where(Node.store_id == 'plain')).all()}
        pairs = sorted(stored_pairs(session, 'plain'),
                       key=lambda p: (nodes[p.subject_id], nodes[p.object_id]))
        session.rollback()
        hit = next(p for p in pairs if p.direct_edge_count
                   and nodes[p.subject_id][0] == 'user' and nodes[p.object_id][0] == 'doc')
        if how == 'pair':
            PairSets(session, 'plain').apply(
                {(hit.subject_id, hit.object_id):
                 (-hit.direct_edge_count, -hit.indirect_edge_count)})
        else:
            session.connection().execute(
                text('delete from zanzibar_reach_in_v2 where object_id = :o'),
                {'o': hit.object_id})
        session.commit()
        print(f'    planted ({how}): {nodes[hit.subject_id]} -> {nodes[hit.object_id]}')


{'init': lambda: (SQLModel.metadata.create_all(engine), init(int(A.rest[0]))),
 'write': lambda: write(int(A.rest[0]), int(A.rest[1])),
 'dump': lambda: dump(A.rest[0]), 'build': build, 'build-alt': build_alt, 'rebuild': rebuild,
 'state': lambda: state(A.rest[0]), 'load': lambda: load(A.rest[0]), 'drop': drop,
 'plant': lambda: plant(A.rest[0])}[A.cmd]()
