"""
ParityEngine (boolean spec §8.4): one façade over oracle + set engine (both SetOps) +
graph backend + bitmap store simultaneously, asserting semantic lockstep after every operation.

Per op:
  * identical accept/reject on every stateful backend (same error family:
    AdmissionRejected -- narrowed from ValueError by TK110, 2026-10-13, so a
    non-refusal ValueError on every backend at once propagates instead of reading
    as a unanimous refusal);
  * on reject: I12 -- each backend's row multiset (ids ignored) is unchanged;
  * on accept: check-parity over the query grid (universe ∪ ghosts ∪ '*'), all
    backends vs the oracle (ground truth).

The oracle is check-only and stateless (rebuilt from the raw-tuple multiset per
comparison; see docs/spec-deviations.md #3) -- so per-op parity is *check* parity;
lookup/lookup_reverse are served by the graph backend (or the first set engine while a
boolean schema keeps the graph out, pre-P7) and pinned by their own dedicated tests.

Boolean schemas run 4-way since the P7 matrix flip: the graph joins automatically when
compile succeeds (its writes run the delta-processor cascade in-transaction, its post-op
runs the I9 fixpoint audit). A schema the graph refuses -- decision-15 scope, cyclic
derived dependencies -- is refused by ParityEngine too (TK-320: both backends refuse the
same schemas; there is no 3-way degrade).

The bitmap store (``_BitmapSide``, TK-332 stage E5, 2026-12-24) is a further independent side:
its own admission, its own evaluators, stored bitmaps only. It takes part in every rule above. Its
grid goes through ONE ``check_many`` (a snapshot of its own), plus the op's own tuple and a random
tenth through ``check``; it refuses undeclared reads like the set engines; and after every op it
runs its own audit, ``BitmapStore.verify``. What proves that the GRID reads the stored bitmaps,
without that audit: ``tests/test_matrix.py::test_the_parity_grid_reads_the_stored_bitmaps``.

Paranoia mode (spec §8.1) defaults ON: the graph store gets pre/post-commit invariant
checking (zanzibar.graphindex.invariants.install_paranoia) plus the per-op I12 snapshots here.
"""

from __future__ import annotations

import random
import tempfile
from types import EllipsisType
from collections import Counter

from sqlalchemy import event
from sqlalchemy import select as sa_select
from sqlmodel import Session, SQLModel, create_engine, select

from zanzibar import UndeclaredTypeOrRelation
from zanzibar.schema import AdmissionRejected
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.setengine import SetEngine, ALL_SETOPS
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import DEFAULT_SETOPS
from zanzibar.bitmapengine.models import BmEntity, BmObj, BmStore, BmSubj
from zanzibar.store.bitmap import BitmapStore
from zanzibar.store.models import TupleLog
from zanzibar.schema import (Entity, RelationalTriple, parse_openfga_schema,
                               parse_schema_ast, _iter_directs)
from tests.oracle import Oracle, OracleTuple
from tests.wildcard_helpers import make_wildcard_index, assert_wildcard_invariants

RawTuple = tuple[str, str, str, str, str, str]

GHOST_NAME = 'zz-ghost'


def _norm(pred: str | EllipsisType) -> str:
    return '...' if pred is Ellipsis else pred


def _fresh_session() -> Session:
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


