"""The delta processor as it was before it could evaluate a SET of subjects: one plan
evaluation per subject, each with its own reads. The slow twin the ``test_tk349_*`` modules
compare the shipped one with.

Everything below ``_reconcile_subjects`` is the shipped code of commit 35fc5cb, moved here
unchanged. Do not "improve" it: its worth is that it shares only ``_EvalContext`` (one
subject, one read at a time) and the writers with the code it judges.
"""

from collections import deque
from types import MethodType

from sqlmodel import col, select

from zanzibar.graphindex.core import persisted_id
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.processor import (DeltaProcessor, Key, SubjectKey, _EvalContext,
                                           _refused_if_cut, _shape)


@_refused_if_cut
def per_key_solve_scc(self, sid: int, scheduled) -> None:
    """The solve of a recursive component one key at a time, parts inputs first: the shipped
    one before it took depth levels as blocks (TK-383). Kept unchanged, as the judge."""
    known: dict[Key, list[Key]] = {}
    waiting: set[Key] = set(scheduled)
    for k in sorted(waiting):
        plan = self.compiled.plans.get((k[0], k[1]))
        if plan is None or plan.scc != sid:
            raise InvariantViolation(f'_solve_scc({sid}): key {k} is not a member of SCC '
                                     f'{sorted(self.compiled.sccs[sid])}')
    read: set[Key] = set()
    with self.idx._write_call() as m, self._stored_cache_scope():
        while waiting:
            again = sorted(waiting & known.keys())
            if again:
                raise InvariantViolation(
                    f'_solve_scc({sid}): {again} read a key that was solved after them: '
                    f'the readers of a key and the inputs of a key disagree')
            found: dict[Key, list[Key]] = {}
            queue = deque(sorted(waiting))
            while queue:
                k = queue.popleft()
                if k not in found:
                    if k not in read:                 # one level of parents at a time
                        level = [i for i in (k, *queue) if i not in read]
                        self._read_structure(self._overlay(), level)
                        read.update(level)
                    found[k] = self._scc_inputs(k, sid)
                    queue.extend(i for i in found[k] if i not in known)
            known.update(found)
            self._reach_dependents(m, sorted(found))
            for part, cyclic in self._scc_parts(found):
                if waiting.isdisjoint(part):
                    continue
                m.breathe()
                if not all(self._was_declared(m, k, None) for k in part):
                    # with every other key known to wait, or by itself when that is too much
                    if not self._declare(dict.fromkeys(
                            [*part, *sorted((waiting & found.keys()) - set(part))]),
                            whole=False):
                        self._declare(dict.fromkeys(part))
                waiting.difference_update(part)
                # who reads a key follows from stored tuples alone, so it may be asked before
                # or after the key is written
                if cyclic:
                    readers = {k: self._scc_dependents(k, sid) for k in part}
                    self._solve_cycle(sid, part, readers)      # cleared: tell every reader
                else:
                    readers = {k: self._scc_dependents(k, sid) for k in part
                               if self.reconcile(*k)}
                inside = set(part)
                waiting.update(r for told in readers.values() for r in self._scc_told(told)
                               if r not in inside)


def object_by_object(proc):
    """Make the cascades of ``proc`` bring keys up to date one at a time, through
    ``reconcile`` / ``reconcile_subjects`` as they are on ``proc`` at the time of the call,
    instead of as blocks (``graphindex/blocks.py``), those of a recursive component too. For
    tests that watch or weaken the evaluation of one object."""
    def one_at_a_time(scopes):
        for (object_type, rel, obj_name), subjects in scopes.items():
            if subjects is None:
                proc.reconcile(object_type, rel, obj_name)
            else:
                proc.reconcile_subjects(object_type, rel, obj_name, subjects)
    proc._evaluate_stratum = one_at_a_time
    proc._solve_scc = MethodType(per_key_solve_scc, proc)
    return proc


