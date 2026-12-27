"""Userset subjects today; and "who can see Y" without residue_ref.
usage: others.py SIDE"""
import random, statistics, sys, time
from common import *

with Session(engine()) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    group = s.execute(text("select name from zanzibar_node where store_id='s' and type='group' and "
                           "predicate='member' order by name limit 1")).scalar()
    r = random.Random(1)
    tickets = [str(x) for x in r.sample(range(1, 1000000), 400)]
    tickets = [t for t in tickets if s.execute(text(
        "select 1 from zanzibar_node where store_id='s' and type='ticket' and predicate='can_view' "
        "and name=:n"), {'n': t}).first()][:200]
    if not tickets:
        tickets = [n for n, in s.execute(text("select name from zanzibar_node where store_id='s' and "
                   "type='ticket' and predicate='can_view' limit 200"))]
    ms, allow = [], 0
    for t in tickets:
        a = time.perf_counter()
        allow += widx.check('member', 'group', group, VIEW, TICKET, t)
        ms.append((time.perf_counter() - a) * 1000)
    n = s.execute(text("select count(*) from zanzibar_node where store_id='s' and type in ('ticket') "
                       "and predicate='can_view' and wildcard=''")).scalar()
    print('userset check', group, len(tickets), 'allow', allow, 'median ms',
          round(statistics.median(ms), 2), 'mean', round(statistics.mean(ms), 2),
          'tickets', n, 'derived keys of a userset lookup at least', 2 * n, flush=True)

    # names behind neg/upos: through residue_ref (today), or from the residue row's own lists
    ref = ('select n.id, n.type, n.name, n.predicate from zanzibar_residue_ref as f join '
           'zanzibar_node as n on n.id = f.subject_node_id where f.store_id = :s and '
           'f.object_node_id = :o')
    own = ('select n.id, n.type, n.name, n.predicate from zanzibar_node as n where n.id in ('
           'select j.value from zanzibar_residue as r, json_each(r.neg) as j where r.store_id = :s '
           'and r.object_node_id = :o union all select j.value from zanzibar_residue as r, '
           'json_each(r.upos) as j where r.store_id = :s and r.object_node_id = :o)')
    for label, pred in (('can_view', 'can_view'), ('level_blocked', 'level_blocked')):
        ids = [i for i, in s.execute(text(
            "select r.object_node_id from zanzibar_residue r join zanzibar_node n on "
            "n.id=r.object_node_id where r.store_id='s' and n.predicate=:p and r.object_node_id % 7 = 0 "
            "limit 100"), {'p': pred})]
        for name, q in (('residue_ref', ref), ('own lists', own), ('residue_ref', ref), ('own lists', own)):
            ms, rows = [], 0
            for o in ids:
                a = time.perf_counter()
                rows += len(s.execute(text(q), {'s': STORE, 'o': o}).all())
                ms.append((time.perf_counter() - a) * 1000)
            print(label, name, 'objects', len(ids), 'rows', rows, 'median ms',
                  round(statistics.median(ms), 3), 'max', round(max(ms), 2))
