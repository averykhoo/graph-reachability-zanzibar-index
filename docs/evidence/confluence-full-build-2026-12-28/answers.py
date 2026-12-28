"""Full-size Confluence on the graph index (sets): the public reads of Store against tests/oracle.py over the stored tuples."""
import json, random, resource, sys, time
from sqlalchemy import text
from sqlmodel import Session
from pathlib import Path
from benchmarks import atlassian_scale_bench as base, atlassian_scale_gen as gen
from benchmarks.oracle_referee import Judge, Slicer, by_object
from benchmarks.pair_build import totals
from zanzibar import Store
DB, PAGES, USERS = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
SAB = len(sys.argv) > 4
r = random.Random(11)
s = Session(base.make_engine(Path(DB)))
t = time.time()
rows = s.execute(text("select subject_predicate, subject_type, subject_name, relation, object_type, object_name from zanzibar_relation_tuple where store_id='s'")).all()
idx, n = by_object(rows); del rows
people = sorted({t_[2] for v in idx.values() for t_ in v if t_[1] == 'user' and t_[2] != '*'})
pages = sorted(k[1] for k in idx if k[0] == 'page')
s.rollback()
print(json.dumps(dict(tuples=n, pages=len(pages), people=len(people), load_s=round(time.time()-t))), flush=True)
judge = Judge(Slicer(gen.schema_text('confluence'), idx))
t = time.time(); store = Store(s, 's'); s.rollback(); print('open s', round(time.time()-t, 2), flush=True)
RELS = [x for (ty, x) in judge.slicer.ast if ty == 'page' and x.startswith('can_')]
restricted = [p for p in pages if any(x[3].startswith('restricted') for x in idx[('page', p)])]
bad, count = [], {'allow': 0, 'deny': 0}; ms = []
def ask(where, got, q):
    want = judge.check(q)
    if SAB and count['allow'] + count['deny'] == 7: got = not got
    count['allow' if want else 'deny'] += 1
    if got != want: bad.append((where, got, want, q))
for i in range(PAGES):
    p = r.choice(restricted if i % 2 else pages)
    named = {x[2] for x in idx[('page', p)] if x[1] == 'user' and x[2] != '*'}
    subjects = [('...', 'user', u) for u in sorted({*r.sample(people, 12), *named})] + [('...', 'anonymous', 'x')]
    for rel in RELS:
        for sub in subjects:
            q = (*sub, rel, 'page', p); t = time.perf_counter(); got = store.check(*q); ms.append((time.perf_counter()-t)*1e3)
            ask('check', got, q)
print('checks', count, 'wrong', len(bad), 'median ms', round(sorted(ms)[len(ms)//2], 2), 'max', round(max(ms), 1), flush=True)
before = dict(count); took = []
for u in r.sample(people, USERS):
    t = time.perf_counter(); got = store.lookup('...', 'user', u, object_type='page', relation='can_view'); named = {k[1] for k in store.result_keys(got)}; took.append(time.perf_counter()-t)
    assert not got.markers
    asked = r.sample(pages, 60) + r.sample(restricted, 60) + r.sample(sorted(named), min(60, len(named)))
    for p in asked: ask('lookup', p in named, ('...', 'user', u, 'can_view', 'page', p))
print('what can X see', {k: count[k]-before[k] for k in count}, 'wrong', len(bad), 's', [round(x, 2) for x in took], flush=True)
before = dict(count); took = []
for i in range(PAGES):
    p = r.choice(restricted if i % 2 else pages)
    t = time.perf_counter(); got = store.lookup_reverse('can_view', 'page', p, subject_type='user', subject_predicate='...'); ins = {k[1] for k in store.result_keys(got)}; outs = {k[1] for k in store.excluded_keys(got)}; took.append(time.perf_counter()-t)
    for u in people: ask('reverse', u in ins or (bool(got.markers) and u not in outs), ('...', 'user', u, 'can_view', 'page', p))
print('who can see', {k: count[k]-before[k] for k in count}, 'wrong', len(bad), 'median s', round(sorted(took)[len(took)//2], 3), 'max', round(max(took), 3), flush=True)
s.rollback()
if PAGES < 50:
    ask('INSTRUMENT', not judge.check(('...','user',people[0],'can_view','page',p)), ('...','user',people[0],'can_view','page',p)); print('instrument caught', bool(bad) and bad[-1][0]); bad = [b for b in bad if b[0] != 'INSTRUMENT']
    print('FINAL wrong', len(bad), bad[:3]); sys.exit(bool(bad))
both = totals(s.connection()); print('directions agree', both['reach_in'] == both['reach_out'], both['reach_in'][0], flush=True)
print(json.dumps(dict(count=count, wrong=len(bad), first=[list(map(str, b)) for b in bad[:5]], rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)))
sys.exit(bool(bad) or both['reach_in'] != both['reach_out'])
