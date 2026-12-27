"""TK-356 prototype: group (userset) subjects are answered from STORED derived state.

Reads: the userset itself is True; the few keys of its OWN object that rewrite to its
relation are evaluated from stored operands; every other key is read from the residue, as for
a person. Writes: only for CROSS shapes (shapes.py) does the processor also apply the self
rule to what it stores. No product file is changed; these are subclasses."""
import dataclasses

from zanzibar.graphindex.processor import DeltaProcessor, _EvalContext, _SetContext
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.graphindex.core import persisted_id

from shapes import Analysis


class ProtoWildcard(WildcardIndex):
    analysis: Analysis

    def configure(self, analysis: Analysis):
        self.analysis = analysis
        self.up = {k: analysis.up(*k) for k in analysis.ast}
        self.cross = analysis.cross_shapes()
        # only the keys the self rule can move need the userset evaluated at all
        self.moved = {k: set(analysis.changed(*k)) - {k} for k in self.cross}
        return self

    # -- reads ---------------------------------------------------------

    def _local(self, s_pred, s_type, relation) -> bool:
        return relation in self.up.get((s_type, s_pred), ())

    def _check_derived(self, s_pred, s_type, s_name, relation, o_type, o_name, reflexive=True):
        if reflexive and self._reflexive_reads and s_pred != '...' and s_name != '*' and o_name != '*':
            if (o_type, o_name) == (s_type, s_name):
                if relation == s_pred:
                    return True
                if self._local(s_pred, s_type, relation):
                    return self._derived_read_eval(s_pred, s_type, s_name, relation, o_type, o_name)
        else:
            return super()._check_derived(s_pred, s_type, s_name, relation, o_type, o_name,
                                          reflexive=reflexive)
        return super()._check_derived(s_pred, s_type, s_name, relation, o_type, o_name,
                                      reflexive=False)                  # the stored answer

    def _self_lookup(self, s_pred, s_type, s_name, result):
        seeds = self._seed_index[s_type, s_pred]
        for r1 in sorted(seeds):
            if r1 == s_pred or (s_type, r1) in self.schema_info.leaf_families:
                continue
            self._collect_reachable(self._get_concrete(r1, s_type, s_name), result)
            if (s_type, r1) in self.schema_info.subject_wildcard_shapes \
                    and self._entity_has_witness(s_type, s_name):
                self._collect_reachable(self._w_node(s_type, r1, 'any', create=False), result)
        if self.schema_info.derived_families:
            self._collect_residue_memberships(s_pred, s_type, s_name, result)
        # the userset's own object: a constant number of checks
        own = sorted(rel for (t, rel) in self._declared_keys() if t == s_type)
        ids = self.idx.resolve_node_ids([(rel, s_type, s_name, '') for rel in own])
        for rel in own:
            nid = ids.get((rel, s_type, s_name, ''))
            if self.check(s_pred, s_type, s_name, rel, s_type, s_name):
                if nid is None:
                    result.implicit_keys.add((s_type, s_name, rel))
                else:
                    result.node_ids.add(nid)
            elif nid is not None:
                result.node_ids.discard(nid)

    def _self_reverse_derived(self, relation, o_type, o_name, result):
        # only the object's own usersets can differ from the stored answer
        want = sorted((o_type, o_name, p) for (t, p) in self._declared_keys()
                      if t == o_type and (p == relation or self._local(p, t, relation)))
        markers_any = {(t, p) for (t, p, v) in result.markers if v == 'any'}
        ids = self.idx.resolve_node_ids([(p, t, n, '') for (t, n, p) in want])
        for (t, n, p) in want:
            member = self.check(p, t, n, relation, o_type, o_name)
            covered = (t, p) in markers_any
            nid = ids.get((p, t, n, ''))
            if nid is not None:
                result.node_ids.discard(nid)
                result.excluded_node_ids.discard(nid)
                if member and not covered:
                    result.node_ids.add(nid)
                elif covered and not member:
                    result.excluded_node_ids.add(nid)
            elif member and not covered:
                result.implicit_keys.add((t, n, p))
            elif covered and not member:
                result.implicit_excluded_keys.add((t, n, p))

    def _read_once(self, answer):
        return answer(self)                      # no re-reading loop left to protect

    def _read_processor(self):
        if self._self_read_proc is None:
            ProtoProcessor(self, self.schema_info.compiled)
        return self._self_read_proc


