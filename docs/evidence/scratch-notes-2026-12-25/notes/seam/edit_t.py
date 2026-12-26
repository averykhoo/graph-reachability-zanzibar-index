import re
def ed(p, *reps):
    s=open(p).read()
    for a,b in reps:
        assert a in s, (p,a)
        s=s.replace(a,b)
    open(p,'w').write(s)
T='tests/'
ed(T+'test_reads.py',
 ('test_batched_resolution_serves_and_populates_the_n15_node_cache','test_batched_resolution_serves_and_fills_the_rows_of_a_write'),
 ('(`processor.py::_EvalContext.leaf_check`) and the N15 batch cache IS installed.','(`processor.py::_EvalContext.leaf_check`) and an ``Overlay`` IS open.'),
 ('`resolve_node_ids` reads and writes that cache exactly as `node` does','`resolve_node_ids` reads and fills it exactly as `node` does'),
 ("the batched resolution bypassed the N15 cache -- write-path regression'","the batched resolution bypassed the overlay -- write-path regression'"),
 ('widx.idx._node_cache_scope()','widx.idx._write_call()'),
 ('A miss recorded by `resolve_node_ids` is stored as `_MISSING`, so it must be','A miss recorded by `resolve_node_ids` is stored as None, so it must be'),
 ('creation choke point and overwrites the entry (N15);','creation choke point and overwrites the entry (`Overlay.create`);'),
)
ed(T+'test_reg14_residue_gc_elision.py',('(``idx._evict_node`` + ``session.delete``)','(``session.delete``)'),('        g.widx.idx._evict_node(chain_node)\n',''))
ed(T+'test_tk339_paranoia_worklist.py',('``ReachabilityIndex._flush_outbox`` (and clears the buffer, as the real one does).','``Overlay._send_flips`` (and clears the list, as the real one does).'),
 ("        self._outbox_buffer = []\n    monkeypatch.setattr(ReachabilityIndex, '_flush_outbox', stub)","        self.flips.clear()\n    monkeypatch.setattr(Overlay, '_send_flips', stub)"))
ed(T+'test_tk318_lookup_bitmap.py',("old.setattr(ReachabilityIndex, '_name_entity', lambda self, t, n: None)","old.setattr(Overlay, '_name_entities', lambda self, entities: None)"))
ed(T+'test_tk347_interrupted_write.py',
 ("        idx._node_cache, widx._residue_cache, store.proc._stored_cache = {}, {}, {}\n        idx._outbox_buffer, store.proc._tier_union = [{'stale': 1}], set()\n",
  "        store.session.info['zanzibar_overlays'] = {'left': Overlay(store.session, 'left')}\n        store.proc._stored_cache, store.proc._tier_union = {}, set()\n"),
 ("    assert (idx._node_cache, widx._residue_cache, store.proc._stored_cache,\n            store.proc._tier_union, idx._outbox_buffer) == (None, None, None, None, [])\n",
  "    assert not store.session.info.get('zanzibar_overlays')\n    assert (store.proc._stored_cache, store.proc._tier_union) == (None, None)\n"))
ed(T+'test_tk95_truncated_fanout_rollback.py',("assert widx.idx._node_cache is None, 'the N15 batch cache survived the failure'","assert not session.info.get('zanzibar_overlays'), 'the overlay survived the failure'"),
 ('    M3  core.py::_node_cache_scope   teardown on success only       P x3 red','    M3  overlay.py::write_call       teardown on success only       P x3 red'))
ed(T+'test_tk342_autoflush_off.py',("'note_edge_flips'),","'note_edge_flips note_node_writes'),"))
ed(T+'test_tk123_no_internal_refs.py',("    ('graphindex/core.py', 'ReachabilityIndex._add_db_edges_unsafe'): _CORRUPTION,\n    ('graphindex/core.py', 'ReachabilityIndex._add_indirect_edges_batch_unsafe'): _CORRUPTION,\n",
 "    ('graphindex/overlay.py', 'Overlay.change_direct'): _CORRUPTION,\n    ('graphindex/overlay.py', 'Overlay.change_block'): _CORRUPTION,\n"))
