"""capture.py WORLD: for each write, the exact row difference (both ways) and the distinct old rows the prototype read. -> w/cap-WORLD.json"""
import fp, sys, json, re, sqlite3, shutil
from sqlalchemy import event
world = sys.argv[1]; w = fp.World(world, 'sqlite', 'RpMAGZN' if world == 'conf' else 'RpMAG')
T = ['node', 'edge', 'residue', 'residue_ref', 'index_entity', 'delta_outbox']; old = fp.H / f'w/cap-{world}.sqlite'
seen = {}; needed = set(); NEED = {}; GC = ('gc_many', '_keys_referencing', '_any_residue_reference', '_has_incoming_direct_edge', 'bump_refs'); busy = [False]; absent = [0]
@event.listens_for(w.eng, 'after_cursor_execute')
def a(conn, cur, sql, params, ctx, many):
    if not sql.lstrip().upper().startswith('SELECT') or busy[0] or 'delta_outbox' in sql: return
    m = re.match(r'\s*SELECT (DISTINCT )?(.*?)\s+FROM (zanzibar_\w+)(.*)$', sql, re.S)
    if not m: print('??', sql[:200]); return
    tabs = [m.group(3)] + re.findall(r'JOIN (zanzibar_\w+)', m.group(4)); busy[0] = True
    if tabs[0] in ('zanzibar_store', 'zanzibar_index_entity'): busy[0] = False; return
    c = conn.connection.driver_connection.cursor(); rest = re.sub(r'LIMIT.*$', '', m.group(4), flags=re.S); k = sql.count('?') - rest.count('?')
    c.execute(f"SELECT {','.join(t + '.id' for t in tabs)} FROM {m.group(3)}{rest}", params[:len(params) - k] if k else params)
    real = fp.ours(sys._getframe(1)).split('.')[-1] not in GC and fp.purpose(sys._getframe(1)) != 'gc'
    rows = c.fetchall(); seen.setdefault('rows', [0])[0] += len(rows)
    for r in rows:
        for t, i in zip(tabs, r):
            seen.setdefault(t[9:], set()).add(i)
            if real: needed.add((t[9:], i))
    busy[0] = False
def snap():
    if old.exists(): old.unlink()
    c = sqlite3.connect(w.path); c.execute(f"vacuum into '{old}'"); c.close()
def diff():
    c = sqlite3.connect(w.path); c.execute(f"attach '{old}' as o"); out = {}
    for t in T:
        n = f'zanzibar_{t}'; cols = [r[1] for r in c.execute(f'pragma table_info({n})')]
        new = c.execute(f'select * from main.{n} except select * from o.{n}').fetchall(); gone = c.execute(f'select * from o.{n} except select * from main.{n}').fetchall()
        out[t] = dict(cols=cols, new=new, old=gone)
    top = {t: c.execute(f'select coalesce(max(id),0) from o.zanzibar_{t}').fetchone()[0] for t in ('node', 'edge', 'residue')}; c.close(); return out, top
res = {}
for kind, ops in fp.writes(world).items():
    for step, todo in (('do', ops), ('undo', fp.back(ops))):
        snap(); seen.clear(); needed.clear(); w.write(todo); d, top = diff()
        reads = {t: sorted(i for i in v if i <= top.get(t, 10**12)) for t, v in seen.items() if t != 'rows'}
        res[f'{kind}/{step}'] = dict(diff=d, reads=reads)
        NEED[f'{kind}/{step}'] = sorted(x for x in needed if x[1] <= top.get(x[0], 10**12))
        ids = {t: ({r[0] for r in d[t]['new']}, {r[0] for r in d[t]['old']}) for t in ('node', 'edge', 'residue')}
        print(kind, step, {t: f'+{len(n - o)} ~{len(n & o)} -{len(o - n)}' for t, (n, o) in ids.items()}, 'ref', len(d['residue_ref']['new']), len(d['residue_ref']['old']), 'ent', len(d['index_entity']['new']), 'outbox', len(d['delta_outbox']['new']), '| old rows read, distinct', {t: len(v) for t, v in reads.items()}, 'rows returned', seen['rows'], 'needed', __import__('collections').Counter(t for t, _ in NEED[f'{kind}/{step}']), flush=True)
json.dump(NEED, open(fp.H / f'w/need-{world}.json', 'w')); old.unlink(); w.close(); json.dump(res, open(fp.H / f'w/cap-{world}.json', 'w'))