class Step1Wildcard(ProtoWildcard):
    """Build step 1 alone: reads only, stored state and the product processor unchanged. The
    keys the self rule can move for a CROSS shape are still evaluated live."""

    def _live(self, s_pred, s_type, relation, o_type):
        return (s_type, s_pred) in self.cross and (o_type, relation) in self.moved[s_type, s_pred]

    def _check_derived(self, s_pred, s_type, s_name, relation, o_type, o_name, reflexive=True):
        if (reflexive and s_pred != '...' and s_name != '*' and o_name != '*'
                and self._live(s_pred, s_type, relation, o_type)
                and not ((o_type, o_name) == (s_type, s_name) and relation == s_pred)):
            return self._derived_read_eval(s_pred, s_type, s_name, relation, o_type, o_name)
        return super()._check_derived(s_pred, s_type, s_name, relation, o_type, o_name,
                                      reflexive=reflexive)

    def _self_lookup(self, s_pred, s_type, s_name, result):
        super()._self_lookup(s_pred, s_type, s_name, result)
        keys = set()
        for t, rel in sorted(self.schema_info.derived_families):
            if self._live(s_pred, s_type, rel, t):
                for name in self._entity_names(t):
                    nid = self.idx.resolve_node_ids([(rel, t, name, '')]).get((rel, t, name, ''))
                    if self.check(s_pred, s_type, s_name, rel, t, name):
                        keys.add((t, name, rel))
                    elif nid is not None:
                        result.node_ids.discard(nid)
        self._add_keys(result, keys)

    def _self_reverse_derived(self, relation, o_type, o_name, result):
        super()._self_reverse_derived(relation, o_type, o_name, result)
        markers_any = {(t, p) for (t, p, v) in result.markers if v == 'any'}
        for t, p in sorted(self.cross):
            if not self._live(p, t, relation, o_type):
                continue
            for n in self._entity_names(t):
                member = self.check(p, t, n, relation, o_type, o_name)
                nid = self.idx.resolve_node_ids([(p, t, n, '')]).get((p, t, n, ''))
                covered = (t, p) in markers_any
                for ids, keys, want in ((result.node_ids, result.implicit_keys, member and not covered),
                                        (result.excluded_node_ids, result.implicit_excluded_keys,
                                         covered and not member)):
                    if nid is None:
                        keys.add((t, n, p)) if want else keys.discard((t, n, p))
                    else:
                        ids.add(nid) if want else ids.discard(nid)

    def _read_processor(self):
        if self._self_read_proc is None:
            DeltaProcessor(self, self.schema_info.compiled)
        return self._self_read_proc


class _ProtoContext(_SetContext):
    def __init__(self, proc, key, names):
        super().__init__(proc, key, names)
        widx = proc.widx
        # inert for the product processor (build step 1 runs it unchanged)
        cross = getattr(widx, 'cross', ()) if isinstance(proc, ProtoProcessor) else ()
        self.cross_answers = {}
        self.own_usersets = set()
        if not cross:
            return
        operands = [key, *(k for ops in self._leaves.values() for k in ops.keys)]
        found = set()
        for t, rel, n in operands:
            found |= {(p, t, n) for (t2, p) in cross
                      if t2 == t and (rel == p or rel in widx.up[t, p])}
        for r, t, n in list(self.subjects):
            if r != '...' and n != '*':
                found |= {(p, t, n) for (t2, p) in cross if t2 == t and (r == p or r in widx.up[t, p])}
        found = {s for s in found if (key[0], key[1]) in widx.moved[s[1], s[0]]}
        if names is not None:
            found &= set(names)
        # A key of the userset's OWN object that rewrites to it is never stored: a read
        # evaluates it. Readers from another
        # object are told whenever such a key is worked.
        self.own_usersets = {s for s in found if (s[1], s[2]) == (key[0], key[2])
                             and (key[1] == s[0] or key[1] in widx.up[s[1], s[0]])}
        found -= self.own_usersets
        for s in sorted(found):
            if s not in self.subjects or self.subjects[s] is None:
                self.subjects[s] = proc._node(*s)
                if self.subjects[s] is not None:
                    self._ids[s] = persisted_id(self.subjects[s])
            ctx = _EvalContext(proc, key[0], key[2], reflexive=True)
            self.cross_answers[s] = bool(proc.compiled.plans[key[0], key[1]].check_fn(ctx, s))
        proc.cross_evaluations += len(found)


class ProtoProcessor(DeltaProcessor):
    def __init__(self, widx, compiled):
        compiled = dataclasses.replace(compiled, plans=dict(compiled.plans))
        for k, plan in list(compiled.plans.items()):
            compiled.plans[k] = dataclasses.replace(plan, check_fn=_wrap(plan.check_fn))
        super().__init__(widx, compiled)
        self.cross_evaluations = 0
        self._settling = False

    def _expand(self, keys):
        widx = self.widx
        for key, scope in list(keys.items()):
            if scope is None:
                continue
            more = {(p, t, n) for r, t, n in scope if r != '...' and n != '*'
                    for (t2, p) in widx.cross if t2 == t and (r == p or r in widx.up[t, p])}
            if not more <= scope:
                keys[key] = scope | more
        return keys

    def _map_deltas_to_keys(self, rows):
        return self._expand(super()._map_deltas_to_keys(rows))

    def _evaluate_stratum(self, scopes):
        # One key at a time, as the product's test twin does: ``blocks.py`` has its own
        # evaluator, which the prototype does not extend.
        with self.idx._write_call(), self._stored_cache_scope():
            for key, scope in scopes.items():
                if scope is None:
                    self._reconcile(*key)
                else:
                    self._reconcile_subjects(*key, set(scope))

    def _fan_out_bumped(self, keys):
        super()._fan_out_bumped(keys)
        self._expand(keys)

    def _record_answers(self, key, ctx, new_stars):
        changed = super()._record_answers(key, ctx, new_stars)
        if ctx.own_usersets and not self._settling \
                and self.compiled.dependents.get((key[0], key[1])):
            self._schedule(self._bumped, key, set(ctx.own_usersets))
        return changed

    def reconcile(self, object_type, rel, obj_name):
        self._settling = True
        try:
            return super().reconcile(object_type, rel, obj_name)
        finally:
            self._settling = False


def _wrap(check_fn):
    def check(ctx, s):
        stored = getattr(ctx, 'cross_answers', None)
        if stored and s in stored:
            return stored[s]
        return check_fn(ctx, s)
    return check


# the processor builds its set context by name; the prototype's answers cross shapes too
import zanzibar.graphindex.processor as _processor_module  # noqa: E402

_processor_module._SetContext = _ProtoContext
