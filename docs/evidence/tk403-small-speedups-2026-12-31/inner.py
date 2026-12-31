"""inner.py <py-spy raw file>: shares of the samples by the innermost library frame, by owner of
the innermost frame, and by inclusive share of chosen functions."""
import collections, re, sys
rows = []
for line in open(sys.argv[1]):
    stack, n = line.rsplit(' ', 1)
    rows.append((stack.split(';'), int(n)))
T = sum(n for _, n in rows)
own, mine, incl = collections.Counter(), collections.Counter(), collections.Counter()
NAMES = ['_send_edges', '_insert_edges', '_apply_in', '_apply_out', '_apply_where', '_refuse_pairs', 'encode_in', 'decode_in',
         'change_block', '_set (', '_change_edges_from_unreached', '_add_direct_edge_unsafe', 'read_block', '_read (',
         '_decide_piece', '_write (', 'set_node', 'set_committed_value', '_select_nodes', '_keep', '_gc_public_node', '_keys_heard', '_map_deltas_to_keys', '_select_nodes', '_feed',
         'send_new', 'send_stored', '_flush (', 'feed_sets', 'change_row']
for st, n in rows:
    lib = next((f for f in reversed(st) if '/zanzibar/' in f or f.startswith('zanzibar/') or '(zanzibar/' in f), st[-1])
    mine[re.sub(r':\d+\)', ')', lib)] += n
    top = st[-1]
    k = ('sqlalchemy orm/sqlmodel/pydantic' if re.search(r'sqlalchemy/orm|sqlmodel|pydantic', top) else
         'sqlite execute/fetch' if re.search(r'do_execute|executemany|fetch', top) else
         'other sqlalchemy' if 'sqlalchemy' in top else 'library python' if 'zanzibar' in top else 'stdlib/other')
    own[k] += n
    for nm in NAMES:
        if any(nm in f for f in st):
            incl[nm] += n
for title, c, lim in (('innermost frame kind', own, 9), ('innermost library function', mine, 22), ('inclusive', incl, 40)):
    print('==', title)
    for k, v in c.most_common(lim):
        print(f'  {v / T * 100:5.1f}%  {k[:150]}')
