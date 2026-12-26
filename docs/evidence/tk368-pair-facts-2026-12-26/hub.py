import sys, time, os, random
from sqlalchemy import event, create_engine
from sqlmodel import Session, SQLModel
import zanzibar.graphindex.models as m
from zanzibar.graphindex.pairfacts import SetPairs
from zanzibar.graphindex.pairsets import PairSets
path = '/var/tmp/tk368hub.db'
url = sys.argv[1] if len(sys.argv) > 1 else 'sqlite:///' + path
N = int(os.environ.get('N', 500_000))
if url.startswith('sqlite') and os.path.exists(path): os.remove(path)
eng = create_engine(url)
SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
OBJ, SUB = 10_000_000, 10_000_001
rng = random.Random(1)
with Session(eng) as s:
    s.add(m.IndexStore(id='a')); s.commit()
    changes = {(i, OBJ): (1 if i % 1000 == 0 else 0, rng.choice((1,1,1,2,3))) for i in range(1, N+1)}
    changes |= {(SUB, 1_000_000 + i): (1 if i % 1000 == 0 else 0, rng.choice((1,1,1,2,3))) for i in range(N)}
    t = time.time(); PairSets(s, 'a').apply(changes); s.commit(); print(f'built {len(changes)} pairs in {time.time()-t:.0f}s', flush=True)
n = [0]
event.listen(eng, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1))
s = Session(eng); new = SetPairs(s, 'a')
def timed(label, f, reps=3):
    ts = []
    for _ in range(reps):
        n[0] = 0; t = time.perf_counter(); r = f(); ts.append(time.perf_counter() - t)
    size = r if isinstance(r, int) else len(r)
    print(f'{label:42s} {sorted(ts)[len(ts)//2]*1000:10.2f} ms statements={n[0]:5d} answer={size}', flush=True)
for side, key, i in (('in', 'object_id', OBJ), ('out', 'subject_id', SUB)):
    print(side, 'rows, bytes', tuple(s.connection().exec_driver_sql(f'select count(*), sum(length(body)) from zanzibar_reach_{side} where {key}={i}').fetchone()))
objs = list(range(1_000_000, 1_001_000)); subs = list(range(1, 1001))
timed('into hub', lambda: new.into([OBJ]), 1)
timed('into hub limit=10', lambda: new.into([OBJ], limit=10))
timed('into hub limit=50001', lambda: new.into([OBJ], limit=50001))
timed('direct_into hub', lambda: new.direct_into([OBJ]))
timed('paths_into hub', lambda: new.paths_into(OBJ))
timed('sizes hub object', lambda: list(new.sizes([OBJ], [])))
timed('sizes hub subject', lambda: list(new.sizes([], [SUB])))
timed('block 1000 x hub', lambda: list(new.block(subs, [OBJ])))
timed('block hub-subject x 1000', lambda: list(new.block([SUB], objs)))
timed('largest_paths all x hub', lambda: new.largest_paths(list(range(1, N+1)), [OBJ]))
timed('largest_paths hub x 1000', lambda: new.largest_paths([SUB], objs))
timed('out_of hub limit=10', lambda: new.out_of([SUB], limit=10))
timed('out_of hub limit=50001', lambda: new.out_of([SUB], limit=50001), 1)
timed('out_of hub', lambda: new.out_of([SUB]), 1)
timed('paths_out_of hub', lambda: new.paths_out_of(SUB), 1)
timed('direct_sums_out hub', lambda: new.direct_sums_out([SUB]), 1)
timed('direct_touching hub subject', lambda: new.direct_touching(SUB), 1)
timed('direct_touching hub object', lambda: new.direct_touching(OBJ), 1)
