"""Print the tables of the document from raw.jsonl: python table.py raw.jsonl. MB is 10**6 bytes."""
import json, sys
R = {}
for line in open(sys.argv[1]):
    r = json.loads(line)
    R[r['world'], r['db'], r['view'], r['phase'], r.get('engine')] = r
VIEW = {'roaring': ('bm_entity', 'bm_subj', 'bm_obj'), 'graph': ('edges', 'nodes', 'residue', 'index_entity', 'outbox')}
mb = lambda b: f'{b / 1e6:,.1f}' if b < 1e9 else f'{b / 1e6:,.0f}'                                # noqa: E731
both = lambda g, k: g[k][0] + g[k][1]                                                            # noqa: E731
worlds = list(dict.fromkeys(k[0] for k in R))
for phase in ('packed', 'as_built'):
    print(f'\n{phase}, MB\n| world | facts | db | set | set + log | roaring | graph | facts part | log part | ' + ' | '.join(VIEW['roaring'] + VIEW['graph']) + ' |')
    for w in worlds:
        for db in ('sqlite', 'postgresql'):
            r, g = (R.get((w, db, v, phase, None)) for v in ('roaring', 'graph'))
            if not (r or g):
                continue
            some = (r or g)['groups']
            f, lg = both(some, 'facts'), both(some, 'log')
            parts = {k: both(x['groups'], k) for x, v in ((r, 'roaring'), (g, 'graph')) if x for k in VIEW[v]}
            tot = {v: mb(f + lg + sum(parts[k] for k in VIEW[v])) if x else '-' for x, v in ((r, 'roaring'), (g, 'graph'))}
            print('|', ' | '.join([w, f"{some['facts'][2]:,}", db, mb(f), mb(f + lg), tot['roaring'], tot['graph'], mb(f), mb(lg)] +
                                  [mb(parts[k]) if k in parts else '-' for k in VIEW['roaring'] + VIEW['graph']]), '|')
            if g:
                n = g['groups']
                print('   pairs', n['edges'][2], 'bytes/pair', round(both(n, 'edges') / n['edges'][2], 1), 'nodes', n['nodes'][2], 'bytes/node',
                      round(both(n, 'nodes') / n['nodes'][2]), 'residue rows', n['residue'][2], 'bytes', round(both(n, 'residue') / n['residue'][2]))
print('\nmemory over an empty process, MB: after / peak\n')
for k, r in R.items():
    if k[3] == 'memory':
        print(k[0], k[1], k[4], r.get('ended') or f"base {mb(r['base'])} after +{mb(r['after'] - r['base'])} peak +{mb(r['peak'] - r['base'])} answers {r['answers']} {r['yes']}/{r['asked']}")
