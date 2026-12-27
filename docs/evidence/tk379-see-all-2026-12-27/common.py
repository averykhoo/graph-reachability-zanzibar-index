"""Open the full-size set store READ-ONLY (immutable) for TK-379 probes. It is not marked as
being in the set form, so the mark is patched to the empty description it has."""
import gc, json, os, sqlite3, sys, time, warnings
from pathlib import Path
from sqlalchemy import create_engine, text
from sqlmodel import Session

from zanzibar.graphindex import pairform, pairreads
pairform.SETS_FORM = pairreads.SETS_FORM = ''
from zanzibar.store.schema_io import open_graph_index

SRC = '/var/tmp/tk367full/jira.sets'
STORE = 's'
VIEW, TICKET = 'can_view', 'ticket'
warnings.simplefilter('ignore')


def connect(side=None):
    c = sqlite3.connect(f'file:{SRC}?mode=ro&immutable=1', uri=True, check_same_thread=False)
    if side:
        c.execute('attach database ? as side', (f'file:{side}?mode=ro',))
    return c


def engine(side=None):
    return create_engine('sqlite://', creator=lambda: connect(side))


def status_mb(key):
    for line in open('/proc/self/status'):
        if line.startswith(key + ':'):
            return int(line.split()[1]) / 1024


def measured(work, repeats=1):
    gc.collect()
    Path('/proc/self/clear_refs').write_text('5')
    before = status_mb('VmRSS')
    times = []
    out = None
    for i in range(repeats):
        t = time.perf_counter()
        got = work()
        times.append(time.perf_counter() - t)
        if i == 0:
            out, extra = got, status_mb('VmHWM') - before
        del got
    return out, {'s': [round(x, 3) for x in times], 'mb': round(extra, 1),
                 'load': round(os.getloadavg()[0], 1)}


def people(session):
    """(typical, heavy) person by number of groups, as benchmarks/pair_reads.choose."""
    got = session.execute(text(
        "select subject_name, count(*) as n from zanzibar_relation_tuple where store_id = :s and "
        "subject_type = 'user' and subject_name <> '*' and object_type = 'group' "
        "group by subject_name order by n, subject_name"), {'s': STORE}).all()
    return got[len(got) // 2][0], got[-1][0], got[0][0]
