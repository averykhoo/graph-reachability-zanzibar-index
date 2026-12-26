"""direct_counts_into for {i, *alike}: built hubs (argument: a database URL) or jira.sets ('jira')."""
import os, random, sys, time
from sqlalchemy import create_engine, event, insert
from sqlmodel import Session, SQLModel
from pyroaring import BitMap
import zanzibar.graphindex.models as m
from zanzibar.graphindex.pairfacts import SetPairs
from zanzibar.graphindex.pairsets import InRow, encode_in
from zanzibar.graphindex.pairstore import RowPairs
from zanzibar.graphindex.core import load_rows, upsert_rows
n = [0]
def timed(label, f, reps=3):
    ts = []
    for _ in range(reps):
        n[0] = 0; t = time.perf_counter(); r = list(f()); ts.append(time.perf_counter() - t)
    print(f'{label:62s} {sorted(ts)[len(ts)//2]*1000:9.2f} ms statements={n[0]:4d} answers={len(r)}', flush=True)
    return r
url = sys.argv[1]
if url == 'jira':
    eng = create_engine('sqlite:///file:/var/tmp/tk367full/jira.sets?immutable=1&uri=true')
    event.listen(eng, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1))
    s = Session(eng); new = SetPairs(s, 's'); rng = random.Random(1)
    def node(t, p, name): return s.connection().exec_driver_sql("select id from zanzibar_node where store_id='s' and predicate=? and type=? and name=? and wildcard=''", (p, t, name)).first()[0]
    tickets = [node('ticket', 'can_view', f'T{rng.randrange(1, 1000000)}') for _ in range(100)]
    people = [node('user', '...', f'u{i}') for i in rng.sample(range(1, 1000), 20)]
    for label, ids in (('1 ticket', tickets[:1]), ('100 tickets + 20 people', tickets + people), ('1000 ids of which 100 tickets', sorted({*tickets, *range(1, 901)}))):
        got = timed(f'direct_counts_into, {label}', lambda: new.direct_counts_into(ids))
    print('largest count', max(c for _, c in new.direct_counts_into(tickets)))
    timed('direct_into (lists the pairs), 100 tickets + 20 people', lambda: new.direct_into(tickets + people))
    sys.exit()
eng = create_engine(url)
SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
HUBS, N = 4, 262_144
hubs = list(range(1_000_000, 1_000_000 + HUBS)); plain = list(range(1_100_000, 1_100_100)); users = list(range(1, 1001))
with Session(eng) as s:
    s.add(m.IndexStore(id='a')); s.flush()
    ids = hubs + plain + list(range(1, N + 1))
    load_rows(s, m.Node.__table__, ('id', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit', 'reference_count'),
              [(i, 'a', 'p', 't', f'n{i}', '', True, 0) for i in ids])
    subj = {o: range(1, N + 1) for o in hubs} | {o: range(1, 6) for o in plain}
    for o, subs in subj.items():
        chunks = {}
        for x in subs: chunks.setdefault(x >> 16, []).append(x & 0xffff)
        upsert_rows(s, m.ReachIn.__table__, ('object_id', 'chunk', 'body'), ('object_id', 'chunk'),
                    [(o, c, encode_in(InRow(BitMap(v), BitMap(v)))) for c, v in chunks.items()])
        load_rows(s, m.Edge.__table__, ('store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count', 'derived'),
                  [('a', x, o, 1, 1, False) for x in subs])
    s.commit()
    s.connection().exec_driver_sql('analyze'); s.commit()
print('built', HUBS, 'objects with', N, 'direct subjects,', len(plain), 'with 5', flush=True)
event.listen(eng, 'before_cursor_execute', lambda *a: n.__setitem__(0, n[0] + 1))
s = Session(eng); new, rows = SetPairs(s, 'a'), RowPairs(s, 'a')
for label, ids in (('one hub object', hubs[:1]), ('alike: 4 hubs + 100 objects + 1000 users', hubs + plain + users),
                   ('alike without hubs', plain + users)):
    a = timed(f'sets  direct_counts_into, {label}', lambda: new.direct_counts_into(ids))
    b = timed(f'rows  direct_counts_into, {label}', lambda: rows.direct_counts_into(ids))
    assert sorted(map(tuple, a)) == sorted(map(tuple, b))
    timed(f'rows  direct_sums_out (what runs today), {label}', lambda: rows.direct_sums_out(ids))
timed('sets  direct_into one hub (the literal advice)', lambda: new.direct_into(hubs[:1]), 1)
