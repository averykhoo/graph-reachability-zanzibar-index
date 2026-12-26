p='src/zanzibar/graphindex/closure_stream.py'; s=open(p).read()
def sub(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
sub("""_CONTAINER = 1 << 16
""","""_CONTAINER = 1 << 16
#: How many different sets ``spread`` and ``counted`` remember at once.
_SHARED_SETS = 4096
""")
sub("""def strong_components(needs: dict[int, list[int]]) -> Iterator[list[int]]:
    \"\"\"The strongly connected parts of ``{node: [what it needs]}``, what is needed first.\"\"\"
    index: dict[int, int] = {}
    low: dict[int, int] = {}
    waiting: set[int] = set()
    stack: list[int] = []
""","""def strong_components(needs: dict[_Node, list[_Node]]) -> Iterator[list[_Node]]:
    \"\"\"The strongly connected parts of ``{node: [what it needs]}``, what is needed first.\"\"\"
    index: dict[_Node, int] = {}
    low: dict[_Node, int] = {}
    waiting: set[_Node] = set()
    stack: list[_Node] = []
""")
sub("""#: ``(subject predicate, subject type,""","""_Node = TypeVar('_Node', bound=Hashable)
#: ``(subject predicate, subject type,""")
sub("from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Protocol","from typing import TYPE_CHECKING, Any, Callable, Hashable, Iterable, Iterator, Protocol, TypeVar")
sub("""        self.evaluators: dict[int, list[tuple[str, Callable[[_Object], IdSet]]]] = defaultdict(list)
        for stratum in self.strata:
            for t, relation in stratum:
                if t in self.types:
                    self.evaluators[self.types[t]].append(
                        (relation, self._compile(self.plans[t, relation].tree)))
""","""        self.evaluators: dict[int, list[tuple[str, Callable[[_Object], IdSet]]]] = {
            number: [(relation, self._compile(self.plans[t, relation].tree))
                     for relation in self._boolean_relations(t)]
            for t, number in self.types.items()}
""")
sub("""    def _build_all(self) -> None:
""","""    def _boolean_relations(self, type_name: str) -> list[str]:
        \"\"\"The boolean relations of a type, each after those it reads on the SAME object. The
        strata do not say that: relations that are recursive together (``inherited: view from
        parent``, ``view: owner or inherited``) are one stratum, in no order. On one object they
        never go round in a circle (the parsers refuse a cycle of computed relations).\"\"\"
        reads = {relation: [leaf.relation for leaf in self.plans[t, relation].leaf_nodes
                            if isinstance(leaf, PDerivedComputed)]
                 for stratum in self.strata for t, relation in stratum if t == type_name}
        return [relation for part in strong_components(reads) for relation in part]

    def _build_all(self) -> None:
""")
sub("""            return lambda obj: obj.members.get(relation, self.nobody)
""","""            # Not ``get``: a relation read before it is worked out must stop the build. Taken for
            # empty, it would allow what a ``but not`` over it denies.
            return lambda obj: obj.members[relation]
""")
sub("""        got = self.spread.get(id(reached))
""","""        key = id(reached)
        got = self.spread.get(key)
""")
sub("self.spread[id(reached)] = (reached, out)","self.spread[key] = (reached, out)")
sub("len(self.spread) >= 4096","len(self.spread) >= _SHARED_SETS")
sub("len(self.counted) >= 4096","len(self.counted) >= _SHARED_SETS")
sub("""        state = {v: (nothing, 0) for v in boolean}
""","""        state = {v: (nothing, 0) for v in boolean}
        for v in boolean:
            part[v][0].members[part[v][1]] = self.nobody
""")
open(p,'w').write(s)
