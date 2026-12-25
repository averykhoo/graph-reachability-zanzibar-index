"""Pairs per person and per object node, and node rows, from a stage-1 pickle. usage: shape.py X.pkl X.json (adds key 'shape')"""
import sys, json, re
sys.argv, a = ['stats.py', sys.argv[1], '/dev/null', 'bytes=0', 'roar=0'], sys.argv
exec(open('stats.py').read())
R = json.load(open(a[2])); q = lambda v: {k: int(np.quantile(v, x)) for k, x in (('min', 0), ('median', .5), ('p90', .9), ('max', 1))}
S = {}
def per(c): return sum((c[i:i + 20000] @ np.unpackbits(low[i:i + 20000], axis=1, bitorder='little')[:, :nu].astype(np.float64) for i in range(0, len(low), 20000)), np.zeros(nu))
for name, m in (('all', n_set >= 0), ('asked', (n_set >= 0) & isask[n_pred])):
    c = np.bincount(s_pid[n_set[m]], minlength=len(low)).astype(np.float64); S['pairs_per_person_' + name] = q(per(c))
for r in ('ticket#can_view', 'ticket#can_edit', 'page#can_view', 'page#can_edit', 'ticket#edit_grantee.0', 'ticket#browse.0'):
    t = tuple(r.split('#'))
    if t in preds:
        p = preds.index(t); s = n_set[(n_pred == p)]; s = s[s >= 0]; n = pid_n[s_pid[s]]; tot_o = max(D['objno'].get(t[0], 0), 1)
        S['people_per_node ' + r] = dict(q(n), nobody=tot_o - int((n > 0).sum()), objects=tot_o)
S['nodes_by_kind'] = {k: int(np.count_nonzero(np.array(v)[n_pred])) for k, v in (('leaf', isleaf), ('answers', isask), ('boolean', isder), ('plain', ~isleaf & ~isder))}
S['subject_only_nodes'] = R['node_rows'] - len(n_set) - len(D['far_pred'])
R['shape'] = S; json.dump(R, open(a[2], 'w'), indent=1); print(a[2], json.dumps(S))
