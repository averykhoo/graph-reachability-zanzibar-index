import subprocess, os, re, sys
S = '/tmp/claude-0/s/625499367457/scratchpad'; X = S + '/rc1s3-sab'; G = X + '/src/zanzibar/graphindex/'; C, P, D = 'core.py', 'processor.py', 'wildcard.py'
M = [
('savepoint: Node values stay', C, "_ROW_CLASSES = (Node, Edge,", "_ROW_CLASSES = (Edge,"),
('savepoint: outbox values stay', C, "IndexEntity, DeltaOutbox)\n\n\n#", "IndexEntity)\n\n\n#"),
('savepoint: Edge values stay', C, "_ROW_CLASSES = (Node, Edge,", "_ROW_CLASSES = (Node,"),
('savepoint: Residue values stay', C, "Edge, Residue, ResidueRef, IndexEntity,", "Edge, ResidueRef, IndexEntity,"),
('savepoint: ResidueRef and IndexEntity values stay', C, "Edge, Residue, ResidueRef, IndexEntity,", "Edge, Residue,"),
('savepoint: listener only for a lock outside one', C, "    if not session.info.get(_FOLLOWS_SAVEPOINTS):", "    if not session.info.get(_FOLLOWS_SAVEPOINTS) and not session.in_nested_transaction():"),
('store lock not taken', D, "        self.idx._lock_store()\n        ids = [persisted_id(n) for n in people]", "        ids = [persisted_id(n) for n in people]"),
('reach not asked', D, "        if self.idx._any_reached(ids):", "        if False and self.idx._any_reached(ids):"),
('cap not asked', C, "        cap = self.max_closure_fanout if count > 0 else 0", "        cap = 0"),
('cap asked of removals', C, "        cap = self.max_closure_fanout if count > 0 else 0", "        cap = self.max_closure_fanout"),
('path limit not asked', C, "                if count > 0 and new > MAX_PATH_COUNT:", "                if False and new > MAX_PATH_COUNT:"),
('path limit asked of removals', C, "                if count > 0 and new > MAX_PATH_COUNT:", "                if new > MAX_PATH_COUNT:"),
('path multiplicity lost', C, "[(t, 0, n * count) for t, n in below.items()]", "[(t, 0, count) for t, n in below.items()]"),
('object reference count off', C, "count * len(subject_ids))\n\n    def _change_edges_piece", "count)\n\n    def _change_edges_piece"),
('held node keeps its count', C, "            set_committed_value(nodes[i], 'reference_count', nodes[i].reference_count + count)", "            pass"),
('implicit node not collected', C, "            if n.reference_count + count == 0 and n.implicit:\n                self._evict_node(n)                 # N15", "            if False:\n                self._evict_node(n)                 # N15"),
('a row is not derived', C, "                    derived=bool(self._writing_derived and direct > 0))", "                    derived=False)"),
('a loss is not reported', C, "                    self._emit(s, t, 'REMOVED', nodes)\n                    continue\n                if not (paths", "                    continue\n                if not (paths"),
('a gain below is not reported', C, "                    fresh.append(self._edge_row(s, t, d, n))\n                    self._emit(s, t, 'ADDED', nodes)", "                    fresh.append(self._edge_row(s, t, d, n))\n                    if d: self._emit(s, t, 'ADDED', nodes)"),
('bridges not built', D, "        self._ensure_bridges(obj)\n        self.idx._writing_derived = derived\n        try:\n            self.idx._change_edges_from_unreached", "        self.idx._writing_derived = derived\n        try:\n            self.idx._change_edges_from_unreached"),
('bridges not removed', D, "persisted_id(obj), -1)\n            self._maybe_remove_bridges(obj)", "persisted_id(obj), -1)"),
('cascade owed not marked', D, "        _note_cascade_owed(self, 'add_tuple' if add else 'remove_tuple', derived_write=derived)\n        # A bare", "        # A bare"),
('changed edges not forgotten', C, "                self.session.expunge(held)", "                pass"),
('removals before adds', P, "        for add in (True, False):\n            self._write_derived_people(", "        for add in (False, True):\n            self._write_derived_people("),
('exclusivity not asserted', D, "        self._assert_derived_exclusivity(relation, o_type)\n        self.idx._lock_store()\n        ids", "        self.idx._lock_store()\n        ids"),
]
env = dict(os.environ, PYTHONPATH=f'{X}:{X}/src'); narrow = ['tests/' + x for x in ('test_tk349_savepoints.py', 'test_tk349_edge_batch_guards.py', 'test_tk349_edge_batches.py')]
wide = ['tests/' + x for x in 'test_tk349_set_evaluation.py test_tk349_scope_fuzz.py test_tk349_dead_node_barrier.py test_tk349_named_scopes.py test_processor.py test_matrix.py test_parity_engine.py test_cascade_quiesce_gc.py test_tk111_path_count_bound.py test_reg17_closure_fanout_cap.py test_residue_ref_index.py'.split()]
def run(mods):
    r = subprocess.run(['nice', S + '/v313/bin/python', '-m', 'pytest', '-c', 'pytest.ini', '-q', '-p', 'no:cacheprovider', '--tb=line', '-x', *mods], cwd=X, env=env, capture_output=True, text=True)
    return r.returncode, (r.stdout.strip().splitlines() or [r.stderr[-200:]])[-1], [l[:200] for l in r.stdout.splitlines() if re.match(r'(FAILED|E  |/.*(Error|Violation|Exceeded))', l)][:2]
for name, f, a, b in M:
    if len(sys.argv) > 1 and sys.argv[1] not in name: continue
    src = open(G + f).read(); assert src.count(a) == 1, (name, src.count(a))
    try:
        open(G + f, 'w').write(src.replace(a, b)); got = run(narrow)
        print('NARROW', 'red  ' if got[0] == 1 else f'GREEN rc={got[0]}', name, '|', got[1], got[2], flush=True)
        if got[0] == 0: got = run(wide); print('   WIDE', 'red  ' if got[0] == 1 else f'GREEN rc={got[0]}', got[1], got[2], flush=True)
    finally: open(G + f, 'w').write(src)
print('SABDONE')