class _GraphSide:
    """The graph backend: RuleSet rewrite fan-out into a WildcardIndex, plus the
    delta-processor cascade for schemas with derived (boolean) relations."""
    name = 'graph'

    def __init__(self, ruleset, *, paranoia: bool):
        self.ruleset = ruleset
        self.session, self.widx = make_wildcard_index(
            ruleset.schema_info, store_id='pg', paranoia=paranoia)
        self.proc = None
        if ruleset.compiled is not None and ruleset.compiled.plans:
            from zanzibar.graphindex.processor import DeltaProcessor
            self.proc = DeltaProcessor(self.widx, ruleset.compiled)

    def apply(self, raw: RawTuple, op: str) -> bool:
        from zanzibar.graphindex.outbox import outbox_watermark
        sp = Ellipsis if raw[0] == '...' else raw[0]
        triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
        fn = self.widx.add_tuple if op == 'add' else self.widx.remove_tuple
        try:
            wm = outbox_watermark(self.session, 'pg')
            for d in self.ruleset.apply(triple):
                fn(_norm(d.subject_predicate), d.subject.type, d.subject.name,
                   d.relation, d.object.type, d.object.name)
            if self.proc is not None:
                self.proc.run_cascade(wm)                # synchronous v1: same txn
            self.session.commit()
            return True
        except AdmissionRejected:
            self.session.rollback()
            return False

    def check(self, q) -> bool:
        return self.widx.check(*q)

    def snapshot(self):
        return snapshot_rows(self.session, 'pg')

    def post_op(self) -> None:
        assert_wildcard_invariants(self.widx)
        if self.proc is not None:
            self.proc.audit_fixpoint()                   # I9, all keys (paranoia dose)

    def close(self) -> None:
        self.session.close()


class _SetSide:
    def __init__(self, schema: str, object_wc, ops):
        self.name = f'set:{ops.name}'
        self.session = _fresh_session()
        self.store_id = 's_' + ops.name
        self.se = SetEngine(self.session, self.store_id, schema,
                            object_wildcard_shapes=object_wc, ops=ops)

    def apply(self, raw: RawTuple, op: str) -> bool:
        try:
            (self.se.add_tuple if op == 'add' else self.se.remove_tuple)(*raw)
            self.session.commit()
            return True
        except AdmissionRejected:
            self.session.rollback()
            return False

    def check(self, q) -> bool:
        return self.se.check(*q)

    def snapshot(self) -> Counter:
        rows = self.session.exec(
            select(RelationTuple).where(RelationTuple.store_id == self.store_id)).all()
        return Counter(
            (r.subject_predicate, r.subject_type, r.subject_name,
             r.relation, r.object_type, r.object_name) for r in rows)

    def post_op(self) -> None:
        pass

    def close(self) -> None:
        self.session.close()


def _file_session() -> tuple[Session, tempfile.TemporaryDirectory]:
    """A session on a new SQLite FILE in WAL mode, and its directory (clean it up last). There a
    ``BitmapStore`` read has a connection and a snapshot of its own; in memory it has neither."""
    where = tempfile.TemporaryDirectory(prefix='bm-side-')
    engine = create_engine(f'sqlite:///{where.name}/side.db')

    @event.listens_for(engine, 'connect')
    def _pragmas(connection, _record):
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA synchronous=OFF')        # no test here loses power
    SQLModel.metadata.create_all(engine)
    return Session(engine), where


class _BitmapSide:
    """The bitmap store, through its front door ``BitmapStore`` (TK-332). ``file``: on a SQLite
    file instead of in memory."""
    STORE_ID = 'bm'

    def __init__(self, schema: str, object_wc, ops=DEFAULT_SETOPS, *, file: bool = False):
        self.name = f'bitmap:{ops.name}'
        self._where = None
        if file:
            self.session, self._where = _file_session()
        else:
            self.session = _fresh_session()
        self.store = BitmapStore(self.session, self.STORE_ID, schema=schema,
                                 object_wildcard_shapes=object_wc, ops=ops)

    def apply(self, raw: RawTuple, op: str) -> bool:
        before = self.store.watermark()
        try:
            token = (self.store.add_tuple if op == 'add' else self.store.remove_tuple)(*raw)
        except AdmissionRejected:
            return False                    # the store has rolled back
        assert token >= before
        return True

    def check(self, q) -> bool:
        return self.store.check(*q)

    def check_many(self, requests) -> list[bool]:
        return self.store.check_many(requests)

    def snapshot(self) -> Counter:
        """Every row there is: tuples, log and view, the view's stamp and ordinals included."""
        rows: Counter = Counter()
        for model in (RelationTuple, TupleLog, BmStore, BmEntity, BmSubj, BmObj):
            table = model.__table__
            rows.update((table.name, *row) for row in self.session.execute(
                sa_select(table).where(table.c.store_id == self.STORE_ID)))
        self.session.rollback()
        return rows

    def post_op(self) -> None:
        # The lag before any other read: an untokened one would catch the view up.
        assert self.store.lag() == 0, f'{self.name}: the view is behind its own write'
        self.store.verify()

    def close(self) -> None:
        self.session.close()
        if self._where is not None:
            self.session.get_bind().dispose()
            self._where.cleanup()


