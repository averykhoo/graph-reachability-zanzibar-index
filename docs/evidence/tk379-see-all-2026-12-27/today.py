"""Where the time and memory of "what can X see" go today: one question, profiled.
usage: today.py WHO {names|bitmap|lookup} [--profile]"""
import cProfile, pstats, sys
from common import *

who, what = sys.argv[1], sys.argv[2]
with Session(engine()) as s:
    widx, _ = open_graph_index(s, STORE)
    widx.idx.sets_form = True
    typical, heavy, least = people(s)
    name = {'typical': typical, 'heavy': heavy, 'small': least}.get(who, who)
    assert widx.check('...', 'user', 'nobody', VIEW, TICKET, '1') in (True, False)
    # statements: time of each
    from sqlalchemy import event
    spent = []
    event.listen(s.get_bind(), 'before_cursor_execute',
                 lambda c, cur, stmt, *a: spent.append([stmt[:90], time.perf_counter()]))
    event.listen(s.get_bind(), 'after_cursor_execute',
                 lambda *a: spent[-1].append(time.perf_counter() - spent[-1][1]))
    if what == 'names':
        work = lambda: len(widx._forward_names('...', 'user', name, TICKET, VIEW)[0])
    elif what == 'bitmap':
        work = lambda: len(widx.lookup_bitmap('...', 'user', name, object_type=TICKET, relation=VIEW).bitmap())
    else:
        work = lambda: len(widx.lookup('...', 'user', name).node_ids)
    pr = cProfile.Profile() if '--profile' in sys.argv else None
    if pr: pr.enable()
    n, cost = measured(work)
    if pr: pr.disable()
    print(json.dumps(dict(who=who, name=name, what=what, size=n, **cost, statements=len(spent))))
    agg = {}
    for st, _, *d in spent:
        a = agg.setdefault(st, [0, 0]); a[0] += 1; a[1] += d[0] if d else 0
    for st, (k, d) in sorted(agg.items(), key=lambda x: -x[1][1])[:6]:
        print(f'  exec x{k} {d:.2f}s  {st!r}')
    if pr:
        pstats.Stats(pr).sort_stats('tottime').print_stats(10)
