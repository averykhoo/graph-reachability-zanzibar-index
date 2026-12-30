import collections, sys, re
def load(p):
    for line in open(p):
        stack, n = line.rsplit(' ', 1)
        yield stack.split(';'), int(n)
# innermost matching frame decides the step
STEPS = [
 ('outbox rows: build + insert', r'_send_flips|_flip \('),
 ('pair sets: apply (decode/row.put/encode/upsert)', r'\((?:zanzibar/graphindex/)?pairsets\.py'),
 ('cascade: hear + map deltas to keys', r'_keys_heard|_map_deltas_to_keys|\bhear\b|_chunks'),
 ('block read: nodes', r'_select_nodes|load_nodes|\bfind \(|\bknow \('),
 ('block read: pairs into overlay', r'read_block|read_into|read_out|read_direct|_add \(|pairfacts\.py'),
 ('block decide (set ops)', r'decide|_across|_down|_decide'),
 ('write derived edges into overlay (per pair)', r'change_direct|change_block|_change_paths|_set \(|_change_edges_from_unreached'),
 ('residues', r'residue|_store_residue|set_record|_send_records'),
 ('gc / node upkeep', r'_gc_|set_node|_send_nodes|_demote'),
 ('send other (pairwrites, note_edge_flips)', r'send_stored|send_new|note_edge_flips|\bsend \(|_insert_edges|_send_edges'),
 ('set engine / log / admission', r'setengine'),
]
tot = 0; c = collections.Counter(); leaf = collections.Counter()
for fr, n in load(sys.argv[1]):
    z = [f for f in fr]
    tot += n
    hit = None
    for f in reversed(z):
        for name, pat in STEPS:
            if re.search(pat, f): hit = name; break
        if hit: break
    c[hit or 'other'] += n
    leaf[fr[-1]] += n
print('samples', tot)
for k, v in c.most_common(): print(f'  {v/tot*100:5.1f}%  {k}')
if len(sys.argv) > 2:
    for k, v in leaf.most_common(15): print(f'    {v/tot*100:5.1f}% {k}')