s=open(T+'test_tk312_scc_solve.py').read()
i=s.index("    assert w.proc._scc_dependents(('page', 'view', 'a'), 0)"); j=s.index("\n\ndef test_data_cycle_with_an_entry")
body=s[i:j].rstrip('\n'); s=s[:i]+"    with w.proc.idx._write_call():\n"+'\n'.join('    '+l if l else l for l in body.split('\n'))+'\n'+s[j:]
open(T+'test_tk312_scc_solve.py','w').write(s)
ed(T+'test_tk349_named_scopes.py',
 ("        old = frozenset() if row is None else frozenset(map(tuple, json.loads(row.stars)))\n        real(key, row, old, neg, upos)","        real(key, row, row.stars, neg, upos)"),
 ("        key, SimpleNamespace(stars=json.dumps(sorted(stars)), neg=json.dumps(sorted(neg)),\n                             upos=json.dumps(sorted(upos))), stars, neg, upos)","        key, Record(stars, frozenset(neg), frozenset(upos)), stars, neg, upos)"))
ed(T+'test_cascade_fixpoint_tier.py',
 ("self.cache_scope_open = self.graph.widx.idx._node_cache is not None","self.cache_scope_open = overlay.opened(self.graph.session, 'g') is not None"),
 ("runs the tier AFTER closing ``_node_cache_scope`` and","runs the tier AFTER closing its write call and"),
 ("Under ``store.advance_index`` an OUTER node-cache scope","Under ``store.advance_index`` an OUTER write call"),
 ("the fixpoint tier ran with the cascade node cache still installed","the fixpoint tier ran with the write call of the cascade still open"))
ed(T+'test_tk349_edge_batches.py',
 ('w.widx.idx._node_cache_scope()','w.widx.idx._write_call()'),
 ("    real = core.ReachabilityIndex._flush_outbox\n","    real = overlay.Overlay._send_flips\n"),
 ("        if len(self._outbox_buffer) == 4:                      # two people, two rows each\n            self._outbox_buffer.pop()\n","        if len(self.flips) == 4:                               # two people, two rows each\n            self.flips.pop()\n"),
 ("m.setattr(core.ReachabilityIndex, '_flush_outbox', lose_one)","m.setattr(overlay.Overlay, '_send_flips', lose_one)"),
 ("m.setattr(core, 'note_edge_flips'","m.setattr(overlay, 'note_edge_flips'"),
 ("monkeypatch.setattr(processor_module, 'IDS_PER_STATEMENT', limit)","monkeypatch.setattr(core, 'IDS_PER_STATEMENT', limit)"),
 ("monkeypatch.setattr(core, 'EDGE_ROWS_PER_BATCH', rows)","monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', rows)"),
 ("        pieces, piece = [], new.widx.idx._change_edges_piece\n\n        def spy(subject_ids, object_id, below, nodes, count, pieces=pieces, piece=piece):\n            pieces.append(len(subject_ids) * (len(below) + 1))\n            return piece(subject_ids, object_id, below, nodes, count)\n        new.widx.idx._change_edges_piece = spy\n",
  "        pieces, change = [], overlay.Overlay.change_direct\n\n        def spy(self, *a, pieces=pieces, change=change):\n            change(self, *a)\n            pieces.append(len(self.changed))\n        monkeypatch.setattr(overlay.Overlay, 'change_direct', spy)\n"),
 ("            assert 20 < max(pieces) <= rows, max(pieces)\n            new.session.rollback()\n","            assert 20 < max(pieces) <= rows, max(pieces)\n            monkeypatch.setattr(overlay.Overlay, 'change_direct', change)\n            new.session.rollback()\n"))
ed(T+'test_tk349_set_evaluation.py',
 ("        list(w.widx.idx._closure_rows(some, some))\n        list(w.widx.idx._closure_rows(some, None))\n","        with w.widx.idx._write_call() as m:\n            m.read_block(some, some)\n            m.read_into(some)\n"),
)
