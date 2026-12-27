"""One question of the prototype in one process.
usage: run.py SIDE WHO {ids|names|bitmap|cached|all|allset} [subject_type pred name]"""
import sys
from common import *
import proto
from proto import *

side, who, what = sys.argv[1], sys.argv[2], sys.argv[3]
with Session(engine(side)) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    typical, heavy, least = people(s)
    name = {'typical': typical, 'heavy': heavy, 'small': least}.get(who, who)
    subject = ('...', 'user', name) if len(sys.argv) < 5 else (sys.argv[4], sys.argv[5], sys.argv[6])
    widx.check('...', 'user', 'nobody', VIEW, TICKET, '1')
    parts = {}

    def timed(label, f):
        t = time.perf_counter()
        v = f()
        parts.setdefault(label, []).append(round(time.perf_counter() - t, 3))
        return v

    def work():
        if what in ('all', 'allset'):
            ids, markers = see_all(widx, subject)
            return len(set(ids)) if what == 'allset' else len(ids)
        ids, everything = timed('ids', lambda: see(widx, subject, TICKET, VIEW))
        if what == 'names':
            return len(timed('name', lambda: pairreads.names_of(s, STORE, ids, TICKET, VIEW))[0])
        if what == 'bitmap':
            return len(timed('map', lambda: ordinals(s, STORE, ids, TICKET, VIEW)).serialize())
        return len(ids)

    n, cost = measured(work, 3)
    print(json.dumps(dict(who=who, subject=subject, what=what, size=n, **cost, parts=parts)))
