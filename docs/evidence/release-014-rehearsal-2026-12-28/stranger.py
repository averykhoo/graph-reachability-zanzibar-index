"""One step of the rehearsal, under whichever installed ``zanzibar`` runs it (``python -I``).

    stranger.py DSN write   SEED COUNT [--create] [--autoflush-off] [--paranoia L] [--schema S]
    stranger.py DSN dump    OUT.json          every check and lookup of the grid, and the tuples
    stranger.py DSN rebuild                    the CHANGELOG's "Upgrading" code, literally
    stranger.py DSN load    DUMP.json          a new database: add every tuple of a dump, one by one
    stranger.py DSN tables                     the CHANGELOG's ``create_all``, nothing else
"""
import json
import random
import sys
import warnings

warnings.simplefilter('ignore')

import zanzibar
from sqlmodel import SQLModel, Session, create_engine, select
from zanzibar import Store
from zanzibar.store import rebuild_index
from zanzibar.setengine.models import RelationTuple

SID = 'my-app'
SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, user:*, group#member]
type doc
  relations
    define parent: [folder]
    define editor: [user, group#member]
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not blocked
    define can_edit: editor and can_view
"""
#: Recursion through ``and``: 0.1.4 accepts it, 0.1.3 did not.
NEW_SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define banned: [user]
    define member: [user, group#member] but not banned
"""

USERS = [f'user:u{i}' for i in range(6)]
GROUPS = [f'group:g{i}' for i in range(4)]
FOLDERS = [f'folder:f{i}' for i in range(2)]
DOCS = [f'doc:d{i}' for i in range(4)]
SUBJECTS = USERS + [f'{g}#member' for g in GROUPS] + ['user:nobody']
OBJECTS = ([(g, 'member') for g in GROUPS] + [(f, 'viewer') for f in FOLDERS]
           + [(d, r) for d in DOCS
              for r in ('editor', 'blocked', 'viewer', 'can_view', 'can_edit')])


def universe():
    out = []
    for i, g in enumerate(GROUPS):
        out += [(u, 'member', g) for u in USERS]
        out += [(f'{h}#member', 'member', g) for h in GROUPS[i + 1:]]
    for f in FOLDERS:
        out += [(s, 'viewer', f) for s in USERS + ['user:*', 'group:g0#member', 'group:g1#member']]
    for d in DOCS:
        out += [(f, 'parent', d) for f in FOLDERS]
        for r in ('editor', 'blocked'):
            out += [(s, r, d) for s in USERS + ['group:g1#member', 'group:g2#member']]
        out += [(s, 'viewer', d) for s in USERS + ['user:*', 'group:g0#member']]
    return out


def stored(session):
    return {(f'{r.subject_type}:{r.subject_name}' + ('' if r.subject_predicate == '...'
             else f'#{r.subject_predicate}'), r.relation, f'{r.object_type}:{r.object_name}')
            for r in session.exec(select(RelationTuple))}


def write(engine, seed, count, create, autoflush, paranoia, schema):
    rng = random.Random(seed)
    pool = universe()
    errors = []
    with Session(engine, autoflush=autoflush) as session:
        store = Store(session, SID, paranoia=paranoia,
                      schema=(NEW_SCHEMA if schema == 'new' else SCHEMA) if create else None)
        have = stored(session)
        adds = removes = 0
        for _ in range(count):
            # about one write in three takes something away: a revoke, or a ban lifted
            if have and rng.random() < 0.35:
                t, call = rng.choice(sorted(have)), store.remove_tuple
            else:
                t, call = rng.choice(pool), store.add_tuple
                if t in have:
                    continue
            try:
                call(*t)
            except Exception as exc:
                errors.append(f'{type(exc).__name__}: {str(exc).splitlines()[0][:150]}')
                session.rollback()
                store.refresh()
                have = stored(session)
                continue
            if call == store.add_tuple:
                have.add(t)
                adds += 1
            else:
                have.discard(t)
                removes += 1
    if errors:
        print(f'{len(errors)} writes raised; the first: {errors[0]}')
    print(f'{zanzibar.__version__}: wrote seed {seed}: {adds} adds, {removes} removes')


def keys(session, store, result):
    return {tuple(k) for k in store.result_keys(result)}, {tuple(k) for k in store.excluded_keys(result)}


def split(s):
    head, _, pred = s.partition('#')
    t, _, n = head.partition(':')
    return t, n, pred or '...'


def dump(engine, out, paranoia):
    with Session(engine) as session:
        store = Store(session, SID, paranoia=paranoia)
        checks = {f'{s} {r} {o}': store.check(s, r, o) for s in SUBJECTS for o, r in OBJECTS}
        forward, backward = {}, {}
        for s in SUBJECTS:
            try:
                res = store.lookup(s)
                yes, no = keys(session, store, res)
            except Exception as exc:
                forward[s] = [f'raised {type(exc).__name__}']
                continue
            covered = []
            for o, r in OBJECTS:
                t, n, _ = split(o)
                if (t, n, r) in yes and (t, n, r) not in no:
                    covered.append(f'{r} {o}')
            forward[s] = sorted(covered)
        for o, r in OBJECTS:
            try:
                res = store.lookup_reverse(r, o)
                yes, no = keys(session, store, res)
            except Exception as exc:
                backward[f'{r} {o}'] = [f'raised {type(exc).__name__}']
                continue
            any_of = {(m[0], m[1]) for m in res.markers if m[2] == 'any'}
            covered = []
            for s in SUBJECTS:
                t, n, p = split(s)
                if (t, n, p) not in no and ((t, n, p) in yes or (t, p) in any_of):
                    covered.append(s)
            backward[f'{r} {o}'] = sorted(covered)
        tuples = sorted(stored(session))
        lag = store.lag()
    json.dump({'version': zanzibar.__version__, 'checks': checks, 'lookup': forward,
               'lookup_reverse': backward, 'tuples': tuples, 'lag': lag},
              open(out, 'w'))
    print(f'{zanzibar.__version__}: dumped {len(checks)} checks ({sum(checks.values())} ALLOW), '
          f'{len(forward)} lookups, {len(backward)} reverse, {len(tuples)} tuples, lag {lag}')


if __name__ == '__main__':
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith('--')}
    paranoia = args[args.index('--paranoia') + 1] if '--paranoia' in args else None
    schema = args[args.index('--schema') + 1] if '--schema' in args else None
    dsn, verb = args[0], args[1]
    engine = create_engine(dsn)
    if verb == 'write':
        if '--create' in flags:
            SQLModel.metadata.create_all(engine)
        write(engine, int(args[2]), int(args[3]), '--create' in flags,
              '--autoflush-off' not in flags, paranoia, schema)
    elif verb == 'load':
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            store = Store(session, SID, schema=SCHEMA)
            rows = json.load(open(args[2]))['tuples']
            for t in rows:
                store.add_tuple(*t)
        print(f'{zanzibar.__version__}: loaded {len(rows)} tuples into a new database')
    elif verb == 'dump':
        dump(engine, args[2], paranoia)
    elif verb == 'tables':
        SQLModel.metadata.create_all(engine)
        print(f'{zanzibar.__version__}: create_all')
    elif verb == 'rebuild':
        DATABASE_URL = dsn
        engine = create_engine(DATABASE_URL)
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            rebuild_index(session, SID)
        print(f'{zanzibar.__version__}: rebuild_index')
