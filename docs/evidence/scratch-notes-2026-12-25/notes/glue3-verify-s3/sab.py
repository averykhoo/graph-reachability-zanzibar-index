import subprocess, os, re, sys
S = '/tmp/claude-0/s/625499367457/scratchpad'; X = S + '/glue3v-sab'; G = X + '/src/zanzibar/graphindex/'; C, P, D = 'core.py', 'processor.py', 'wildcard.py'
M = [
('reach asked about the first piece only', C, "            for i in range(0, len(node_ids), IDS_PER_STATEMENT))\n\n    def _paths_below", "            for i in (0,))\n\n    def _paths_below"),
('a kept row stays derived after its direct edge went', C, "derived = direct > 0 and (row.derived", "derived = (row.derived"),
('one path a target, whatever the count', C, "[(t, 0, n * count) for t, n in below.items()]", "[(t, 0, count) for t, n in below.items()]"),
('cap one too strict', C, "if cap and len(below) > cap:", "if cap and len(below) >= cap:"),
('cap reads only up to the cap', C, "rows.limit(cap + 1)", "rows.limit(cap)"),
('path limit one too strict', C, "                if new > MAX_PATH_COUNT:\n                    self._raise_path_count(s, t, new)", "                if new >= MAX_PATH_COUNT:\n                    self._raise_path_count(s, t, new)"),
('path limit not asked of the direct pair', C, "            for t, _d, n in targets:\n                new = ", "            for t, _d, n in rest:\n                new = "),
('dead rows reported as new to the guard', C, "        note_edge_flips(self.session, self.store_id, [(s, o) for _, s, o in rows],\n                        was_present=True)", "        note_edge_flips(self.session, self.store_id, [(s, o) for _, s, o in rows],\n                        was_present=False)"),
('explicit nodes collected too', C, "            if n.reference_count + count == 0 and n.implicit:\n                self._evict_node(n)                 # N15", "            if n.reference_count + count == 0:\n                self._evict_node(n)                 # N15"),
('the derived mark is never taken off', D, "            self.idx._change_edges_from_unreached(ids, persisted_id(obj), 1)\n        finally:\n            self.idx._writing_derived = False", "            self.idx._change_edges_from_unreached(ids, persisted_id(obj), 1)\n        finally:\n            pass"),
('a refused batch is taken for written', D, "        if self.idx._any_reached(ids):\n            return False", "        if self.idx._any_reached(ids):\n            return True"),
('losses are not written', P, "        for add in (True, False):\n            self._write_derived_people(", "        for add in (True,):\n            self._write_derived_people("),
('the last loser of several is forgotten', P, "        if not people:\n            return\n", "        if not add and len(people) > 1: people = people[:-1]\n        if not people:\n            return\n"),
('object counted per piece of one', C, "self._count_edges({object_id: nodes[object_id]}, count * len(subject_ids))", "self._count_edges({object_id: nodes[object_id]}, count * min(len(subject_ids), size))"),
('dead subject ids: residues that name them not asked', P, "                nid for nid in ids if get_by_id(nid) is None)):", "                nid for nid in list(ids)[:1] if get_by_id(nid) is None)):"),
('subjects held by the session taken for gone', P, "            i for i in ids if identity_key(Node, i) not in held)", "            i for i in ids)"),
('zero-count closure row accepted', C, "        if min(below.values(), default=1) < 1:", "        if False:"),
]
env = dict(os.environ, PYTHONPATH=f'{X}:{X}/src'); narrow = ['tests/test_tk349_edge_batches.py']; wide = ['tests/' + x for x in 'test_tk349_set_evaluation.py test_tk349_scope_fuzz.py test_tk349_dead_node_barrier.py test_tk349_named_scopes.py test_processor.py test_matrix.py test_parity_engine.py test_cascade_quiesce_gc.py test_tk111_path_count_bound.py test_reg17_closure_fanout_cap.py test_residue_ref_index.py test_tk312_scc_cascade.py'.split()]
def run(mods): 
    r = subprocess.run([S + '/v313/bin/python', '-m', 'pytest', '-c', 'pytest.ini', '-q', '-p', 'no:cacheprovider', '--tb=line', '-x' if mods is wide else '--maxfail=50', *mods], cwd=X, env=env, capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [r.stderr[-200:]])[-1], [l[:170] for l in r.stdout.splitlines() if re.match(r'(FAILED|E  |/.*(Error|Violation|Exceeded))', l)][:2]
for name, f, a, b in M:
    if len(sys.argv) > 1 and sys.argv[1] not in name: continue
    src = open(G + f).read(); assert src.count(a) == 1, (name, src.count(a))
    try:
        open(G + f, 'w').write(src.replace(a, b)); got = run(narrow)
        print('NARROW', 'red  ' if got[0] == 1 else f'GREEN rc={got[0]}', name, '|', got[1], got[2], flush=True)
        if got[0] == 0: got = run(wide); print('   WIDE', 'red  ' if got[0] == 1 else f'GREEN rc={got[0]}', got[1], got[2], flush=True)
    finally: open(G + f, 'w').write(src)
print('SABDONE')
