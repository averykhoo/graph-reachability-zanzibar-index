"""TK-371: random worlds written to a store on rows and one in the set form, both under ``full``
paranoia: same refusals, same snapshot, same canonical state, and the oracle's answers.

``PYTHONPATH=<repo>:<repo>/src python random_worlds.py <seconds>`` (SQLite, or the server of
``ZANZIBAR_TEST_DSN``, which is wiped).
"""
import pathlib
import random
import sys
import tempfile
import time
import warnings
from collections import Counter

import pytest
from sqlmodel import Session

from formal.conformance.extractor import extract_sql_state
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_tk28_streaming_build import FAMILIES, world
from tests.test_tk364_pairsets import SMALL
from zanzibar.graphindex import pairaudit, pairfacts, pairsets
from zanzibar.graphindex.invariants import check_invariants, snapshot_rows
from zanzibar.graphindex.pairform import start_in_set_form
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.store import Store

warnings.simplefilter('ignore')


def user(t):
    return f'{t[1]}:{t[2]}' + ('' if t[0] == '...' else f'#{t[0]}'), t[3], f'{t[4]}:{t[5]}'


def one(family, seed, seen):
    made = world(family, seed)
    if made is None:
        return
    text, owc, pool = made
    r = random.Random(seed)
    engine = shared_engine(pathlib.Path(tempfile.mkdtemp()), 'w.db')
    with Session(engine) as s:
        stores = {}
        for name in ('rows', 'sets'):
            store = Store(s, name, schema=text, object_wildcard_shapes=owc, paranoia='off')
            if name == 'sets':
                start_in_set_form(s, name)
                s.commit()
            stores[name] = Store(s, name, paranoia='full')
        held = set()
        for step in range(30):
            if held and r.random() < 0.4:
                op, tup = 'remove', r.choice(sorted(held))
            else:
                rest = [t for t in pool if t not in held]
                if not rest:
                    continue
                op, tup = 'add', r.choice(rest)
            said = {}
            for name, store in stores.items():
                try:
                    getattr(store, f'{op}_tuple')(*user(tup))
                    said[name] = 'taken'
                except (AdmissionRejected, ValueError) as exc:
                    said[name] = type(exc).__name__
            assert said['rows'] == said['sets'], (family, seed, op, tup, said)
            seen[said['rows']] += 1
            if said['rows'] == 'taken':
                (held.add if op == 'add' else held.discard)(tup)
            if step % 5 == 4:
                for name, store in stores.items():
                    check_invariants(s, name, store.widx.schema_info)
                assert snapshot_rows(s, 'rows') == snapshot_rows(s, 'sets'), (family, seed)
                a, b = (extract_sql_state(s, n) for n in ('rows', 'sets'))
                for part in ('edges', 'edge_counts', 'residues'):
                    assert a[part] == b[part], (family, seed, part)
                oracle = Oracle(text, [OracleTuple(*t) for t in held])
                for t in r.sample(pool, min(12, len(pool))):
                    for other in r.sample(pool, min(3, len(pool))):
                        q = (*t[:3], other[3], other[4], other[5])
                        if '*' in (q[2], q[5]):
                            continue
                        want = oracle.check(*q)
                        for name, store in stores.items():
                            assert store.widx.check(*q) is want, (family, seed, name, q, want)
                        seen['asked'] += 1
                seen['audits'] += 1
    engine.dispose()
    seen['worlds'] += 1


def main(seconds):
    seen, end, seed = Counter(), time.time() + seconds, 0
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pairsets, 'LAYOUT', SMALL)
        mp.setattr(pairfacts, 'LAYOUT', SMALL)
        mp.setattr(pairaudit, 'IDS_PER_BATCH', 3)
        while time.time() < end:
            for family in FAMILIES:
                one(family, seed, seen)
                if time.time() >= end:
                    break
            seed += 1
    print(dict(seen), 'seeds', seed)


if __name__ == '__main__':
    main(float(sys.argv[1]))
