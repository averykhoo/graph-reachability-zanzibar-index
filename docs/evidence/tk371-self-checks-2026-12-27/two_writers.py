"""TK-371: two writers of one store under ``full`` paranoia on PostgreSQL, one form at a time.
The post-commit check reads without the store lock: does it report a healthy store?

``PYTHONPATH=<repo>:<repo>/src ZANZIBAR_TEST_DSN=... python two_writers.py <writes>`` (wipes).
"""
import pathlib
import random
import sys
import tempfile
import threading
import warnings
from collections import Counter

from sqlmodel import Session

from tests.dbengine import another_engine, shared_engine
from tests.test_tk370_pair_writes import DSL, OWC, POOL, _user
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.pairform import start_in_set_form
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.store import Store

warnings.simplefilter('ignore')


def run(form, writes):
    engine = shared_engine(pathlib.Path(tempfile.mkdtemp()), 'two.db')
    with Session(engine) as s:
        Store(s, 's', schema=DSL, object_wildcard_shapes=OWC)
        if form == 'sets':
            start_in_set_form(s, 's')
            s.commit()
    other = another_engine(engine)
    seen, said = Counter(), []

    def work(e, seed):
        r, held = random.Random(seed), set()
        with Session(e) as s:
            store = Store(s, 's', paranoia='full')
            for _ in range(writes):
                tup = r.choice(POOL[seed::2])
                try:
                    getattr(store, 'remove_tuple' if tup in held else 'add_tuple')(*_user(tup))
                    held ^= {tup}
                    seen['taken'] += 1
                except InvariantViolation as exc:
                    seen['violation'] += 1
                    said.append(str(exc)[:250])
                    held ^= {tup} if 'IS committed' in str(exc) else set()
                except (AdmissionRejected, ValueError):
                    seen['refused'] += 1

    threads = [threading.Thread(target=work, args=(e, i)) for i, e in enumerate((engine, other))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print(form, dict(seen))
    for line in said[:3]:
        print('   ', line)
    other.dispose()
    engine.dispose()


for form in ('rows', 'sets'):
    run(form, int(sys.argv[1]))
