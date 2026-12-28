# One person into the smallest group and out again on the Confluence world, through Store: CPU seconds, keys handed
# to the readers of operands, a digest of the stored state and of the outbox multiset.
# python join.py <scale> [bound] [any word: digest by names, which reads every pair]   (build.py <scale> of ../tk383-join-measure-2026-12-28 first; T383_DIR as there)
import collections, hashlib, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tk383-join-measure-2026-12-28'))
from common import D, Session, cpu, engine, fs, gen, rss, small_group, text, world
from zanzibar import Store
from zanzibar.graphindex import blocks, overlay, processor
from zanzibar.graphindex.pairstore import iter_pairs
fs.load_models()
scale = sys.argv[1]
overlay.PAIRS_IN_MEMORY = bound = int(sys.argv[2]) if len(sys.argv) > 2 else overlay.PAIRS_IN_MEMORY
db = Path(D) / f'join{scale}-{bound}.db'


def clear():
    for suffix in ('', '-wal', '-shm'):       # a WAL left behind is replayed into the copy
        db.with_name(db.name + suffix).unlink(missing_ok=True)


clear()
shutil.copy(Path(D) / f'conf{scale}.db', db)
w = world(float(scale))
collections.deque(gen.generate(w), 0)
eng = engine(db)
asked = collections.Counter()
read, declare = blocks._read, processor.DeltaProcessor._declare
def _read(proc, m, scopes, **kw):
    asked['blocks'] += len(scopes)
    return read(proc, m, scopes, **kw)
def _declare(self, group, **kw):
    asked['declare'] += len(group)
    return declare(self, group, **kw)
blocks._read, processor.DeltaProcessor._declare = _read, _declare


def bag(items):
    """An order-free digest of a multiset that holds nothing."""
    total = count = 0
    for item in items:
        total += int.from_bytes(hashlib.sha256(repr(item).encode()).digest()[:16], 'big')
        count += 1
    return f'{total % 2 ** 128:032x}'[:10], count


def digest():
    """By node name, not id: the order of a solve can give new nodes other ids."""
    with eng.connect() as c, Session(eng) as s:
        name = {r.id: (r.predicate, r.type, r.name, r.wildcard, bool(r.implicit), r.reference_count)
                for r in c.execute(text('select * from zanzibar_node'))}
        nodes = bag(name.values())
        pairs = bag((name[p.subject_id][:4], name[p.object_id][:4], p.direct_edge_count,
                     p.indirect_edge_count, bool(p.derived)) for p in iter_pairs(s, fs.STORE))
        res = bag((name[r.object_node_id][:4], r.stars, sorted(name[i][:4] for i in json.loads(r.neg)),
                   sorted(name[i][:4] for i in json.loads(r.upos)))
                  for r in c.execute(text('select * from zanzibar_residue')))
        ob = bag(tuple(r) for r in c.execute(text(
            'select action,subject_type,subject_name,subject_predicate,object_type,object_name,'
            'object_predicate from zanzibar_delta_outbox where id>1')))
    return f'nodes {nodes} pairs {pairs} residues {res} outbox {ob}'


def raw():
    """The stored set tables, nodes, residues and outbox pairs by id, without reading pairs out."""
    with eng.connect() as c:
        out = [bag(tuple(r) for r in c.execute(text(f'select * from {t}')))[0]
               for t in ('zanzibar_reach_in', 'zanzibar_reach_out', 'zanzibar_reach_family',
                         'zanzibar_reach_where', 'zanzibar_node')]
        ob = bag(tuple(r) for r in c.execute(text(
            'select subject_node_id,object_node_id,action from zanzibar_delta_outbox where id>1')))
    return f'raw {bag(out)[0]} outbox {ob}'


small, outside, _n = small_group(w)
with Session(eng) as s:
    store = Store(s, fs.STORE)
    s.rollback()
    for op in (store.add_tuple, store.remove_tuple):
        asked.clear()
        c = cpu()
        op('...', 'user', outside[0], 'member', 'group', small)
        c = cpu() - c
        peak = round(rss())
        print(scale, bound, op.__name__, 'cpu', round(c, 2), dict(asked), 'peak rss MB', peak,
              digest() if len(sys.argv) > 3 else raw(), flush=True)
clear()