class OneAtATime(DeltaProcessor):
    _solve_scc = per_key_solve_scc

    def _evaluate_stratum(self, scopes):
        """No blocks either: one key at a time."""
        for (object_type, rel, obj_name), subjects in scopes.items():
            if subjects is None:
                self.reconcile(object_type, rel, obj_name)
            else:
                self.reconcile_subjects(object_type, rel, obj_name, subjects)

    def _reconcile_subjects(self, object_type, rel, obj_name, subjects):
        return any([self._reconcile_subject(object_type, rel, obj_name, s)
                    for s in sorted(subjects)])

    def _reconcile_subject(self, object_type: str, rel: str, obj_name: str,
                           s: SubjectKey) -> bool:
        """Cheap path: reconcile one subject's membership representation.

        Canonical representation (deterministic across op orders, and the space rule
        'star-only members: zero edges'):
          * star-covered subjects hold NO edge -- they are answered by the residue:
            in ``neg`` iff expr-false;
          * uncovered BARE-ENTITY subjects hold an edge iff expr-true;
          * USERSET subjects never hold edges (a userset edge leaks through the
            closure to every member, defeating pointwise exclusion -- blind-audit
            P4): uncovered ones are in ``upos`` iff expr-true.
        Returns True iff anything changed."""
        plan = self.compiled.plans[(object_type, rel)]
        ctx = _EvalContext(self, object_type, obj_name)
        should = bool(plan.check_fn(ctx, s))

        sp, st, sn = s
        changed = False

        stars, neg, upos = self._residue_state(object_type, rel, obj_name)
        covered = _shape(sp, st) in stars
        s_node = self._node(sp, st, sn)

        if sp != '...':
            # userset subject: recorded in upos, never as an edge (P4).
            #
            # REACHABLE from the cascade -- corrected 2026-07-26 (zero-trust review
            # ZT-P0-2). The previous comment here claimed this branch was unreachable,
            # reasoning that _map_deltas_to_keys forces userset-subject deltas on
            # 'userset-storage' leaves to a full reconcile and that 'closure' leaves can
            # never see a userset-subject flip because "their stored subjects are bare".
            # That last step is FALSE: a closure leaf's stored subjects include stored
            # USERSETS ([T#P] restrictions), so a closure-leaf delta with
            # ``s_pred != '...'`` routes straight here via the ``subject(key, ...)``
            # branch. It is exactly the path the ZT-P0-1 escalation ran down: removing
            # ``group:g1#member -> group:g2#member`` produces closure-leaf deltas whose
            # subject is the userset ``group:g1#member`` on BOTH doc:x#a.0 and
            # doc:y#a.0, and both keys take this cheap path in one cascade round.
            #
            # ``s_node is None`` (below) was the proximate leak in that bug: with the
            # node already deleted by an earlier key of the same round, the recording
            # block was skipped wholesale and the earlier key's stale id was never
            # pruned. The primary fix is upstream -- _gc_subject_node's guard now really
            # scans (N3 withdrawn), so the node cannot be deleted while this residue
            # still records it. The escalation below is the SECOND barrier: reconciling
            # by name cannot prune an id whose node is gone, so hand the key to the
            # full-object path, which recomputes neg/upos wholesale from live candidates
            # and drops dead ids by construction. Same policy _map_deltas_to_keys
            # already applies when the subject node is missing at MAP time; this covers
            # the node disappearing mid-round, after the map was built.
            if s_node is None:
                return self._reconcile(object_type, rel, obj_name)
            want_upos = should and not covered
            want_neg = covered and not should
            if want_upos != (s_node.id in upos) or want_neg != (s_node.id in neg):
                (upos.add if want_upos else upos.discard)(persisted_id(s_node))
                (neg.add if want_neg else neg.discard)(persisted_id(s_node))
                self._store_residue(object_type, rel, obj_name, stars, neg, upos)
                changed = True
                if want_upos or want_neg:
                    # promote-on-record (state-functional form; mirrors _reconcile
                    # step 2d): a recorded userset subject must be explicit, or
                    # core's implicit-GC drops it at rc-0 and dangles the residue
                    # reference. The cheap path records here too, so it must promote.
                    if s_node.wildcard == '' and s_node.implicit:
                        self.idx.node(s_node.predicate, s_node.type, s_node.name,
                                      create_if_missing=False, implicit=False)
                else:
                    self._gc_subject_node(persisted_id(s_node))
            if changed:
                self._gc_public_node(object_type, rel, obj_name)
            return changed

        if s_node is None and (neg or upos) and self._residue_records_dead_id(
                object_type, rel, obj_name):
            # THE DEAD-NODE BARRIER (the bare twin of the escalation above). A bare
            # subject's node can be collected by an EARLIER key of the same round, after
            # the keys were mapped, while this residue still records its id. Nothing here
            # can tell WHICH dead id was this subject's, so the whole object is
            # recomputed, which keeps live candidates only.
            #
            # ⚠ PREMISE: node ids are never reused (``models.py::Node`` sets
            # ``sqlite_autoincrement``; a PostgreSQL identity column does not go back;
            # pinned by tests/test_tk154_stale_lookup_ids.py). If a later node could get
            # the dead id, the id would look live here and a stranger would inherit the
            # exclusion or the membership. ``Store`` refuses an old SQLite table without
            # AUTOINCREMENT (``TablesOutdated``); a bare ``WildcardIndex`` over one is not
            # covered. Docs: docs/tk349-changed-subjects-plan-2026-12-24.md section 5.
            return self._reconcile(object_type, rel, obj_name)

        want_edge = should and not covered
        obj_node = self._node(rel, object_type, obj_name)
        has_edge = (s_node is not None and obj_node is not None
                    and self.idx.direct_edge_exists_by_id(persisted_id(s_node), persisted_id(obj_node)))

        if want_edge and not has_edge:
            self._write_derived(s, object_type, rel, obj_name, add=True)
            changed = True
        elif not want_edge and has_edge:
            self._write_derived(s, object_type, rel, obj_name, add=False)
            changed = True

        # neg maintenance for this subject: star-covered ∧ expr-false ⇔ in neg.
        if s_node is not None:
            want_neg = covered and not should
            if want_neg != (s_node.id in neg):
                (neg.add if want_neg else neg.discard)(persisted_id(s_node))
                self._store_residue(object_type, rel, obj_name, stars, neg, upos)
                changed = True
        if changed:
            self._gc_public_node(object_type, rel, obj_name)
        return changed

    def _reconcile(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Full-object reconcile (§5.3): star fold, neg recompute, residue upsert,
        edge audit. Returns True iff anything changed (I9: fixpoint ⇒ False)."""
        plan = self.compiled.plans[(object_type, rel)]
        ctx = _EvalContext(self, object_type, obj_name)

        # (1) stars: the pinned star×boolean fold, compiled into stars_fn.
        stars = plan.stars_fn(ctx)

        # (2) neg candidates: concrete members of every negative-polarity leaf ∪ neg
        #     sets of every referenced derived leaf (any kind -- exclusions propagate
        #     up through residues); then neg = star-covered ∧ expr-false.
        candidates: dict[int, Node] = {}
        n: Node | None    # one name across the loops below; some bind Optional lookups
        for spec in plan.leaves:
            if spec.positive:
                continue
            for n in self._leaf_concretes(object_type, obj_name, spec):
                candidates[persisted_id(n)] = n
        for spec in plan.leaves:
            neg_ids = self._derived_leaf_neg_ids(object_type, obj_name, spec)
            nodes = self._nodes_by_ids(neg_ids)
            for nid in neg_ids:
                n = nodes.get(nid)
                if n is not None:
                    candidates[persisted_id(n)] = n

        # (2a) from-chain userset subjects of TTU leaves (oracle ttu_leaf identity
        #      rule; lookup-gate X4a). Evaluated by KEY -- a from-chain userset may
        #      have no node. A node is interned ONLY when the outcome must be
        #      recorded (upos: true+uncovered / neg: false+covered); the two
        #      residue-free outcomes are already answered exactly by the read path
        #      (covered+true -> stars, uncovered+false -> miss).
        for s in self._from_chain_keys(object_type, obj_name, plan):
            sp, st, sn = s
            n = self._node(sp, st, sn)
            if n is None:
                covered = _shape(sp, st) in stars
                should = bool(plan.check_fn(ctx, s))
                if should == covered:
                    continue
                # A recorded from-chain subject must be NON-implicit: it survives on
                # its upos/neg residue reference alone and is collected only by
                # _gc_subject_node (step 5). Interned implicit, core's implicit-GC
                # would drop it the moment its own refcount hit 0 -- dangling the
                # residue reference and drifting the canonical form (a self-referential
                # TTU parent, where this node doubles as the target relation's own
                # node, exposed this: add-then-remove left it explicit while a fresh
                # build interned it implicit). See docs/spec-deviations.md 2026-07-13.
                # NOTE: this fresh-intern covers only from-chain subjects that have NO
                # node yet; a PRE-EXISTING recorded node (e.g. a raw-write endpoint,
                # interned implicit) is promoted uniformly by the state-functional
                # promote pass after step 2c below (2026-07-17 generalization).
                n = self.idx.node(sp, st, sn, create_if_missing=True, implicit=False)
                # I3: a fresh concrete of a bridged shape must get its bridges
                self.widx._ensure_bridges(n)
            candidates[persisted_id(n)] = n

        neg: set[int] = set()
        for nid, n in candidates.items():
            if _shape(n.predicate, n.type) not in stars:
                continue
            if not plan.check_fn(ctx, (n.predicate, n.type, n.name)):
                neg.add(nid)

        # (2b) audit set: current derived incoming concretes ∪ concretes of every
        #      positive leaf ∪ step-2 candidates ∪ current upos members.
        audit: dict[int, Node] = dict(candidates)
        obj_node = self._node(rel, object_type, obj_name)
        if obj_node is not None:
            for n in self._incoming_concretes(persisted_id(obj_node)):
                audit[persisted_id(n)] = n
        for spec in plan.leaves:
            if not spec.positive:
                continue
            for n in self._leaf_concretes(object_type, obj_name, spec):
                audit[persisted_id(n)] = n
        old_stars, old_neg, old_upos = self._residue_state(object_type, rel, obj_name)
        upos_nodes = self._nodes_by_ids(old_upos)
        for nid in old_upos:
            n = upos_nodes.get(nid)
            if n is not None:
                audit[persisted_id(n)] = n

        # (2c) upos: userset-shaped audit members, recomputed wholesale (blind-audit
        #      P4 -- userset memberships are edge-free; wholesale recompute prunes
        #      stale ids the same way neg's does).
        upos: set[int] = set()
        for nid, n in audit.items():
            if n.predicate == '...' or n.wildcard != '':
                continue
            if _shape(n.predicate, n.type) in stars:
                continue                        # covered: answered by stars/neg
            if plan.check_fn(ctx, (n.predicate, n.type, n.name)):
                upos.add(nid)

        # (2d) promote-on-record (state-functional canonical form): every USERSET-
        #      shaped node recorded in neg/upos must be EXPLICIT, uniformly -- whether
        #      reconcile freshly interned it (step 2a) or it pre-existed as a raw-write
        #      endpoint (default implicit, core.py). A recorded subject survives on its
        #      residue reference alone; interned implicit, core's implicit-GC would drop
        #      it at rc-0, dangling the reference and drifting the canonical form vs a
        #      fresh build (which path -- parent-tuple-first vs grant-first -- ran first
        #      otherwise decided the flag). Bare-entity ('...') ids are DELIBERATELY
        #      excluded: their canonical convergence rests on the implicit-GC + full-
        #      reconcile-prune dance (_map_deltas_to_keys, P4 #1), and promoting them
        #      would strand rc-0 bare nodes in neg where a fresh build has no node at
        #      all. Un-recording demotes back (_gc_subject_node / _gc_public_node). See
        #      docs/spec-deviations.md 2026-07-13 + 2026-07-17.
        for nid in (neg | upos):
            n = audit.get(nid) or candidates.get(nid)
            if n is not None and n.predicate != '...' and n.wildcard == '' and n.implicit:
                # the node provably exists (audit/candidates member) -> create_if_missing
                # =False surfaces a bug rather than masking it by creating.
                self.idx.node(n.predicate, n.type, n.name,
                              create_if_missing=False, implicit=False)   # sticky promote

        # (3) upsert/delete the residue iff changed.
        residue_changed = (stars != old_stars) or (neg != old_neg) or (upos != old_upos)
        if residue_changed:
            self._store_residue(object_type, rel, obj_name, stars, neg, upos)

        # (4) edge audit over BARE-ENTITY subjects (userset subjects were settled in
        #     2c and must never hold edges -- P4).
        edges_changed = False
        for n in audit.values():
            if n.predicate != '...':
                continue
            edges_changed |= self._reconcile_subject(
                object_type, rel, obj_name, (n.predicate, n.type, n.name))

        # (5) subject-node GC: ids dropped from neg/upos may have been interned
        #     solely to anchor a cross-object recording (from-chain usersets, X4a);
        #     once nothing references them they must go, or add-then-remove stops
        #     being a row-multiset round trip.
        if residue_changed:
            for nid in (old_neg | old_upos) - (neg | upos):
                self._gc_subject_node(nid)

        if residue_changed or edges_changed:
            self._gc_public_node(object_type, rel, obj_name)
        return residue_changed or edges_changed

    def _incoming_concretes(self, obj_node_id: int) -> list[Node]:
        """Concrete subject nodes reaching obj (markers excluded)."""
        ids = self.idx.lookup_reverse(obj_node_id)
        if not ids:
            return []
        nodes = self.session.exec(
            select(Node).where(Node.store_id == self.store_id)
            .where(col(Node.id).in_(ids))
        ).all()
        return [n for n in nodes if n.wildcard == '']

    def _derived_leaf_neg_ids(self, object_type: str, obj_name: str, spec) -> set[int]:
        """The neg sets of one referenced derived leaf (§5.3 step 2): exclusions
        recorded in lower-strata residues must surface as candidates here, or a
        star-covered-but-excluded subject would silently ride this relation's stars."""
        if spec.kind == 'closure':
            return set()
        if spec.kind == 'derived-computed':
            return self._residue_state(object_type, spec.predicate, obj_name)[1]
        if spec.kind == 'derived-userset':
            # stored usersets x of (t, p): pull residue(x, p).neg
            out: set[int] = set()
            tree_node = self._find_leaf_node(spec)
            for x in self.stored_userset_subjects(object_type, obj_name, spec.predicate,
                                                  tree_node.subject_type,
                                                  tree_node.subject_predicate):
                out |= self._residue_state(tree_node.subject_type,
                                           tree_node.subject_predicate, x)[1]
            return out
        if spec.kind == 'derived-ttu':
            node = self._find_leaf_node(spec)
            out = set()
            for (pt, pn) in self.tupleset_parents(object_type, obj_name,
                                                  node.tupleset_rel, node.parent_types):
                if (pt, node.target_rel) in self.compiled.tainted:
                    out |= self._residue_state(pt, node.target_rel, pn)[1]
            return out
        raise TypeError(f'unknown leaf kind {spec.kind!r}')

    def _leaf_concretes(self, object_type: str, obj_name: str, spec) -> list[Node]:
        """Concrete members, on this object, of one plan leaf (any kind)."""
        if spec.kind == 'closure':
            # storage family: reverse concretes on the leaf node (closure includes
            # members flowing through userset nodes and processor-written derived edges)
            leaf_node = self._node(spec.predicate, object_type, obj_name)
            return [] if leaf_node is None else self._incoming_concretes(persisted_id(leaf_node))
        if spec.kind == 'derived-userset':
            # storage family: edge-justified incoming concretes on the leaf node, PLUS
            # -- for each stored userset X granted on this leaf ([T#P], P derived) --
            # the members of P(X). Those are userset-shaped memberships of a tainted
            # target: edge-free (P4), recorded only in X's residue upos, so lift them
            # here or the dependent never sees them (closes the
            # userset-subject-through-derived lookup-gate divergence, 2026-07-17;
            # analog of the X4b TTU lift below).
            leaf_node = self._node(spec.predicate, object_type, obj_name)
            out: dict[int, Node] = {}
            if leaf_node is not None:
                for n in self._incoming_concretes(persisted_id(leaf_node)):
                    out[persisted_id(n)] = n
            tree_node = self._find_leaf_node(spec)
            for x in self.stored_userset_subjects(object_type, obj_name, spec.predicate,
                                                  tree_node.subject_type,
                                                  tree_node.subject_predicate):
                for n in self._ttu_target_upos_nodes([(tree_node.subject_type, x)],
                                                     tree_node.subject_predicate):
                    out[persisted_id(n)] = n
            return list(out.values())
        if spec.kind == 'derived-computed':
            # edge-justified incoming concretes of the aliased relation's public node,
            # PLUS its edge-free userset memberships: a Computed alias over a tainted
            # relation reads that relation's residue upos (P4), so lift it here or the
            # alias never sees userset-shaped members (closes the
            # from-chain-through-computed-alias lookup-gate divergence, 2026-07-17;
            # analog of the X4b TTU lift below).
            d_node = self._node(spec.predicate, object_type, obj_name)
            out = {}
            if d_node is not None:
                for n in self._incoming_concretes(persisted_id(d_node)):
                    out[persisted_id(n)] = n
            for n in self._ttu_target_upos_nodes([(object_type, obj_name)], spec.predicate):
                out[persisted_id(n)] = n
            return list(out.values())
        if spec.kind == 'derived-ttu':
            node = self._find_leaf_node(spec)
            out = {}
            parents = self.tupleset_parents(object_type, obj_name,
                                            node.tupleset_rel, node.parent_types)
            for (pt, pn) in parents:
                p_node = self._node(node.target_rel, pt, pn)
                if p_node is not None:
                    for n in self._incoming_concretes(persisted_id(p_node)):
                        out[persisted_id(n)] = n
            # userset members of tainted targets are edge-free (P4): lift them from
            # the parents' residue upos, or the dependent never sees them (X4b)
            for n in self._ttu_target_upos_nodes(parents, node.target_rel):
                out[persisted_id(n)] = n
            return list(out.values())
        raise TypeError(f'unknown leaf kind {spec.kind!r}')

    def _ttu_target_upos_nodes(self, parents: list[tuple[str, str]], target: str
                               ) -> list[Node]:
        """Live userset-shaped members recorded in a tainted TTU target's residues
        (``upos``): usersets hold no edges (P4), so the dependent's enumeration must
        read them from the parents' residues, not the closure (lookup-gate X4b)."""
        out: list[Node] = []
        for (pt, pn) in parents:
            if (pt, target) not in self.compiled.tainted:
                continue
            upos_ids = self._residue_state(pt, target, pn)[2]
            nodes = self._nodes_by_ids(upos_ids)
            for nid in upos_ids:
                n = nodes.get(nid)
                if n is not None:
                    out.append(n)
        return out
