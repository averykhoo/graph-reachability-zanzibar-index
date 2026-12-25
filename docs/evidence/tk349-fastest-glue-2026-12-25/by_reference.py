"""Operands by reference: private prototype, patched onto a copy of the package from its root. ZFS=ref in the environment turns it on (compile time).
The last patch is for the lookup "who has this permission on this object", in both forms: it asks ``check`` once per userset that could be a member, and
each of those read the object's stored parents again.  They are now read once for the lookup (LOOKUP_ONCE=0: as shipped)."""
import re
from pathlib import Path
R=Path('src/zanzibar')
def sub(f,a,b,n=1):
    p=R/f; s=p.read_text(); assert s.count(a)==n,(f,a[:60],s.count(a)); p.write_text(s.replace(a,b))
B='schema/boolean.py'
sub(B,"from dataclasses import dataclass, replace\n","import os\nfrom dataclasses import dataclass, replace\n")
sub(B,"""                     ast: SchemaAST, out_rules: list):
""","""                     ast: SchemaAST, out_rules: list, by_ref: bool = False):
""")
sub(B,"""            if others:
                sub = others[0]""","""            if by_ref:
                for e2 in [x for x in others if referable(x)]:
                    if isinstance(e2, Computed):
                        nodes.append(PDerivedComputed(e2.relation, positive))
                    else:
                        nodes.append(PDerivedTTU(e2.target_rel, e2.tupleset_rel, positive, tuple(
                            sorted(_member_types(object_type, e2.tupleset_rel, ast, frozenset())))))
                others = [x for x in others if not referable(x)]
            if others:
                sub = others[0]""")
sub(B,"""    def build(e: Expr, positive: bool):
        if _is_pure""","""    def referable(e: Expr) -> bool:
        if isinstance(e, Computed):
            return True
        ts = ast.get((object_type, e.tupleset_rel))
        def star(x):
            return (any(r.wildcard for r in x.restrictions) if isinstance(x, Direct)
                    else any(map(star, getattr(x, 'children', ()))))
        return ts is not None and not star(ts)

    def build(e: Expr, positive: bool):
        if _is_pure""")
sub(B,"""            k = (object_type, n.relation)
            dep(k)
            dependents.setdefault(k, []).append(DependentEdge(key, 'computed'))""","""            k = (object_type, n.relation)
            if k in tainted:
                dep(k)
                dependents.setdefault(k, []).append(DependentEdge(key, 'computed'))
            else:
                target_feeders.setdefault(k, []).append(DependentEdge(key, 'computed'))""")
sub(B,"""        tree = _build_plan_tree(key, ast[key], tainted, ast, rules_and_filters)""","""        tree = _build_plan_tree(key, ast[key], tainted, ast, rules_and_filters,
                                by_ref='ref' in os.environ.get('ZFS', '')
                                and not schema_info.object_wildcard_shapes)""")
P='graphindex/processor.py'
sub(P,"""    def derived_check(self, rel: str, s: SubjectKey) -> bool:
        return self.proc.derived_check(""","""    def derived_check(self, rel: str, s: SubjectKey) -> bool:
        if (self.object_type, rel) not in self.proc.compiled.tainted:
            return self.proc.member_check(
                self.object_type, rel, self.obj_name, s, reflexive=self.reflexive)
        return self.proc.derived_check(""")
sub(P,"""        return self.proc.residue_stars(self.object_type, rel, self.obj_name)

    # -- derived-userset""","""        return self.proc.member_stars(self.object_type, rel, self.obj_name)

    # -- derived-userset""")
sub(P,"""                # delta on an (untainted) TTU target relation
                dep_t, dep_r = edge.dependent
""","""                # delta on an (untainted) TTU target relation
                dep_t, dep_r = edge.dependent
                if edge.via == 'computed':
                    self._schedule(keys, (dep_t, dep_r, o_name), scope)
                    continue
""")
sub(P,"""        _seen = _seen | {(object_type, rel)}
        names: set[str] = set()
        plan = self""","""        _seen = _seen | {(object_type, rel)}
        names: set[str] = set()
        if (object_type, rel) not in self.compiled.plans:
            return set(self.session.exec(select(Node.name).where(Node.store_id == self.store_id)
                       .where(Node.type == object_type).where(Node.predicate == rel)
                       .where(Node.wildcard == '')).all())
        plan = self""")
W='graphindex/wildcard.py'
sub(W,"""            elif spec.kind == 'derived-computed':
                out |= self._derived""","""            elif spec.kind == 'derived-computed' and (o_type, spec.predicate) not in tainted:
                out.add((o_type, o_name, spec.predicate))
                out |= self._untainted_reverse_userset_keys(spec.predicate, o_type, o_name)
            elif spec.kind == 'derived-computed':
                out |= self._derived""")
sub(W,"from typing import","import os\nfrom contextlib import nullcontext\nfrom typing import")
sub(W,"""            if self._reflexive_reads:
                self._self_reverse_derived(relation, o_type, o_name, result)
""","""            if self._reflexive_reads:
                # the two memos a write opens for its cascade, open here for this one lookup: nothing is kept after it
                once = os.environ.get('LOOKUP_ONCE', '1') == '1'
                with (self.idx._node_cache_scope() if once else nullcontext()), (
                        self._read_processor()._stored_cache_scope() if once else nullcontext()):
                    self._self_reverse_derived(relation, o_type, o_name, result)
""")
K='graphindex/bulk_backfill.py'
sub(K,"""        names: set[str] = set()
        plan = self.compiled.plans[(o_type, rel)]""","""        names: set[str] = set()
        if (o_type, rel) not in self.compiled.plans:
            return set(self.family_names.get((o_type, rel), ()))
        plan = self.compiled.plans[(o_type, rel)]""")

sub(K,"""        return self.bf._derived_check(self.object_type, rel, self.obj_name, s)""","""        return self.bf._member_check(self.object_type, rel, self.obj_name, s)""")
sub(K,"""        return self.bf._residue_stars(self.object_type, rel, self.obj_name)""","""        return self.bf._member_stars(self.object_type, rel, self.obj_name)""")
