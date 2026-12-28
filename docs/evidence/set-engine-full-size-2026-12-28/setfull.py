"""The set engine at full size: open, check, both lookups; a sample against tests/oracle.py. setfull.py DB WORLD PEOPLE OBJECTS"""
import json, random, resource, sys, time
from sqlalchemy import create_engine, text
from sqlmodel import Session
from benchmarks import atlassian_scale_gen as gen
from benchmarks.oracle_referee import Judge, Slicer
from zanzibar.store import TupleSource
from benchmarks.full_scale import own_ids
DB, WORLD, USERS, OBJS = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
eng = create_engine(f'sqlite:///file:{DB}?mode=ro&uri=true'); s = Session(eng); r = random.Random(5)
class Lazy:
    def get(self, key, default=()):
        return [tuple(x) for x in s.execute(text("select subject_predicate, subject_type, subject_name, relation, object_type, object_name from zanzibar_relation_tuple where store_id='s' and object_type=:t and object_name=:n"), dict(t=key[0], n=key[1]))] or default
rss = lambda: resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
obj = 'page' if WORLD == 'confluence' else 'ticket'
print('plan', s.execute(text("explain query plan select 1 from zanzibar_relation_tuple where store_id='s' and object_type='x' and object_name='y'")).all(), flush=True)
t = time.time(); src = TupleSource(s, 's'); e = src.engine; print(WORLD, 'open s', round(time.time()-t, 1), 'rss_mb', rss(), flush=True)
people = sorted(n for n, in s.execute(text("select distinct subject_name from zanzibar_relation_tuple where store_id='s' and subject_type='user' and subject_name<>'*'")))
top = max(int(''.join(filter(str.isdigit, n))) for n, in s.execute(text("select object_name from zanzibar_relation_tuple where store_id='s' and object_type=:t order by object_name desc limit 2000"), dict(t=obj)))
names = [n for n, in s.execute(text("select object_name from zanzibar_relation_tuple where store_id='s' and object_type=:t and id % 997 = 3"), dict(t=obj))]
print('people', len(people), 'sampled objects', len(names), flush=True)
judge = Judge(Slicer(gen.schema_text(WORLD), Lazy())); bad = []; n = {True: 0, False: 0}
def ask(what, got, q):
    want = judge.check(q); n[want] += 1
    if bool(got) != want: bad.append((what, got, want, q))
see = []
for u in r.sample(people, USERS):
    t = time.time(); got = e.lookup('...', 'user', u); a = time.time()-t
    keys = {k[1] for k in e.result_keys(got) if k[0] == obj and k[2] == 'can_view'}; b = time.time()-t
    t = time.time(); bm = src.engine.lookup_bitmap('...', 'user', u, object_type=obj, relation='can_view', ids=own_ids()); c = time.time()-t
    see.append((len(keys), round(a, 1), round(b, 1), round(c, 1))); print('sees n, lookup s, with names s, bitmap s', see[-1], flush=True)
    for o in r.sample(names, 40) + r.sample(sorted(keys), min(40, len(keys))): ask('see', o in keys, ('...', 'user', u, 'can_view', obj, o))
ms, who = [], []
for o in r.sample(names, OBJS):
    t = time.perf_counter(); got = e.lookup_reverse('can_view', obj, o); keys = e.result_keys(got); out = {k[1] for k in e.excluded_keys(got) if k[0] == 'user'}; who.append(time.perf_counter()-t)
    ins = {k[1] for k in keys if k[0] == 'user' and k[2] == '...'}; star = ('user', '...') in got.markers
    for u in r.sample(people, 25):
        q = ('...', 'user', u, 'can_view', obj, o); t = time.perf_counter(); g = src.check(*q); ms.append((time.perf_counter()-t)*1e3)
        ask('check', g, q); ask('who', u in ins or (star and u not in out), q)
med = lambda v: sorted(v)[len(v)//2]
ask('INSTRUMENT', not judge.check(q), q); caught = bad.pop()[0] == 'INSTRUMENT'
print(json.dumps(dict(world=WORLD, allow=n[True], deny=n[False], wrong=len(bad), first=[str(b) for b in bad[:3]], instrument=caught, check_ms_median=round(med(ms), 2), check_ms_max=round(max(ms), 1), who_s_median=round(med(who), 3), who_s_max=round(max(who), 3), rss_mb=rss())), flush=True)
sys.exit(bool(bad))
