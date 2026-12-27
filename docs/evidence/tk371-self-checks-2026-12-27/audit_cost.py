"""TK-371: what the whole-store check costs on the same facts as rows and as sets: seconds and
peak Python memory (tracemalloc) of ``check_invariants``, on SQLite.

``PYTHONPATH=<repo>:<repo>/src python audit_cost.py <people> <groups> <docs>``
"""
import os
import pathlib
import sys
import tempfile
import time
import tracemalloc
import warnings

from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex.invariants import check_invariants
from zanzibar.graphindex.models import IndexStore
from zanzibar.graphindex.pairform import start_in_set_form
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.store import TupleSource, build_index
from zanzibar.store.schema_io import save_schema

warnings.simplefilter('ignore')
DSL = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [group#member]
'''

people, groups, docs = map(int, sys.argv[1:4])
engine = create_engine(f"sqlite:///{pathlib.Path(tempfile.mkdtemp()) / 'cost.db'}")
SQLModel.metadata.create_all(engine)
with Session(engine) as s:
    save_schema(s, 'src', DSL, frozenset())
    src = TupleSource(s, 'src')
    for u in range(people):
        src.add('...', 'user', f'u{u}', 'member', 'group', f'g{u % groups}')
    for g in range(10, groups):
        src.add('member', 'group', f'g{g}', 'member', 'group', f'g{g % 10}')
    for d in range(docs):
        src.add('member', 'group', f'g{d % groups}', 'viewer', 'doc', f'd{d}')
    s.commit()
    for name, sets in (('rows', False), ('sets', True)):
        s.add(IndexStore(id=name))
        s.commit()
        if sets:
            start_in_set_form(s, name)
            s.commit()
        info = build_index(s, 'src', index_store_id=name).widx.schema_info
    for name in ('rows', 'sets'):
        pairs = sum(1 for _ in iter_pairs(s, name))
        s.rollback()
        start = time.perf_counter()
        check_invariants(s, name, info)
        seconds = time.perf_counter() - start
        s.rollback()
        s.expunge_all()
        tracemalloc.start()
        check_invariants(s, name, info)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        s.rollback()
        s.expunge_all()
        print(f'{name}: {pairs} pairs, {seconds:.2f} s, peak {peak / 1e6:.0f} MB')