class ParityEngine:
    """The default integration engine (spec §8.4): all backends in lockstep."""

    def __init__(self, schema: str, *,
                 object_wildcard_shapes: frozenset[tuple[str, str]] = frozenset(),
                 paranoia: bool = True,
                 grid_cap: int = 600,
                 seed: int = 0):
        self.schema = schema
        self.paranoia = paranoia
        self.grid_cap = grid_cap
        self._rng = random.Random(seed)
        self.ast = parse_schema_ast(schema)
        # TK185 step 4 (DEC-16): the types a read may name -- object types plus every type a
        # restriction names (a relation-less `type user` is named by some restriction in
        # every fixture this engine drives; one that is not would read as undeclared here and
        # fail loudly in `_assert_refused`, never silently).
        self._types = {t for (t, _) in self.ast} | {
            r.type for expr in self.ast.values() for d in _iter_directs(expr)
            for r in d.restrictions}

        # Since DEC-29 (TK-320, 2026-12-09) the backends accept the same schemas: a schema the
        # graph refuses is refused by the set engines too, so the compile below raising IS the
        # parity engine refusing the schema, and there is no 3-way degrade (the graph is
        # always present). ``graph_drop_reason`` stays, always None, for the many callers
        # that assert it.
        ruleset = parse_openfga_schema(schema, object_wildcard_shapes=object_wildcard_shapes)
        self.graph: _GraphSide | None = _GraphSide(ruleset, paranoia=paranoia)
        self.graph_drop_reason: str | None = None

        self.set_sides = [_SetSide(schema, object_wildcard_shapes, ops) for ops in ALL_SETOPS]
        self.bitmap = _BitmapSide(schema, object_wildcard_shapes)
        self.stateful = ([self.graph] if self.graph else []) + self.set_sides + [self.bitmap]
        #: the sides that REFUSE a read of an undeclared type or relation
        self.strict_sides = self.set_sides + [self.bitmap]
        # its own stream: drawing from ``_rng`` would move every sampled grid
        self._bitmap_rng = random.Random(f'bitmap {seed}')

        # BL-2: compiled leaf-predicate families ((object_type, '<rel>.<idx>')) and
        # derived families join the query grid (see `_grid`). Read off the facade's
        # `SchemaInfo` -- NOT `RuleSet.compiled.leaf_families`, a @property that
        # rebuilds a frozenset per call (and the facade is what every construction
        # route, including a store reopened from an existing DB, actually holds).
        # Both are empty on untainted
        # schemas (the graph is always present now: no 3-way degrade), so the grid is byte-identical to the pre-BL-2 grid there.
        self.leaf_families: frozenset[tuple[str, str]] = (
            self.graph.widx.schema_info.leaf_families if self.graph else frozenset())
        self.derived_families: frozenset[tuple[str, str]] = (
            self.graph.widx.schema_info.derived_families if self.graph else frozenset())

        # The raw-tuple set IS the oracle's input (set semantics: RelationTuple is unique).
        self.present: set[RawTuple] = set()
        # Names seen per entity type, for universe-∪-ghosts-∪-'*' grid construction.
        self._names_by_type: dict[str, set[str]] = {}

    # ------------------------------------------------------------------ #
    # Op API
    # ------------------------------------------------------------------ #

    def add_tuple(self, *raw: str) -> bool:
        return self._apply(tuple(raw), 'add')

    def remove_tuple(self, *raw: str) -> bool:
        return self._apply(tuple(raw), 'remove')

    def check(self, *q) -> bool:
        """Unanimous check across every backend + the oracle. A read naming an undeclared
        type or relation is refused by the set engines and the bitmap store (``UndeclaredTypeOrRelation``,
        raised from here too); the lenient graph index and the oracle must still agree."""
        if self._undeclared(q):
            answers = {'oracle': self._oracle().check(*q)}
            if self.graph is not None:
                answers['graph'] = self.graph.check(q)
            assert len(set(answers.values())) == 1, f'check disagreement on {q}: {answers}'
            self._assert_refused(q, 'check')
            return self.set_sides[0].check(q)        # raises UndeclaredTypeOrRelation
        answers = {b.name: b.check(q) for b in self.stateful}
        answers['oracle'] = self._oracle().check(*q)
        assert len(set(answers.values())) == 1, f'check disagreement on {q}: {answers}'
        return answers['oracle']

    def check_many(self, requests) -> list[bool]:
        """TK-315: every backend's ``check_many`` must equal its own N single checks AND the
        unanimous ``check`` answers, in order (the order is the thing a batch can get wrong).
        ``requests`` are six-part tuples; the batch with an undeclared read is not
        supported here (``check`` covers that refusal)."""
        reqs = [tuple(q) for q in requests]
        expected = [self.check(*q) for q in reqs]
        for b in self.stateful:
            got = (b.widx if b is self.graph else b if b is self.bitmap else b.se).check_many(reqs)
            assert got == expected, f'check_many disagreement on {b.name}: {got} != {expected}'
        return expected

    def lookup(self, *args):
        """Served by the richest live backend; cross-backend lookup parity is pinned by
        dedicated tests (the oracle cannot do lookups -- deviations log #3)."""
        side = self.graph if self.graph else self.set_sides[0]
        return (side.widx if self.graph else side.se).lookup(*args)

    def lookup_reverse(self, *args):
        side = self.graph if self.graph else self.set_sides[0]
        return (side.widx if self.graph else side.se).lookup_reverse(*args)

    def close(self) -> None:
        for b in self.stateful:
            b.close()

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    def _apply(self, raw: RawTuple, op: str) -> bool:
        if op == 'add' and raw in self.present:
            # Zanzibar raw tuples are a SET: a duplicate add is an idempotent no-op
            # (RelationTuple's unique constraint already makes the set engine no-op it; the
            # graph core is deliberately ref-counted for REWRITTEN fan-in -- two
            # different raw tuples may derive the same edge -- so raw-level
            # idempotence lives here, at the tuple API boundary). Found by the P8
            # stateful machine: add,add,remove diverged graph from oracle otherwise.
            return True

        pre = {b.name: b.snapshot() for b in self.stateful} if self.paranoia else {}

        results = {b.name: b.apply(raw, op) for b in self.stateful}
        decision = next(iter(results.values()))
        assert all(v == decision for v in results.values()), \
            f'accept/reject disagreement on {op} {raw}: {results}'

        if not decision:
            if self.paranoia:
                # I12: a rejected op leaves every backend's row multiset untouched.
                for b in self.stateful:
                    assert b.snapshot() == pre[b.name], \
                        f'I12 violated: {b.name} state changed by rejected {op} {raw}'
            return False

        (self.present.add if op == 'add' else self.present.discard)(raw)
        self._note_names(raw)
        for b in self.stateful:
            b.post_op()
        self._assert_grid_parity(context=f'{op} {raw}', last=raw)
        return True

    def _undeclared(self, q) -> bool:
        """Does the read name a type, relation or subject relation the schema does not
        declare (DEC-16 sec 2)? Decided from the AST here, independently of the engine's own
        validator, so a validator that waves a leaf through is caught."""
        sp, st, _, rel, ot, _ = q
        return (st not in self._types or (ot, rel) not in self.ast
                or (sp not in (None, '...') and (st, sp) not in self.ast))

    def _assert_refused(self, q, context: str) -> None:
        """Every strict side refuses the undeclared read ``q``, with one message."""
        messages = set()
        for b in self.strict_sides:
            try:
                got = b.check(q)
            except UndeclaredTypeOrRelation as e:
                messages.add(str(e))
                continue
            raise AssertionError(f'{b.name} answered {got} to the undeclared read {q} after '
                                 f'{context}; it must raise UndeclaredTypeOrRelation')
        assert len(messages) == 1, f'the strict sides refuse {q} differently: {messages}'

    def _note_names(self, raw: RawTuple) -> None:
        _, s_type, s_name, _, o_type, o_name = raw
        if s_name != '*':
            self._names_by_type.setdefault(s_type, set()).add(s_name)
        if o_name != '*':
            self._names_by_type.setdefault(o_type, set()).add(o_name)

    def _oracle(self) -> Oracle:
        return Oracle(self.schema, [OracleTuple(*r) for r in self.present])

    def _grid(self, last: RawTuple | None = None) -> list[tuple]:
        """Universe ∪ ghosts ∪ '*' (spec §8.4), derived from the schema's own shapes:
        subjects from Direct restrictions, targets from declared (object_type, relation)
        UNION the compiled leaf families (BL-2). Deterministically sampled down to
        grid_cap if large, then a deterministic per-leaf-family floor slice is appended
        AFTER the cap so sampling can never eat leaf coverage.

        Why leaf names must be queried at all (BL-2, 2026-08-21): every grid used to be
        built from DECLARED (object_type, relation) pairs, so a minted leaf predicate
        (`viewer.0`) was by construction never queried -- and the gate was blind to the
        leaf-name read leak. Observed on `viewer: editor but not banned` after writing
        user:alice editor doc:d1:
            check(alice,'viewer.0',doc:d1) = graph TRUE / sets False / oracle False
        (the write-time fan-out materializes the leaf edge; the read fell through to
        the ordinary edge probe). 1,728 target-position leaf-name comparisons over 9
        tainted fixtures: 201 divergences, ALL oracle=False graph=True. Leaf names are
        never hand-written here -- they come from the facade's SchemaInfo.leaf_families
        (empty => this grid is byte-identical to the pre-BL-2 grid).

        `last` is the op just applied; when given, the WRITE-LOCAL floor
        (`_write_local_floor`) is appended after the cap too -- TK117 (c)."""
        subject_shapes: set[tuple[str, str]] = set()
        for expr in self.ast.values():
            for direct in _iter_directs(expr):
                for r in direct.restrictions:
                    subject_shapes.add((r.type, r.predicate))
        # TK144 (challenge C2): every userset shape (T, p) also brings (T, r) for EVERY
        # declared relation r of T. OpenFGA's implicit userset self-relation reaches a
        # userset no restriction names -- model C's group:1#admin is a viewer of doc:1
        # through group#member, and stays one with every `[group#admin]` removed -- so a
        # grid built from restriction shapes alone cannot see a backend that enumerates
        # only own-object keys. This adds candidates and relaxes no property. Types with
        # NO userset shape get the bounded self floor below instead (`_self_floor`).
        for (t, p) in sorted(subject_shapes):
            if p != '...':
                subject_shapes.update((t, r) for (ot, r) in self.ast if ot == t)

        subjects: list[tuple[str, str, str]] = []
        for (s_type, s_pred) in sorted(subject_shapes):
            names = sorted(self._names_by_type.get(s_type, set()))
            for name in names + [GHOST_NAME, '*']:
                subjects.append((s_pred, s_type, name))

        if not subjects:
            # ANTI-VACUITY. A schema whose relations are all Computed/TTU declares
            # no Direct restriction, so `subject_shapes` is empty, so the grid is
            # empty -- and `_assert_grid_parity` would then loop zero times and
            # report parity for every backend after every op. That is the exact
            # failure `formal/conformance/grid.py::assert_grid_nonvacuous` was
            # written to close on the Lean side, and it had never crossed into
            # `tests/`. Ghost subjects over every declared type keep the grid
            # populated: the expected answer is False everywhere, so a backend
            # that invents a membership out of nothing is still caught.
            subjects = [('...', t, GHOST_NAME)
                        for t in sorted({o_type for (o_type, _) in self.ast})]

        queries: list[tuple] = []
        # Layer A (breadth, sampled): declared keys UNION leaf families, so leaf
        # targets enter the pre-cap pool. leaf_families empty => identical to
        # sorted(self.ast) and the pool (hence the sample) is unchanged.
        for (o_type, rel) in sorted(set(self.ast) | self.leaf_families):
            o_names = sorted(self._names_by_type.get(o_type, set()))
            for on in o_names + [GHOST_NAME]:
                for (sp, st, sn) in subjects:
                    queries.append((sp, st, sn, rel, o_type, on))

        targets = sorted(set(self.ast) | self.leaf_families)
        if len(queries) > self.grid_cap:
            queries = self._rng.sample(queries, self.grid_cap)
        if last is not None:
            queries += self._write_local_floor(last, subjects, targets, set(queries))
        queries += self._self_floor(subject_shapes, targets, set(queries))

        # Layer B (the GUARANTEE): per leaf family, a known subject and a '*'
        # subject × a known object name and a ghost; plus one junk dotted target
        # per derived family (the `foo.bar` control: a dotted name that is NOT a
        # compiled leaf must stay all-False everywhere). Appended after the cap,
        # rng-free, so it survives any grid_cap.
        if self.leaf_families:
            sp, st, sn = subjects[0]                # deterministic: first sorted shape
            for (o_type, leaf) in sorted(self.leaf_families):
                o_names = sorted(self._names_by_type.get(o_type, set()))
                for on in o_names[:1] + [GHOST_NAME]:
                    queries.append((sp, st, sn, leaf, o_type, on))
                    queries.append((sp, st, '*', leaf, o_type, on))
            for (o_type, rel) in sorted(self.derived_families):
                # '.zz-junk' can never collide with a real leaf: indices are numeric
                queries.append((sp, st, sn, f'{rel}.zz-junk', o_type, GHOST_NAME))
        return queries

    def _self_floor(self, subject_shapes: set[tuple[str, str]],
                    targets: list[tuple[str, str]], have: set[tuple]) -> list[tuple]:
        """TK144 review (2026-10-17): the implicit userset self-relation applies to EVERY
        declared ``(T, r)``, but the grid offers ``T:o#r`` as a subject only for types that
        have a userset shape (above), so 58 of 240 generated schemas left some declared
        ``(T, r)`` unasked and a backend that applied the rule only to types some
        ``[T#r]`` restriction names passed their grids. This floor asks, for every such
        ``(T, r)`` and the first known name ``o`` of ``T``, ``T:o#r`` against every target
        relation of ``T`` at ``o`` (the self hit and its same-object propagation).
        Rng-free, after the cap, and bounded by ``|declared|`` x ``|relations of T|``
        per type, instead of multiplying the uncapped write-local floor (adding every
        declared shape to ``subjects`` grew it 2-4x on ``tests/fga_schemas/``).

        Sabotage (2026-10-17, ``SAB144=S20``: the set engine's self hit only on types a
        ``[T#r]`` restriction names), ``tests/test_schema_shapes.py -k drives_clean``:
        with no mode ``3 passed``; S20 ``3 errors`` (heterogeneous_tupleset,
        userset_over_derived, wildcard_userset_cross), first ``check parity broken after
        add ('active_member', 'team', 't1', 'editor', 'folder', 'f1'): q=('editor',
        'folder', 'f1', 'editor', 'folder', 'f1') set:py=False oracle=True``; S20 with the
        instrument control G0 (this floor removed) ``3 passed`` -- so this floor, and
        nothing else in that module, catches it."""
        out: list[tuple] = []
        for (t, r) in sorted(self.ast):
            if (t, r) in subject_shapes:
                continue
            names = sorted(self._names_by_type.get(t, set()))[:1]
            for n in names:
                for (tt, rel) in targets:
                    if tt != t:
                        continue
                    q = (r, t, n, rel, t, n)
                    if q not in have:
                        have.add(q)
                        out.append(q)
        return out

    @staticmethod
    def _write_local_floor(last: RawTuple, subjects: list[tuple[str, str, str]],
                           targets: list[tuple[str, str]],
                           have: set[tuple]) -> list[tuple]:
        """TK117 (c): the queries AT THE OBJECT THE LAST OP WROTE -- the op's own tuple,
        plus every grid subject x every target relation on that object's type -- minus
        those the sample already holds. Rng-free and appended AFTER the cap, so the
        sample can never skip the op's own effect.

        Why (P10 re-run, `docs/p10-scope-audit-2026-09-27.md` sec 5 H7, witness 9):
        above `grid_cap` Layer A was a bare `rng.sample` with no floor, so a backend
        lie confined to the last write's own check escaped with probability about
        `(N - cap) / N` -- 8 of 20 seeds on `tests/fga_schemas/github.fga` after 14
        writes. Pinned by `tests/test_tk117_write_local_floor.py`.

        Below the cap this adds nothing -- the pool already holds every one of these
        queries, because the written object's name is noted before the grid is built --
        with ONE exception: an OBJECT-WILDCARD write. Its object is `*`, which the pool
        never lists (TK117 (a), still open), so the floor is the only place an object-`*`
        query is asked, and only at the object a write actually named.

        LIMIT, deliberately: effects that land on OTHER objects (a TTU child of the
        written object, an object that names the written userset) stay sampled."""
        _, _, _, _, o_type, o_name = last
        floor = [last]
        for (t_type, rel) in targets:
            if t_type != o_type:
                continue
            for (sp, st, sn) in subjects:
                floor.append((sp, st, sn, rel, o_type, o_name))
        out: list[tuple] = []
        for q in floor:
            if q not in have:
                have.add(q)
                out.append(q)
        return out

    def _assert_grid_parity(self, context: str, last: RawTuple | None = None) -> None:
        oracle = self._oracle()
        grid = self._grid(last)
        # A zero-length grid makes every assertion below unreachable and this
        # method a no-op that reports success -- see the anti-vacuity note in
        # `_grid`. Fail instead of passing silently.
        assert grid, (f'parity grid is EMPTY after {context}: nothing was '
                      f'compared, so this check passed vacuously')
        declared = [q for q in grid if not self._undeclared(q)]
        batch = dict(zip(declared, self.bitmap.check_many(declared), strict=True)) \
            if declared else {}
        single = {q for q in declared if q == last or self._bitmap_rng.random() < 0.1}
        for q in grid:
            expected = oracle.check(*q)
            # TK185 step 4 (DEC-16, owner 2026-11-01): a read naming an undeclared relation
            # (the BL-2 leaf targets `viewer.0`, the `.zz-junk` control) is REFUSED by the set
            # engine. The cell stays in the grid: the graph index is lenient and must still
            # answer as the oracle does (the BL-2 fence), and every strict side must refuse it.
            undeclared = self._undeclared(q)
            if undeclared:
                self._assert_refused(q, context)
            for b in self.stateful:
                if undeclared and b is not self.graph:
                    continue
                if b is self.bitmap:
                    assert batch[q] == expected, (
                        f'check parity broken after {context}: q={q} '
                        f'{b.name} check_many={batch[q]} oracle={expected}')
                    if q not in single:
                        continue
                got = b.check(q)
                assert got == expected, (
                    f'check parity broken after {context}: q={q} '
                    f'{b.name}={got} oracle={expected}')
