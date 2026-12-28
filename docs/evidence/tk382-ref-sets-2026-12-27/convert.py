"""Turn the ``zanzibar_residue_ref`` rows of a COPY of a set store made before TK-382 into the two
residue set tables, with the library's own builder, and check them against the residue rows.

    python convert.py COPY.sets [--check]"""
import json
import resource
import sys
import time
import warnings

from sqlalchemy import create_engine, text
from sqlmodel import Session, SQLModel

from zanzibar.graphindex import pairaudit, residuesets
from zanzibar.graphindex.pairform import SETS_FORM
from zanzibar.graphindex.models import ResidueBySubject, ResidueStar

warnings.simplefilter('ignore')
engine = create_engine(f'sqlite:///{sys.argv[1]}')
SQLModel.metadata.create_all(engine, tables=[ResidueBySubject.__table__, ResidueStar.__table__])
with Session(engine) as s:
    t0 = time.perf_counter()
    sets = residuesets.Collected()
    rows = s.connection().execution_options(yield_per=2000).execute(text(
        'select r.object_node_id, n.type, n.predicate, r.stars, r.neg, r.upos from '
        "zanzibar_residue as r join zanzibar_node as n on n.id = r.object_node_id "
        "where r.store_id = 's'"))
    for o, type_, predicate, stars, neg, upos in rows:
        sets.add(o, type_, predicate,
                 ([tuple(x) for x in json.loads(stars)], json.loads(neg), json.loads(upos)))
    t1 = time.perf_counter()
    sets.write(s, 's')
    s.execute(text("delete from zanzibar_residue_ref where store_id = 's'"))
    s.execute(text("update zanzibar_store set description = :form where id = 's'"),
              {'form': SETS_FORM})
    s.commit()
    t2 = time.perf_counter()
    print(f'read {t1 - t0:.1f} s, write and delete refs {t2 - t1:.1f} s, peak '
          f'{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB', flush=True)
    del sets
    if '--check' in sys.argv:
        t3 = time.perf_counter()
        pairaudit.check_residue_sets(s, 's')
        print(f'check_residue_sets {time.perf_counter() - t3:.1f} s, peak '
              f'{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB')
