"""
Set engine storage model + writes.

Stores ONLY raw set memberships; builds no closure. In-memory state is rebuilt from the
``RelationTuple`` table on open (replay). The evaluator (check/expand/lookups) is
added on top of this storage layer.
"""
# Provenance (moved out of the docstring, TK123 item 14): set-engine spec sec 6.3-6.5.
# Provenance (moved out of the docstring, TK123 item 14): spec §5, §6.1-6.2.

from __future__ import annotations

import json
import secrets
from collections import defaultdict
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass, field
import functools
import inspect
from itertools import chain, repeat
from types import EllipsisType
from typing import Any, ParamSpec, TypeVar, cast

from sqlalchemy import column as _sa_column, inspect as _sa_inspect
from sqlalchemy import select as _sa_select, table as _sa_table
from sqlmodel import Session, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar.bitmap_lookup import BitmapLookup, IdSource, require_id_source, resolve_lookup
from zanzibar.schema import (
    AdmissionRejected,
    CyclicDerivedDependency,
    UnsupportedByGraphIndex,
    wildcard_userset_restriction_shapes,
    Entity,
    RelationalTriple,
    norm_pred as _norm_pred,
    derive_schema_info,
    schema_filters,
    compile_ruleset,
    validate_store_id,
    RuleSet,
    validate_write_identifiers,
    Direct,
    Computed,
    TTU,
    Union,
    Intersection,
    Exclusion,
)
from zanzibar.schema.syntax import (DeclaredRelations, _iter_directs, declared_relations,
                                    explain_difference,
                                    first_schema_difference,
                                    no_restriction_message, tuple_text)
from zanzibar.schema.parser import _parse_schema_ast_checked
from zanzibar.schema.readcheck import (lists_subject_shape, refuse_undeclared_filter,
                                      refuse_undeclared_object, refuse_undeclared_subject)
from zanzibar.schema.tuplestr import (_LOOKUP_LONG, _REVERSE_LONG, _TUPLE_LONG, require_parts,
                                     shape_filter)
from zanzibar.schema.compiler import _validate_object_wildcard_shapes
from zanzibar.schema.errors import (PersistedSchemaRefused, SchemaMismatch,
                                    ShapeNoLongerAccepted, ZanzibarError,
                                    reject_ellipsis_predicate)
from .setops import SetOps, DEFAULT_SETOPS, require_setops
from zanzibar.schema.argcheck import (require_instance, require_optional_str, require_session,
                                      require_shapes, require_str)
from .models import RelationTuple
from . import memberset as ms
from .memberset import MemberSet
from .evaluator import Evaluator, Plan
from .objectview import ObjectView
from .write_journal import JournalEntry, missed_the_end, record_write

NodeKey = tuple[str, str, str]      # (type, name, predicate) flow-graph node
# A position-tagged flow key: a concrete NodeKey, or a star's 4-tuple
# ``(type, '*', pred, 'any'|'all')`` (see ``SetEngine._fk_subject``).
FlowKey = tuple[str, str, str] | tuple[str, str, str, str]
Shape = tuple[str, str]             # (type, predicate)
# (object type, relation, subject type, subject predicate, star subject) of a stored tuple
Family = tuple[str, str, str, str, bool]

#: What ``SetEngine._reset_state`` sets, all of it derived from the rows.
_STATE_ATTRS = ('interner', 'node_sets', 'member_of', '_flow_adj', '_edge_count',
                '_flow_built', '_shape_nodes', '_flow_node_refs', '_view')

_P = ParamSpec('_P')
_R = TypeVar('_R')


def _long_form_only(example: str, short: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    """A ``SetEngine`` method called with the wrong number of arguments (most often the
    ``Store`` short form, ``check("user:a", "viewer", "doc:1")``) raises a ``TypeError``
    that says which form ``SetEngine`` takes, as ``Store`` does, instead of Python's own
    "missing 3 required positional arguments". A correct positional call goes straight
    through; the binding is checked only on the way to an error, or for keywords."""
    # TK185 (C6, 0.1.2 install trial). Deliberately NOT the short form on SetEngine (row
    # decision 2026-11-01): it stays the six-part, interned-key engine.
    def decorate(fn: Callable[_P, _R]) -> Callable[_P, _R]:
        signature = inspect.signature(fn)
        params = [p for p in signature.parameters.values() if p.name != 'self']
        required = tuple(p.name for p in params if p.default is p.empty)
        low, high = len(required) + 1, len(params) + 1          # + self
        label = f'SetEngine.{fn.__name__}'
        noun = 'argument' if len(required) == 1 else 'arguments'
        form = f'{len(required)} {noun} ({", ".join(required)})'

        @functools.wraps(fn)
        def guarded(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            if not kwargs and low <= len(args) <= high:
                return fn(*args, **kwargs)
            try:
                signature.bind(*args, **kwargs)
            except TypeError as exc:
                count = len(args) - 1 + len(kwargs)
                why = (f'got {count}' if not low <= count + 1 <= high
                       else str(exc))
                raise TypeError(
                    f'{label}() takes {form}; {why}. SetEngine has only this form, with no '
                    f'{short} short form: write {example}, or call Store.{fn.__name__}, '
                    f'which takes both forms') from None
            return fn(*args, **kwargs)
        return guarded
    return decorate


_SUBJECT_SIDE = "'user:alice'"
_OBJECT_SIDE = "'doc:1'"


class UnloggedWriteRefused(ZanzibarError, RuntimeError):
    """A direct ``SetEngine.add_tuple``/``remove_tuple`` was refused because this
    engine is the set engine of a LOGGED store.

    ``add_tuple`` mutates ``RelationTuple`` -- the source of truth -- and appends NOTHING to
    ``TupleLog``. Standalone that is the whole contract (see ``log_governed``). But
    once a ``TupleSource`` owns the store, the log is what every other component reads:
    the graph index advances from it (``Store.catch_up``), replica set engines tail it
    (``TupleSource.catch_up_evaluator``), and the freshness tokens ARE log ids. A tuple
    that lands in ``RelationTuple`` without a log row is therefore invisible to all of them
    **for good** -- the index never learns of it, ``lag()`` reports 0 because there is no
    unapplied row to count, and nothing else detects the source/index divergence. It is
    silent, permanent, and in the fail-OPEN direction when the bypassed write is a
    ``remove`` (the grant stays materialized in the index and keeps answering ALLOW).

    ``TupleSource.add``/``remove`` are the only sanctioned write path: they take the
    per-store lock, catch the set engine up, validate against CURRENT committed state,
    and land the tuple and its log row in ONE transaction. This exception exists so the
    bypass fails LOUDLY at the call instead of corrupting the store quietly."""
    # Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-8a.


class SetEngineStateLost(ZanzibarError, RuntimeError):
    """A set engine refused a read or a write because its in-memory state was dropped.

    That happens when taking rolled-back writes out of memory, or a rebuild, failed part way:
    what was left could have answered ALLOW for a tuple that is not stored. The stored tuples
    are unaffected. RECOVERABLE: rebuild from them with ``Store.refresh()``,
    ``TupleSource.refresh_evaluator()`` or, on a standalone engine, ``SetEngine.rebuild()``."""
    # Provenance: TK-341.

    def __init__(self, store_id: str):
        self.store_id = store_id
        super().__init__(
            f'the set engine of store {store_id!r} has no usable in-memory state: undoing a '
            f'rolled-back write, or a rebuild, failed part way, and answering from what was '
            f'left could be wrong. The stored tuples are unaffected. Rebuild from them: '
            f'refresh() on a Store, refresh_evaluator() on a TupleSource, rebuild() on a '
            f'standalone SetEngine')


class _LostState:
    """Stands in for each ``_STATE_ATTRS`` container after ``SetEngine._discard_state``: any
    use raises ``SetEngineStateLost``. A sentinel, not a flag, so no read or write path can
    forget to look and the normal ones pay nothing."""
    __slots__ = ('_store_id',)

    def __init__(self, store_id: str):
        self._store_id = store_id

    def _refuse(self, *_args: Any) -> Any:
        raise SetEngineStateLost(self._store_id)

    __getattr__ = __getitem__ = __setitem__ = __delitem__ = __contains__ = _refuse
    __iter__ = __len__ = __bool__ = __eq__ = _refuse
    __hash__ = None  # type: ignore[assignment]


class StaleLookupIds(ZanzibarError, KeyError):
    """``result_keys`` / ``excluded_keys`` refused to translate a lookup result whose ids
    may no longer name what they named when the lookup ran.

    Set-engine ids are recycled instance-local handles and graph ids are ``Node`` row
    ids; both are valid only for the snapshot the lookup read. A ``KeyError`` subclass
    (the bare ``KeyError`` it replaces). ``field`` is ``'node_ids'`` or
    ``'excluded_node_ids'``; ``ids`` are the first offending ids (empty when the whole
    result is stale). RECOVERABLE: run the lookup again and translate the new result
    before the next write."""
    # Provenance: TK154 (docs/tk154-stale-lookup-ids-2026-10-16.md); defined here because
    # the set engine cannot import ``zanzibar.store``, which raises it too.

    def __init__(self, field: str, ids: list[int], reason: str):
        self.field = field
        self.ids = list(ids)
        self.reason = reason
        shown = f' {self.ids[:5]}' if self.ids else ''
        super().__init__(f'{field}{shown} of this lookup result cannot be translated: '
                         f'{reason}; run the lookup again and translate the new result '
                         f'before the next write')

    def __str__(self) -> str:
        return str(self.args[0])   # KeyError.__str__ would repr() the message

    def __reduce__(self):
        # args holds only the message, so the default pickle/copy path would call
        # __init__(message) and fail; rebuild from the three fields instead (a worker
        # process can raise this across a process boundary).
        return (self.__class__, (self.field, self.ids, self.reason))


class _KeptMoving(StaleLookupIds):
    """A read of several statements that writers moved every time it was tried, and could not
    be held off (TK-387). Apart from its parent: ``Store.check`` answers this one from the set
    engine."""


def _reject_unlogged_write(engine: 'SetEngine', op: str) -> None:
    """Raise ``UnloggedWriteRefused`` naming the op and the sanctioned replacement.

    Two ways in, one refusal: the engine a ``TupleSource`` owns (ZT-P1-8a), and since
    TK140 ANY ``SetEngine`` on a store id that has a ``SchemaRecord`` -- a second,
    standalone engine opened on a store a ``Store`` owns
    (``docs/tk140-one-write-path-per-store-2026-10-13.md``)."""
    # REFUSED SHAPE (ZT-P1-8a, TK140): a direct SetEngine write on a log-governed store id
    # (one a TupleSource owns, or that has a SchemaRecord).
    # WHY: it changes RelationTuple with no TupleLog row, so the graph index, replica
    # evaluators and at_least tokens never see it while lag() reports 0. An unlogged
    # REMOVE leaves the grant ALLOWed by Store.check, and Store can then
    # no longer revoke it (0.0.4 trial BROKEN-2, p12).
    # INSTEAD: write through Store.add_tuple/remove_tuple (or TupleSource.add/
    # remove); for a standalone engine, use a store id no Store owns.
    # Provenance: zero-trust review ZT-P1-8a, TK140.
    raise UnloggedWriteRefused(
        f'SetEngine.{op} is refused on store {engine.store_id!r}: the store is tuple-LOGGED '
        f'(a Store/TupleSource owns it -- it has a SchemaRecord), and a direct '
        f'write mutates RelationTuple without appending to TupleLog -- so the graph index, '
        f'replica evaluators and every at_least freshness token would silently miss it, '
        f'permanently, while lag() reports 0. Write '
        f'through TupleSource.{"add" if op == "add_tuple" else "remove"}() '
        f'(or Store.{op}()), which locks, catches up, validates and appends '
        f'the log row in the same transaction. A standalone SetEngine needs a store id '
        f'that no Store owns.')


#: TK140: the connected store's ``SchemaRecord`` table, named by STRING so this package
#: keeps importing nothing from ``zanzibar.store`` (the composition layer imports
#: the backends, never the reverse). A ``SchemaRecord`` row is the governance marker: the
#: first ``Store`` / ``save_schema`` writes it, it is write-once, and it exists
#: from the moment a store is claimed -- while its log is still EMPTY, which is why the
#: marker is this row and not "has a TupleLog row". Pinned equal to
#: ``SchemaRecord.__tablename__`` by ``tests/test_tk140_one_write_path.py``, so a rename
#: cannot silently turn the probe into "never governed".
SCHEMA_RECORD_TABLE = 'zanzibar_schema_record'
_SCHEMA_RECORD = _sa_table(SCHEMA_RECORD_TABLE, _sa_column('store_id'),
                           _sa_column('schema_text'), _sa_column('object_wildcard_shapes'))


def store_has_schema_record(session: Session, store_id: str) -> bool:
    """True when ``store_id`` has a ``SchemaRecord`` row, i.e. a ``Store`` /
    ``TupleSource`` owns it and its writes must go through the log.

    ``has_table`` first: a process that only ever imported ``zanzibar.setengine`` never
    registered the connected-store models, so ``create_all`` did not create the table, and
    on PostgreSQL a SELECT from a missing table would ABORT the caller's transaction. No
    table means no connected store anywhere in this database, so: not governed."""
    # Provenance (moved out of the docstring, TK123 item 14): TK140.
    if not _sa_inspect(session.connection()).has_table(SCHEMA_RECORD_TABLE):
        return False
    with session.no_autoflush:
        row = session.execute(
            _sa_select(_SCHEMA_RECORD.c.store_id)
            .where(_SCHEMA_RECORD.c.store_id == store_id)
            .limit(1)
        ).first()
    return row is not None


def _schema_record_row(session: Session, store_id: str):
    """``(schema_text, object_wildcard_shapes_json)`` of ``store_id``'s ``SchemaRecord``,
    or ``None`` when it has none (TK123 A53). Same ``has_table`` guard and raw-table read
    as ``store_has_schema_record``; read ONCE, at construction."""
    if not _sa_inspect(session.connection()).has_table(SCHEMA_RECORD_TABLE):
        return None
    with session.no_autoflush:
        return session.execute(
            _sa_select(_SCHEMA_RECORD.c.schema_text, _SCHEMA_RECORD.c.object_wildcard_shapes)
            .where(_SCHEMA_RECORD.c.store_id == store_id)
            .limit(1)
        ).first()


def _record_shapes(record) -> frozenset:
    """The ``object_wildcard_shapes`` of a ``_schema_record_row`` result."""
    return frozenset(tuple(s) for s in json.loads(record[1]))


def _refuse_record_shapes(store_id: str, record, ast, declared_types) -> None:
    """Raise ``PersistedSchemaRefused`` if the record's PERSISTED object-wildcard shapes
    are refused against ``ast`` (the record's own parsed text) -- TK147."""
    try:
        _validate_object_wildcard_shapes(ast, _record_shapes(record), declared_types)
    except ShapeNoLongerAccepted as stored:
        raise PersistedSchemaRefused(store_id, stored) from stored


def _refuse_persisted_shape(session: Session, store_id: str) -> None:
    """Called when the schema text given to ``SetEngine`` (or read from the store, when
    none was given) or its ``object_wildcard_shapes`` use a shape this version refuses:
    raise ``PersistedSchemaRefused`` if ``store_id``'s PERSISTED schema (text or shapes)
    is refused, and return otherwise (the caller re-raises its own refusal of an input
    that is only the caller's)."""
    # TK153 F17: the old text passed again used to surface as the bare parser refusal, with
    # nothing saying the STORE is the thing that cannot open. TK147: the shapes too.
    record = _schema_record_row(session, store_id)
    if record is None:
        return
    try:
        ast, declared_types = _parse_schema_ast_checked(record[0])
    except ShapeNoLongerAccepted as stored:
        raise PersistedSchemaRefused(store_id, stored) from stored
    _refuse_record_shapes(store_id, record, ast, declared_types)


def _assert_schema_matches_record(store_id: str, record, schema: str, ast,
                                  object_wildcard_shapes, declared_types=frozenset()) -> None:
    """Raise ``SchemaMismatch`` unless ``(schema, object_wildcard_shapes)`` is the
    store's persisted schema (TK123 A53).

    The comparison is ``store.schema_io.ensure_schema``'s (`TK136`): equal
    declared object-wildcard shapes, and the texts parse to an equal ``SchemaAST`` (so
    whitespace, comments and the order of type blocks or ``define`` lines do not matter).
    Identical text short-circuits, so the store's own opens (``open_set_engine`` passes
    the stored text) never re-parse. A persisted schema this version refuses (text, or
    since TK147 its object-wildcard shapes) raises ``PersistedSchemaRefused`` FIRST,
    whatever was passed: one type for one cause (TK153 F17)."""
    stored_text, _stored_shapes_json = record
    stored_shapes = _record_shapes(record)
    if stored_text == schema:
        stored_ast, stored_declared = ast, declared_types
    else:
        try:
            stored_ast, stored_declared = _parse_schema_ast_checked(stored_text)
        except ShapeNoLongerAccepted as e:
            # TK153 F17: the same type every other entry point raises for a stored text a
            # newer version refuses (it was SchemaMismatch here, a third type for one cause).
            raise PersistedSchemaRefused(store_id, e) from e
    _refuse_record_shapes(store_id, record, stored_ast, stored_declared)
    if stored_shapes != frozenset(object_wildcard_shapes):
        raise SchemaMismatch(
            f'SetEngine on store {store_id!r}: its object_wildcard_shapes disagree with the '
            f'persisted schema of this store (a Store owns this store id, and schemas are '
            f'write-once). Open it with the persisted schema -- '
            f'zanzibar.store.open_set_engine(session, {store_id!r}) loads it -- or '
            f'use a store id no Store owns.')
    if stored_text == schema:
        return
    diff = first_schema_difference(stored_ast, ast)     # TK123 item 18
    if diff is not None:
        diff = (diff.replace('only in the first schema', 'only in the persisted schema')
                    .replace('only in the second schema', 'only in the schema passed here'))
        raise SchemaMismatch(
            f'SetEngine on store {store_id!r}: the schema passed here disagrees with the '
            f'persisted schema of this store, first at {explain_difference(diff)} '
            f'(a Store owns this store id, and schemas '
            f'are write-once). Answering under a different schema would give different '
            f'answers from the same tuples, e.g. a dropped "but not" reads as ALLOW. Open '
            f'it with the persisted schema -- zanzibar.store.open_set_engine('
            f'session, {store_id!r}) loads it -- or use a store id no Store owns.')


def _drive(gen):
    """Run a generator-structured recursive evaluation on an explicit HEAP stack
    (zero-trust review ZT-P1-6).

    ``check``/``expand`` are depth-linear in the userset chain: a 1,500-long
    ``group#member`` chain is accepted by the (iterative) write path and then made
    EVERY read on that subgraph raise ``RecursionError`` -- permanently, and
    ``lookup`` worst of all since it sweeps every declared ``(type, relation)``.
    The recursion is now heap-allocated instead of bounded: each evaluator function
    is a generator whose recursive calls are ``x = yield f(...)``; this driver pushes
    the yielded sub-generator, runs it, and sends its return value back to the
    caller. Depth is limited by memory, not by ``sys.getrecursionlimit()``.

    The rewrite is MECHANICAL and semantics-preserving by construction: control flow,
    evaluation order, short-circuiting, the Tarjan-lowlink memo guard and the
    provisional-False/empty cycle answer are the same statements in the same order --
    only the frames moved from the C/interpreter stack to this list. ``yield from``
    is deliberately NOT used: delegation chains are walked per ``send``, which would
    reintroduce a depth-linear cost (and, in CPython, C-stack recursion).

    An exception raised inside a frame propagates out of ``send`` and therefore out
    of ``_drive`` -- same observable behavior as the recursive form, which likewise
    abandoned the whole evaluation."""
    stack = [gen]
    value = None
    while True:
        try:
            sub = stack[-1].send(value)
        except StopIteration as done:
            stack.pop()
            value = done.value
            if not stack:
                return value
            continue
        stack.append(sub)
        value = None


class _LookupShared:
    """TK-228: the memo ONE ``lookup`` shares across all its checks (never across lookups: the
    interner is stable only within one read, N7, and the subject is fixed per lookup).

    ``memo`` holds only CLEAN ``sat`` answers: a frame is promoted here only when its whole
    subtree saw no in-stack hit and no call-local memo hit, so the value is root-independent
    (the audit's refuted naive shared memo promoted root-of-cycle entries, which are the
    cycle-broken answer relative to THEIR root; docs/perf-round6-audit-2026-08.md R6-1).
    ``unpromoted`` counts frames the lowlink guard memoized call-locally instead. It is NOT zero
    on every admitted state: a stored TTU parent cycle (folder b parent a, a parent b, w parent a)
    is admitted, reaches an in-stack hit, and gives ``unpromoted > 0``
    (``tests/test_tk228_lookup_shared_memo.py::test_admitted_ttu_cycle_fires_the_rule``). The
    rule is a fail-closed belt there, not what keeps answers right: recursion through
    ``but not`` is refused at parse (``_validate_stratified_negation``), so every admitted cycle
    is positive, and a cycle-broken answer in a positive cycle equals the fresh one (a 48,960-
    comparison fuzz found 0 mismatches even with the naive memo; docs/tk228-lookup-measurement-
    2026-12-09.md 8.1). The rule matters only if a negative cycle ever becomes reachable (the
    hand-built cyclic AST test). ``promoted`` counts promotions."""
    __slots__ = ('memo', 'inst_memo', 'promoted', 'unpromoted')

    def __init__(self) -> None:
        self.memo: dict[tuple[str, str, str], bool] = {}
        self.inst_memo: dict[str, set[str]] = {}
        self.promoted = 0
        self.unpromoted = 0


@dataclass(eq=True)
class SetLookupResult:
    """What ``SetEngine.lookup`` / ``lookup_reverse`` return: concrete result ids plus
    symbolic wildcard markers and their exclusions.

    Named ``SetLookupResult`` so it is never mistaken for the graph index's
    ``zanzibar.LookupResult`` (which ``Store.lookup`` returns); the three fields have
    the same names and meanings in both. A dataclass: build one by keyword
    (``SetLookupResult(node_ids={1}, markers=set(), excluded_node_ids=set())``) and
    compare with ``==``.

    ``node_ids`` are INSTANCE-LOCAL interner ids: the interner recycles int32 handles,
    so an id means nothing to another engine instance (or process) over the same
    store, and the same holds for ``excluded_node_ids``. ``SetEngine.result_keys`` and
    ``SetEngine.excluded_keys`` translate them to the stable ``(type, name, predicate)``
    surrogate keys, and both refuse with ``StaleLookupIds`` once any id has been freed
    (a remove, or a catch-up applying one), the engine rebuilt, or the result came from
    another instance; ``markers`` are already portable ``(type, predicate)`` shapes. The
    portable form for any service boundary is all three -- a marker sent without its
    exclusions over-grants."""

    #: concrete result ids
    node_ids: set[int] = field(default_factory=set)
    #: (type, predicate) star shapes
    markers: set[tuple[str, str]] = field(default_factory=set)
    #: "everything of a marker's shape EXCEPT these" (the graph index field's name and
    #: meaning): interned concrete ids a marker would cover but ``check`` refutes.
    #: Callers subtract it from the marker. ``lookup`` fills it for a ``but not`` /
    #: ``and`` under an object wildcard; ``lookup_reverse`` fills it from ``expand``'s
    #: ``neg`` for a ``but not`` / ``and`` under a subject wildcard such as ``[user:*]``.
    # Provenance: TK116 (docs/tk116-oracle-only-setengine-2026-10-04.md sec 2) and TK139
    # (docs/tk139-lookup-reverse-exclusions-2026-10-13.md).
    excluded_node_ids: set[int] = field(default_factory=set)
    #: TK154: the id map the ids were read from -- ``(interner serial, frees)`` as of the
    #: lookup. Opaque; ``result_keys`` / ``excluded_keys`` compare it and raise
    #: ``StaleLookupIds`` on a mismatch. ``None`` on a hand-built result (nothing to
    #: compare; a missing id still raises).
    id_stamp: tuple[int, int] | None = field(default=None, compare=False, repr=False)
    #: TK144 (TK138 D3a): results with NO interned id, as ``(type, name, predicate)`` keys.
    #: OpenFGA's implicit userset self-relation makes ``doc:1#viewer`` a viewer of
    #: ``doc:1`` (and of what depends on it) on an empty store, where nothing is interned;
    #: lookups list such answers here, and ``result_keys`` folds them in.
    implicit_keys: set[tuple[str, str, str]] = field(default_factory=set)
    #: TK144: exclusions with no interned id -- keys a marker covers that ``check``
    #: refuses (a ``vx``-shaped ``but not``). ``excluded_keys`` folds them in.
    implicit_excluded_keys: set[tuple[str, str, str]] = field(default_factory=set)


def _denorm_pred(pred: str) -> str | EllipsisType:
    return Ellipsis if pred == '...' else pred


def _candidate_reverse_deps(ast) -> tuple[dict, dict]:
    """Static reverse-dependency tables for write-time candidate interning (the
    engine's adaptation of spec §6.4's reverse propagation; see ``lookup``).

    Returns ``(object_deps, chain_targets)``:

    - ``object_deps[(T, r)]`` -> relations ``R`` on ``T`` (``R != r``) whose truth on
      an object can be anchored by that object's stored tuples of relation ``r``
      alone: ``R`` reaches ``r`` through Computed chains, or holds a TTU whose
      tupleset relation is ``r`` (TTU parents are STORED tupleset tuples, so any
      TTU-derived membership implies such a tuple on the object itself).
    - ``chain_targets[(T, ts)]`` -> target relations of TTUs over tupleset ``ts`` on
      ``T``: a stored tupleset tuple makes its (bare) subject ``p`` reach the object
      as the from-chain userset ``p#target_rel`` (the Zanzibar from-chain rule).

    Every expression position is walked, subtrahends included: over-approximate
    candidates cost one check-verification each, while a missed one is a silently
    dropped lookup result (the X1 gap this closes).
    """
    object_deps: dict[tuple[str, str], set[str]] = {}
    chain_targets: dict[tuple[str, str], set[str]] = {}
    for (t, root), expr in ast.items():
        seen: set[str] = {root}
        stack = [expr]
        while stack:
            node = stack.pop()
            if isinstance(node, (Union, Intersection)):
                stack.extend(node.children)
            elif isinstance(node, Exclusion):
                stack.append(node.base)
                stack.append(node.subtract)
            elif isinstance(node, Computed):
                if node.relation != root:
                    object_deps.setdefault((t, node.relation), set()).add(root)
                if node.relation not in seen:
                    seen.add(node.relation)
                    ref = ast.get((t, node.relation))
                    if ref is not None:
                        stack.append(ref)
            elif isinstance(node, TTU):
                if node.tupleset_rel != root:
                    object_deps.setdefault((t, node.tupleset_rel), set()).add(root)
                chain_targets.setdefault((t, node.tupleset_rel), set()).add(node.target_rel)
    return ({k: tuple(sorted(v)) for k, v in object_deps.items()},
            {k: tuple(sorted(v)) for k, v in chain_targets.items()})


def _ttu_reverse_map(ast) -> dict:
    """``(object_type, tupleset_rel, target_rel)`` -> relations ``R`` on that object
    type whose expression contains a TTU ``R: target_rel from tupleset_rel``.

    Drives the ``lookup`` reverse walk's TTU from-chain hop (the dual of
    ``ttu_expand``): a subject that is a member of ``parent#target_rel`` reaches
    ``object#R`` whenever ``parent`` is a stored tupleset tuple of ``object`` (the
    Zanzibar from-chain rule). Computed is treated as opaque -- a TTU reached
    through a Computed chain surfaces via the target relation's own entry plus the
    ``object_deps`` Computed hop, so this map holds only the DIRECT TTU nodes of
    each relation's expression."""
    m: dict[tuple[str, str, str], set[str]] = {}
    for (t, root), expr in ast.items():
        stack = [expr]
        while stack:
            node = stack.pop()
            if isinstance(node, (Union, Intersection)):
                stack.extend(node.children)
            elif isinstance(node, Exclusion):
                stack.append(node.base)
                stack.append(node.subtract)
            elif isinstance(node, TTU):
                m.setdefault((t, node.tupleset_rel, node.target_rel), set()).add(root)
    return {k: tuple(sorted(v)) for k, v in m.items()}


def _new_interner_serial() -> int:
    """TK154: a fresh 64-bit random serial per ``Interner`` object, so two id maps (a
    ``rebuild()``'s new interner, another engine instance, or an engine in ANOTHER process
    that unpickled the result) never share a stamp. Not a per-process counter: that restarts
    at 1 in every process (and a forked child continues its parent's), so a result pickled
    in one process matched a fresh engine's stamp in another and translated to the wrong
    keys (review PROBE ``rev154_xproc``; pinned by
    ``tests/test_tk154_stale_lookup_ids.py::test_set_engine_result_from_another_process_is_refused``)."""
    return secrets.randbits(64)


class Interner:
    """Per-store, reference-counted interning of ``(type, name, predicate)`` to int32 ids.

    Two decoupled identities: the ``(type, name, predicate)`` key is the immutable
    *surrogate* (the stable identity, and what ``RelationTuple`` persists), while the int32 id is
    a *reusable internal handle* for the bitmap algebra. Each id carries a reference count
    (how many stored tuples mention it, in either position -- plus one reference per tuple
    that anchors it as a reverse-dependency candidate key, ``_apply_add``'s
    interning). When the last referencing
    tuple is removed the count reaches zero, the surrogate->id mapping is dropped, the id
    is scrubbed from the population masks, and the id is returned to a free list for reuse.
    This bounds memory by the *live* entity count rather than the lifetime count -- so churn
    of temporary entities cannot leak -- and keeps ids within the uint32 domain roaring
    needs. (Supersedes an earlier append-only design; ``rebuild`` remains the way
    to reconstruct minimal state from the table.)

    Star nodes intern like anything else -- ``(T, '*', pred)`` -- and need no any/all
    split: a star id's role is unambiguous from which side of storage it sits on (a
    star *subject* is a sentinel inside some node's entities/usersets; a star *object*
    is a NodeSets key). ``ids_of_type`` / ``ids_of_shape`` are the population masks the
    MemberSet algebra needs; freeing an id scrubs it from them.
    """
    # Provenance (moved out of the docstring, TK123 item 14): set-engine spec sec 6.4; sec
    # 5/10 is the superseded append-only design.

    def __init__(self, ops: SetOps):
        self.ops = ops
        self.id_of: dict[tuple[str, str, str], int] = {}      # surrogate key -> in-use internal id
        self.key_of: dict[int, tuple[str, str, str]] = {}     # internal id -> surrogate key
        self.refcount: dict[int, int] = {}                    # internal id -> # referencing tuples
        self.ids_of_type: dict[str, Any] = defaultdict(ops.new)          # concrete entities (pred '...')
        self.ids_of_shape: dict[tuple[str, str], Any] = defaultdict(ops.new)  # concrete usersets
        self._free: list[int] = []                            # recyclable internal ids
        self._next: int = 0                                   # next fresh internal id
        # identity of THIS id map: new per Interner, so a rebuild(), another engine
        # instance, or an engine in another process never shares one (TK154)
        self.serial: int = _new_interner_serial()
        # count of ids returned to _free; an id can only be re-pointed after a free (TK154)
        self.frees: int = 0

    def acquire(self, entity_type: str, name: str, pred: str) -> int:
        """Intern (creating the mapping and allocating/reusing an internal id if needed)
        and add one reference. Called once per subject/object occurrence in a tuple."""
        key = (entity_type, name, pred)
        i = self.id_of.get(key)
        if i is None:
            if self._free:
                i = self._free.pop()
            else:
                i = self._next
                self._next += 1
            self.id_of[key] = i
            self.key_of[i] = key
            self.refcount[i] = 0
            if name != '*':                   # star ids are sentinels, not population members
                if pred == '...':
                    self.ids_of_type[entity_type].add(i)
                else:
                    self.ids_of_shape[(entity_type, pred)].add(i)
        self.refcount[i] += 1
        return i

    def release(self, entity_type: str, name: str, pred: str) -> int | None:
        """Drop one reference; when it reaches zero, remove the mapping, scrub the masks,
        and recycle the id. Returns the freed id (else None) so the caller can scrub any
        residual per-id state before the id is reused."""
        key = (entity_type, name, pred)
        i = self.id_of.get(key)
        if i is None:
            return None                       # unknown surrogate: nothing to release
        self.refcount[i] -= 1
        if self.refcount[i] > 0:
            return None
        del self.id_of[key]
        del self.key_of[i]
        del self.refcount[i]
        if name != '*':
            mask = (self.ids_of_type.get(entity_type) if pred == '...'
                    else self.ids_of_shape.get((entity_type, pred)))
            if mask is not None:
                mask.discard(i)
        self.frees += 1
        self._free.append(i)
        return i

    def get(self, entity_type: str, name: str, pred: str) -> int | None:
        return self.id_of.get((entity_type, name, pred))

    def key(self, uid: int) -> tuple[str, str, str]:
        return self.key_of[uid]


@dataclass
class NodeSets:
    """Direct subjects granted a relation on one object node (the tuple's object side).

    The split is a performance invariant, not cosmetics: evaluator recursion
    iterates only ``usersets`` (small, topology-shaped), while ``entities`` bitmaps
    (potentially huge populations) are only ever combined by C-level bulk ops.
    """
    # Provenance (moved out of the docstring, TK123 item 14): spec §5.
    entities: Any         # subject ids with predicate '...' (concrete entities + bare-star sentinels)
    usersets: Any         # subject ids with predicate != '...' (concrete usersets + userset-star sentinels)


def _loop_shapes(ast, ruleset: RuleSet) -> tuple[frozenset[tuple[Shape, Shape]],
                                                 dict[Shape, frozenset[Family]]]:
    """Which derived edges the schema lets lie on a loop, and which stored tuples give one.

    An edge ``u -> v`` can lie on a loop only if shape ``(type, predicate)`` of ``v`` reaches
    that of ``u`` over the edges the declared restrictions can give; wildcard bridges stay
    within one shape, so they add none. Judged from the schema alone, never the data (TK-359).
    Returns the loop-capable shape pairs and, per object shape ``(type, relation)``, the
    families with such an edge."""
    step: dict[Shape, set[Shape]] = defaultdict(set)
    edges_of: dict[Family, set[tuple[Shape, Shape]]] = {}
    for (o_type, relation), expr in ast.items():
        for direct in _iter_directs(expr):
            for r in direct.restrictions:
                # the rules never read an entity's name, so placeholders stand for all
                triple = RelationalTriple(
                    subject=Entity(r.type, '*' if r.wildcard else 'x'), relation=relation,
                    object=Entity(o_type, 'y'), subject_predicate=_denorm_pred(r.predicate))
                edges = {((d.subject.type, _norm_pred(d.subject_predicate)),
                          (d.object.type, d.relation))
                         for d in ruleset.apply(triple)}
                edges_of[(o_type, relation, r.type, r.predicate, bool(r.wildcard))] = edges
                for u, v in edges:
                    step[u].add(v)
    reach: dict[Shape, set[Shape]] = {}
    for start in list(step):
        seen: set[Shape] = set()
        stack = list(step[start])
        while stack:
            shape = stack.pop()
            if shape not in seen:
                seen.add(shape)
                stack.extend(step.get(shape, ()))
        reach[start] = seen
    loops = frozenset((u, v) for u, vs in step.items() for v in vs if u in reach.get(v, ()))
    families: dict[Shape, set[Family]] = defaultdict(set)
    for family, edges in edges_of.items():
        if edges & loops:
            families[family[:2]].add(family)
    return loops, {shape: frozenset(fams) for shape, fams in families.items()}


class SetEngine:
    """Raw-tuple, bitmap-backed reachability engine (storage, writes and reads).

    State is held in memory: opening the engine replays every stored tuple of the store
    into bitmaps, so opening costs time and memory in proportion to the store.

    **The caller owns the transaction: this class never commits.** ``add_tuple`` /
    ``remove_tuple`` stage their ``RelationTuple`` rows on the session; commit it
    yourself (a ``Store`` does, for the engine it drives). That is the opposite of
    ``Store``, which commits every write. If the transaction (or a savepoint) is rolled
    back or closed instead, the engine's in-memory state goes back with it, so the same
    write can be retried."""
    # Provenance (moved out of the docstring, TK123 item 14): set-engine spec sec 5, sec
    # 6.1-6.2.

    @own_autoflush(settle=False, stages=False)
    def __init__(self, session: Session, store_id: str, schema: str | None = None, *,
                 object_wildcard_shapes: frozenset[tuple[str, str]] = frozenset(),
                 ops: SetOps = DEFAULT_SETOPS,
                 ruleset=None):
        """Open the set engine on ``store_id``, replaying its stored tuples.

        ``schema`` is the OpenFGA DSL text. It may be omitted for a store a ``Store``
        created: the engine then reads the persisted schema (and its
        ``object_wildcard_shapes``). Omitting it for a store with no persisted schema
        raises ``TypeError``."""
        validate_store_id(store_id)  # TK127 follow-up: before any statement
        require_setops(ops)          # TK176 (0.1.1 install trial F10)
        require_session('SetEngine', session)                                  # TK179
        require_optional_str('SetEngine', 'schema', schema)
        object_wildcard_shapes = require_shapes('SetEngine', object_wildcard_shapes)
        require_instance('SetEngine', 'ruleset', ruleset, RuleSet, optional=True,
                         what='None or the RuleSet compiled from this schema')
        if schema is None:
            # TK123 item 9: the schema is optional when the store has a SchemaRecord.
            record = _schema_record_row(session, store_id)
            if record is None:
                raise TypeError(
                    f'SetEngine(session, {store_id!r}) needs schema=...: store '
                    f'{store_id!r} has no persisted schema to read. Pass the schema text, '
                    f'or create the store first with Store(session, {store_id!r}, '
                    f'schema=...)')
            schema = record[0]
            if not object_wildcard_shapes:
                object_wildcard_shapes = frozenset(tuple(s) for s in json.loads(record[1]))
        self.session = session
        self.store_id = store_id
        self.ops = ops
        # ZT-P1-8a. False = STANDALONE: this engine owns RelationTuple outright and
        # ``add_tuple``/``remove_tuple`` are its public write API (the validation
        # matrix's SetBackend, formal/conformance's SetDriver, the benchmarks and the
        # unit tests all drive it that way, over stores that have no TupleLog at
        # all). True = LOG-GOVERNED: a ``TupleSource`` has claimed this store, so the
        # log -- not this engine -- is the channel every other component reads, and a
        # direct write here would be an unlogged mutation of the source of truth. The
        # flag is set by ``TupleSource.__init__`` and, since TK140, by
        # ``_probe_log_governance`` when the store id has a ``SchemaRecord`` (a SECOND
        # engine on a store a ``Store`` owns: 0.0.4 trial BROKEN-2). It only
        # ever goes False -> True. The two public write methods refuse while it is on;
        # the ``_*_direct`` bodies stay reachable for ``TupleSource``, which appends the
        # log row itself.
        # Not "does a TupleLog row exist for this store?": the log is empty on a
        # freshly-bootstrapped store, so that probe would wave through exactly the first
        # bypass. The ``SchemaRecord`` exists from the claim on. It is probed at
        # construction and then at most ONCE PER TRANSACTION before a standalone write
        # (``_governance_probed_txn``), and never again once latched, so the governed
        # sync write path pays nothing.
        self.log_governed = False
        # TK-341: this engine's own writes in the open transaction, undone in memory when
        # it rolls back (``write_journal``). NOT reset by ``rebuild``: a rebuild inside the
        # transaction reads those uncommitted rows back, and they can still be rolled back.
        self._journal: list[JournalEntry] = []
        # TK-347: the state is part way through a change. Left standing by an interrupt.
        self._changing = False
        # A weak reference to the ``TupleSource`` whose engine this is, if any: its
        # watermark must follow an undo (``_on_writes_undone``) and a lost state
        # (``_on_state_lost``).
        self._owner: Callable[[], Any] = lambda: None
        self._governance_probed_txn: object | None = None    # identity memo only
        try:
            self.ast, self._declared_types = _parse_schema_ast_checked(schema)
            # TK147: the ``object_wildcard_shapes`` argument is checked on every open, the
            # ``ruleset=`` path included (it skips derive_schema_info below, which validates
            # too). A ``ruleset=`` is adopted as given: one from ``compile_ruleset`` had its
            # declared shapes checked there, and its CLOSED set is compiler output, not input.
            _validate_object_wildcard_shapes(self.ast, object_wildcard_shapes,
                                             self._declared_types)
        except ShapeNoLongerAccepted:
            _refuse_persisted_shape(session, store_id)
            raise
        # What the schema declares: the write refusals' message facts and, since TK185
        # step 4, what every read is checked against (``schema/readcheck.py``). ``Store``
        # reads it from here, so both backends refuse the same reads identically.
        self._declared: DeclaredRelations = declared_relations(
            self.ast, self._declared_types)
        # P9: the per-Direct-node restriction key set is fully determined by the
        # (frozen, lifetime-stable) AST node -- cache it once instead of rebuilding
        # the comprehension on every direct_leaf / direct_expand call. Keyed by
        # id(direct); safe because self.ast pins every node for the engine's life
        # (rebuild() only resets tuple state, never reparses the AST).
        self._restr_cache: dict[int, frozenset[tuple[str, str, bool]]] = {}
        self._plan: Plan | None = None              # the lookups' evaluator, see _evaluator
        # Reverse-dependency tables for write-time candidate interning (§6.4) and
        # the reverse walk (TTU from-chain hop).
        self._object_deps, self._chain_targets = _candidate_reverse_deps(self.ast)
        self._ttu_map = _ttu_reverse_map(self.ast)
        # A caller that hands in its compiled RuleSet (``Store`` opens both backends) has
        # already derived -- and warned about -- this schema; its SchemaInfo is adopted
        # below anyway. Deriving again here raised UnprovenExtensionWarning a second time
        # per ``Store`` (TK123 item 15).
        if ruleset is not None and ruleset.schema_info is not None:
            self.schema_info = ruleset.schema_info
        else:
            self.schema_info = derive_schema_info(self.ast, object_wildcard_shapes,
                                                  declared_types=self._declared_types)
        self.filters = schema_filters(self.ast)
        # Reproduce the graph backend's raw-write edge graph (same RuleSet) and reject
        # exactly the cycles it rejects -- including from-chain cycles. Since the P7
        # matrix flip this covers boolean schemas too (their raw writes route onto
        # leaf families). Since DEC-29 (TK-320) the two backends accept the same schemas:
        # a schema the graph compile refuses (a decision-15 scope family, or a loop
        # through ``but not``) is refused HERE too, so there is no ruleset-less,
        # oracle-only mode and data-cycle rejection is never off. A caller that already
        # compiled the same schema (Store opens both backends) passes its RuleSet in.
        if ruleset is not None:
            self._ruleset = ruleset
        else:
            try:
                self._ruleset = compile_ruleset(self.ast, self.schema_info,
                                                declared_types=self._declared_types)
            except (UnsupportedByGraphIndex, CyclicDerivedDependency):
                # REFUSED SHAPE (decision-15 scope families + a loop through ``but not``,
                # DEC-29 / TK-320): every schema the graph compile refuses. WHY: no known use
                # yet (not impossible); until TK-320 this engine swallowed the refusal and
                # ran ruleset-less, which left the oracle as the only cross-check and made
                # data-cycle admission differ between backends (census D10).
                # INSTEAD: the rewrite named in each refusal, at its raise site in
                # `src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope`,
                # `src/zanzibar/schema/boolean.py::_build_plan_tree` (wildcard userset) and
                # `src/zanzibar/schema/boolean.py::_stratify`.
                raise
        if self._ruleset is not None and self._ruleset.schema_info is not None:
            # Adopt the compiled SchemaInfo: its object-wildcard shapes are CLOSED
            # over the rewrite rules (_expand_object_wildcard_shapes), which is what
            # the graph façade validates against -- validating the declared set here
            # rejected star-object writes on rewrite-target shapes that the graph
            # accepted (accept/reject divergence on exactly the shapes the expansion
            # exists for).
            self.schema_info = self._ruleset.schema_info
        # N17: per-type object-wildcard bridge-seeding reach, precomputed once from
        # the finalized schema_info + the reverse-dependency tables. Maps each type
        # T that declares an object-wildcard shape to the relations r' a star
        # injection on T can reach ({r0} plus its Computed/TTU-tupleset reverse
        # closure), which `lookup`'s walk loop uses to seed the wildcard-covered
        # concrete siblings the reverse walk cannot reach on its own (see `lookup`).
        self._owc_bridge_reach: dict[str, tuple[str, ...]] = {}
        _reach_acc: dict[str, set[str]] = {}
        for (T, r0) in self.schema_info.object_wildcard_shapes:
            acc = _reach_acc.setdefault(T, set())
            acc.add(r0)
            acc.update(self._object_deps.get((T, r0), ()))
        self._owc_bridge_reach = {t: tuple(sorted(rs)) for t, rs in _reach_acc.items()}
        # TK-359: the flow graph holds only edges that can lie on a loop; see _loop_shapes.
        self._loop_steps, self._loop_families = (
            _loop_shapes(self.ast, self._ruleset) if self._ruleset is not None
            else (frozenset(), {}))
        # Bridge-aware flow graph (see _flow_reaches): the shape->concrete index that
        # feeds w_all OUT-bridges is only needed when the schema declares object
        # wildcards (bridged_out_shapes). The common case (subject wildcards only, or
        # none) skips that bookkeeping entirely; IN-bridges need no index (they are a
        # single concrete->w_any hop computed from node identity).
        self._maintain_shape_index = bool(self.schema_info.bridged_out_shapes)
        # Doubly-bridged shapes (F1/F2, 2026-07-17): shapes that are BOTH a LITERAL
        # wildcard-userset shape (a writable T:*#p restriction) and an object-wildcard
        # shape (bridged_out). Precomputed once for the flow-graph ghost-hop safeguard
        # in _flow_reaches. Uses ``wildcard_userset_restriction_shapes`` (the literal
        # restrictions), NOT the full ``bridged_in_shapes``, so it matches the compile
        # gate exactly and stays EMPTY for the legal reg11 class (whose (T, viewer) is a
        # star-tupleset through-shape in bridged_in). NB (ZT-P5-NEW, 2026-07-26): a
        # through-shape is NOT harmless in general -- a self-referential TTU can have the
        # rewrite mint the same latent w_any->w_all edge. That case is a property of the
        # WRITE, not the schema, and this engine already rejects it via _would_cycle's
        # raw-level ``u == v`` rule (the graph mirrors it in
        # ``WildcardIndex._reject_star_self_edge``); it is deliberately NOT folded into
        # this compile-scoped set, which would over-reject the legal class. ALWAYS
        # EMPTY for any constructible engine -- compile rejects such schemas up front
        # (DoublyBridgedShapeError, raised by compile_ruleset above), so no SetEngine can be built with a
        # nonempty set. Kept as a defense-in-depth belt: if that compile gate is ever
        # bypassed/regresses, the ghost hop keeps set/graph admission in parity (and
        # _ghost_hop_fired flips so a test can assert it never fires).
        self.doubly_bridged = (wildcard_userset_restriction_shapes(self.ast)
                               & frozenset(self.schema_info.bridged_out_shapes))
        self._ghost_hop_fired = False
        # TK140: after the schema has compiled (a refused schema issues no statement),
        # before the replay SELECT.
        self._probe_log_governance()
        if self.log_governed:
            # TK123 A53: a governed store's engine must answer under the STORE's schema,
            # so read the record's schema and refuse a mismatch (``SchemaMismatch``)
            # before replaying a single tuple. One extra read, on governed opens only; a
            # standalone store (no record) is unchanged: it trusts the schema it is given.
            record = _schema_record_row(self.session, self.store_id)
            if record is not None:
                _assert_schema_matches_record(self.store_id, record, schema, self.ast,
                                              object_wildcard_shapes, self._declared_types)
        self.rebuild()

    def _probe_log_governance(self) -> None:
        """Latch ``log_governed`` if the store id has a ``SchemaRecord`` (TK140).

        At most one probe per ``SessionTransaction`` -- memoised on the OBJECT, the
        ``TupleSource._locked_txn`` idiom, so the memo can never match into a later
        transaction. Under READ COMMITTED a claim committed by another session after this
        transaction's probe is seen on the next transaction, not mid-transaction: that,
        and a write concurrent with an uncommitted bootstrap, are the documented
        residuals (``docs/tk140-one-write-path-per-store-2026-10-13.md`` sec 2)."""
        if self.log_governed:
            return
        txn = self.session.get_transaction()
        if txn is not None and txn is self._governance_probed_txn:
            return
        if store_has_schema_record(self.session, self.store_id):
            self.log_governed = True
        self._governance_probed_txn = self.session.get_transaction()

    # ------------------------------------------------------------------ #
    # State (rebuilt on open)
    # ------------------------------------------------------------------ #

    def _reset_state(self) -> None:
        self.interner = Interner(self.ops)
        self.node_sets: dict[int, NodeSets] = {}       # object id -> NodeSets
        self.member_of: dict[int, Any] = {}         # subject id -> object ids it appears in
        # Write-time cycle-detection index over the graph backend's DERIVED edges
        # (union schemas only). NOT read state -- reads never consult it.
        # N10: built LAZILY (``_ensure_flow_graph``) on the first flow-graph touch,
        # never during replay -- ``rebuild()`` skips the whole ``_derived_pairs``
        # fan-out (60% of true rebuild wall on union/TTU schemas), so a read-only
        # reopen (or a ``refresh_evaluator``)
        # pays nothing for state only writes consult. ``_flow_built`` gates both the
        # incremental maintenance in ``_apply_add`` / ``_apply_remove`` and the
        # one-shot build.
        self._flow_adj: dict[FlowKey, set[FlowKey]] = {}
        self._edge_count: dict[tuple[FlowKey, FlowKey], int] = {}
        self._flow_built: bool = False
        # Bridge-aware flow graph: concrete-shape index for w_all OUT-bridges only.
        # ``_shape_nodes[(type, pred)]`` = set of concrete flow-keys of that shape
        # present as a flow-graph node; ``_flow_node_refs`` reference-counts each
        # concrete key by the number of distinct directed edges touching it (so it is
        # added on the first incident edge and dropped on the last). Populated only
        # when ``_maintain_shape_index`` (object wildcards declared).
        self._shape_nodes: dict[tuple[str, str], set[NodeKey]] = {}
        self._flow_node_refs: dict[FlowKey, int] = {}
        # TK-361: the tuples by object, built at the first lookup (``_object_view``) and
        # kept by ``_apply_add`` / ``_apply_remove`` from then on. None until then.
        self._view: ObjectView | None = None

    def _object_view(self) -> ObjectView:
        """The view of the stored tuples that lookups read, built once from ``member_of``
        (which holds exactly the stored tuples, as ``node_sets`` does). Built aside and
        assigned whole, so an interrupted build leaves no half view."""
        view = self._view
        if view is None:
            view = ObjectView(self.ops)
            key_of = self.interner.key_of
            for subject_id, objects in self.member_of.items():
                s_type, s_name, s_pred = key_of[subject_id]
                for object_id in objects:
                    o_type, o_name, relation = key_of[object_id]
                    view.add(s_pred, s_type, s_name, relation, o_type, o_name)
            self._view = view
        return view

    @own_autoflush(lambda self: self.session, settle=False, stages=False)
    def rebuild(self) -> None:
        """Replay the RelationTuple table into fresh in-memory state. If reading the
        table fails, the old state is kept. For the engine of a ``TupleSource`` call its
        ``refresh_evaluator()`` instead: this leaves the watermark alone, so after a lost
        state (``SetEngineStateLost``) tokened reads and writes raise until that is called."""
        # Provenance (moved out of the docstring, TK123 item 14): spec §3, §6.5.
        if self._journal and missed_the_end(self):
            self._journal.clear()
        if self._journal:
            # TK-341: with autoflush off, this engine's own pending adds would be missing
            # from the replay, then committed.
            self.session.flush()
        # Columns, not ``RelationTuple`` objects: the session's identity map would keep room
        # for every one of them, and each later commit walks it (TK-400). Columns are also
        # read as stored now, though SQLite gives a removed tuple's id to a later one (TK-391).
        rows: Sequence[Any] = self.session.exec(
            select(col(RelationTuple.subject_predicate),  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                   col(RelationTuple.subject_type), col(RelationTuple.subject_name),
                   col(RelationTuple.relation), col(RelationTuple.object_type),
                   col(RelationTuple.object_name))
            .where(RelationTuple.store_id == self.store_id)
            .order_by(col(RelationTuple.id))
        ).all()
        try:
            self._changing = True
            self._reset_state()
            for row in rows:
                self._apply_add(row.subject_predicate, row.subject_type, row.subject_name,
                                row.relation, row.object_type, row.object_name)
            self._changing = False
        except BaseException:
            self._discard_state()                   # half a replay answers wrongly
            raise

    def _discard_state(self) -> None:
        """Drop the in-memory state because it no longer matches the rows. Every read and
        write goes through it, so each now raises ``SetEngineStateLost`` until ``rebuild``."""
        lost: Any = _LostState(self.store_id)
        for name in _STATE_ATTRS:
            setattr(self, name, lost)
        self._changing = False
        owner = self._owner()
        if owner is not None:
            owner._on_state_lost()

    @property
    def _state_lost(self) -> bool:
        return type(self.interner) is _LostState

    def _check_whole(self) -> None:
        """Every read and write starts here: drop the state if an interrupt cut a change of it
        short, or cut off the end of the transaction it was made in (TK-347)."""
        if self._journal and missed_the_end(self):
            self._journal.clear()
            self._changing = True
        if self._changing:
            self._discard_state()

    # ------------------------------------------------------------------ #
    # Population masks (for the MemberSet algebra)
    # ------------------------------------------------------------------ #

    def _restrictions_of(self, direct) -> frozenset[tuple[str, str, bool]]:
        """P9: cached (type, predicate, wildcard) key set for a ``Direct`` node.

        Identical content to ``{(r.type, r.predicate, r.wildcard) for r in
        direct.restrictions}``; computed once per node and reused across the
        check and expand leaves (the node is lifetime-stable, see __init__).
        """
        key = id(direct)
        restr = self._restr_cache.get(key)
        if restr is None:
            restr = frozenset(
                (r.type, r.predicate, r.wildcard) for r in direct.restrictions
            )
            self._restr_cache[key] = restr
        return restr

    def population(self, shape: tuple[str, str]):
        """Concrete member ids (instance-local) of a ``(type, predicate)`` shape;
        predicate ``'...'`` means the bare entities of that type."""
        entity_type, pred = shape
        if pred == '...':
            return self.interner.ids_of_type.get(entity_type, self.ops.new())
        return self.interner.ids_of_shape.get(shape, self.ops.new())

    # ------------------------------------------------------------------ #
    # Writes (§6.1) -- no rewrite expansion, no derived state
    # ------------------------------------------------------------------ #

    @_long_form_only("add_tuple('...', 'user', 'alice', 'viewer', 'doc', '1')", _SUBJECT_SIDE)
    @own_autoflush(lambda self: self.session, settle=False)
    def add_tuple(self, subject_predicate, subject_type: str, subject_name: str,
                  relation: str, object_type: str, object_name: str) -> bool:
        """Add one raw tuple; True if added, False for the idempotent duplicate
        no-op. Does not commit: the caller commits the session (a rollback takes the
        tuple out of memory too). Raises ``ValueError``
        only from validation, BEFORE any in-memory mutation. This backend computes no
        deltas.

        Refused with ``UnloggedWriteRefused`` on a log-governed store: write through
        ``TupleSource.add`` there instead."""
        require_parts('add_tuple', _TUPLE_LONG, (subject_predicate, subject_type, subject_name, relation, object_type, object_name))  # TK179: a wrong type is a TypeError
        # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-8a.
        # Provenance (moved out of the docstring, TK123 item 14): §6.1.
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        reject_ellipsis_predicate(subject_predicate, 'add_tuple', write=True)  # TK123 item 9
        self._probe_log_governance()           # TK140: a second engine on an owned store
        if self.log_governed:
            _reject_unlogged_write(self, 'add_tuple')
        return self._add_tuple_direct(subject_predicate, s_type, s_name,
                                      relation, o_type, o_name)

    def _add_tuple_direct(self, subject_predicate, s_type: str, s_name: str,
                          relation: str, o_type: str, o_name: str, *,
                          mark: Any = None) -> bool:
        """``add_tuple`` past the log-governance guard -- the actual mutation.

        ``TupleSource.add`` calls THIS: it is the sanctioned writer, and it appends
        the ``TupleLog`` row itself in the same transaction, so the property the
        guard protects (no ``RelationTuple`` change without a log row) still holds.
        ``mark`` goes back to the ``TupleSource`` if this write is rolled back."""
        # Validate the RAW predicate, THEN normalise (TK125): ``_norm_pred`` maps None
        # to '...', so normalising first admitted a None predicate as bare -- accepted
        # here, refused by the graph index, and logged as NULL by TupleSource.
        validate_write_identifiers(subject_predicate, s_type, s_name,
                                   relation, o_type, o_name)
        self._check_whole()
        s_pred = _norm_pred(subject_predicate)
        if self._tuple_present(s_pred, s_type, s_name, relation, o_type, o_name):
            return False                               # idempotent: septuple already present (in-memory, no SELECT)
        # one rewrite fan-out per accepted add: validation and application share it
        pairs = self._derived_pairs(s_pred, s_type, s_name, relation, o_type, o_name)
        self._validate(s_pred, s_type, s_name, relation, o_type, o_name, pairs)
        row = RelationTuple(
            store_id=self.store_id, subject_predicate=s_pred, subject_type=s_type,
            subject_name=s_name, relation=relation, object_type=o_type, object_name=o_name)
        self.session.add(row)
        record_write(self, 'ADD', (s_pred, s_type, s_name, relation, o_type, o_name), mark, row)
        self._apply_add(s_pred, s_type, s_name, relation, o_type, o_name, pairs=pairs)
        return True

    @_long_form_only("remove_tuple('...', 'user', 'alice', 'viewer', 'doc', '1')", _SUBJECT_SIDE)
    @own_autoflush(lambda self: self.session, settle=False)
    def remove_tuple(self, subject_predicate, subject_type: str, subject_name: str,
                     relation: str, object_type: str, object_name: str) -> None:
        """Remove one raw tuple. Does not commit: the caller commits the session (a
        rollback puts the tuple back in memory too). Raises ``ValueError`` only from validation /
        the missing-tuple rejection, BEFORE any in-memory mutation (same contract
        as ``add_tuple``).

        Refused with ``UnloggedWriteRefused`` on a log-governed store.
        This is the fail-OPEN half of that refusal: an unlogged REMOVE leaves the
        grant materialized in the graph index, which keeps answering ALLOW."""
        require_parts('remove_tuple', _TUPLE_LONG, (subject_predicate, subject_type, subject_name, relation, object_type, object_name))  # TK179: a wrong type is a TypeError
        # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-8a.
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        reject_ellipsis_predicate(subject_predicate, 'remove_tuple', write=True)  # TK123 item 9
        self._probe_log_governance()           # TK140: a second engine on an owned store
        if self.log_governed:
            _reject_unlogged_write(self, 'remove_tuple')
        self._remove_tuple_direct(subject_predicate, s_type, s_name,
                                  relation, o_type, o_name)

    def _remove_tuple_direct(self, subject_predicate, s_type: str, s_name: str,
                             relation: str, o_type: str, o_name: str, *,
                             mark: Any = None) -> None:
        """``remove_tuple`` past the log-governance guard -- see ``_add_tuple_direct``."""
        # Validate the RAW predicate, THEN normalise (TK125): ``_norm_pred`` maps None
        # to '...', so normalising first admitted a None predicate as bare -- accepted
        # here, refused by the graph index, and logged as NULL by TupleSource.
        validate_write_identifiers(subject_predicate, s_type, s_name,
                                   relation, o_type, o_name)
        self._check_whole()
        s_pred = _norm_pred(subject_predicate)
        # Cheap in-memory existence test first; only fetch the ORM row (needed for
        # session.delete) when the tuple is actually present -- an absent tuple is
        # rejected without a DB round-trip.
        if not self._tuple_present(s_pred, s_type, s_name, relation, o_type, o_name):
            # AdmissionRejected: validity parity with the graph index's 'Non-existent
            # edge cannot be removed' -- a correct refusal, state untouched.
            # TK123 item 22 (A22): name the tuple, in the OpenFGA string form.
            subject = f'{s_type}:{s_name}' + ('' if s_pred == '...' else f'#{s_pred}')
            raise AdmissionRejected(
                f'non-existent tuple cannot be removed: {subject} {relation} '
                f'{o_type}:{o_name} is not stored')
        # TK-341: ``Session(autoflush=False)`` leaves a just-added row pending, so the read
        # below would miss it.
        self.session.flush()
        row = self._row(s_pred, s_type, s_name, relation, o_type, o_name)
        self.session.delete(row)
        # Flush the delete now. The old per-add ``_row`` SELECT (dropped in P0)
        # implicitly autoflushed pending ops on every add, so a delete never sat
        # pending when a later same-key add queued its insert. Without that, a
        # re-add of a just-removed septuple leaves INSERT+DELETE pending on the
        # same unique key in one uncommitted batch, and SQLAlchemy's unit-of-work
        # orders the INSERT before the DELETE -> UNIQUE violation on flush.
        # Flushing here restores the delete-before-reinsert ordering.
        self.session.flush()
        record_write(self, 'REMOVE', (s_pred, s_type, s_name, relation, o_type, o_name), mark)
        self._apply_remove(s_pred, s_type, s_name, relation, o_type, o_name)

    def apply_logged(self, op: str, subject_predicate, s_type: str, s_name: str,
                     relation: str, o_type: str, o_name: str) -> None:
        """Trusted replay of one COMMITTED log row into in-memory state only -- no
        validation, no DB writes (the row's ``RelationTuple`` mutation was committed by the
        writing instance; validity was enforced at its admission).

        The incremental analog of ``rebuild()``: it performs exactly the
        same in-memory mutation ``rebuild()`` would, so the in-memory state after
        tailing a log prefix equals a rebuild at that prefix.

        Presence mismatches are HARD failures, never op rejections: the log is
        admission-validated and applied exactly-once, so an ADD of a present tuple or
        a REMOVE of an absent one means the caller's watermark is corrupt (mirrors
        the apply step's corruption guard in ``zanzibar.store.apply``)."""
        self._check_whole()
        s_pred = _norm_pred(subject_predicate)
        if op == 'ADD':
            if self._tuple_present(s_pred, s_type, s_name, relation, o_type, o_name):
                raise RuntimeError(
                    f'log ADD of an already-present tuple -- the log is admission-'
                    f'validated and applied exactly-once, so this is watermark '
                    f'corruption: {(s_pred, s_type, s_name, relation, o_type, o_name)}')
            self._apply_add(s_pred, s_type, s_name, relation, o_type, o_name)
        elif op == 'REMOVE':
            if not self._tuple_present(s_pred, s_type, s_name, relation, o_type, o_name):
                raise RuntimeError(
                    f'log REMOVE of an absent tuple -- the log is admission-'
                    f'validated and applied exactly-once, so this is watermark '
                    f'corruption: {(s_pred, s_type, s_name, relation, o_type, o_name)}')
            self._apply_remove(s_pred, s_type, s_name, relation, o_type, o_name)
        else:
            raise RuntimeError(
                f'unknown log op {op!r} -- the log carries only ADD/REMOVE, so this '
                f'is corruption')

    def _tuple_present(self, s_pred, s_type, s_name, relation, o_type, o_name) -> bool:
        """Authoritative in-memory existence test for one raw septuple, replacing the
        per-write ``_row`` SELECT (P0). The tuple is present iff both endpoints are
        interned AND the subject id sits in the object node's membership set --
        ``entities`` for a bare '...' subject, ``usersets`` otherwise. ``node_sets``
        membership is populated ONLY by real ``_apply_add``s (never by the reverse-
        dependency candidate interning in ``_apply_add``), so this is exact, not an
        over-approximation."""
        subject_id = self.interner.get(s_type, s_name, s_pred)
        object_id = self.interner.get(o_type, o_name, relation)
        if subject_id is None or object_id is None:
            return False
        ns = self.node_sets.get(object_id)
        if ns is None:
            return False
        return subject_id in (ns.entities if s_pred == '...' else ns.usersets)

    def _row(self, s_pred, s_type, s_name, relation, o_type, o_name) -> RelationTuple | None:
        return self.session.exec(
            select(RelationTuple)
            .where(RelationTuple.store_id == self.store_id)
            .where(RelationTuple.subject_predicate == s_pred)
            .where(RelationTuple.subject_type == s_type)
            .where(RelationTuple.subject_name == s_name)
            .where(RelationTuple.relation == relation)
            .where(RelationTuple.object_type == o_type)
            .where(RelationTuple.object_name == o_name)
        ).first()

    def _apply_add(self, s_pred, s_type, s_name, relation, o_type, o_name, *,
                   pairs=None) -> None:
        replaying, self._changing = self._changing, True
        subject_id = self.interner.acquire(s_type, s_name, s_pred)   # +1 ref (create mapping if new)
        object_id = self.interner.acquire(o_type, o_name, relation)
        ns = self.node_sets.get(object_id)
        if ns is None:
            ns = NodeSets(self.ops.new(), self.ops.new())
            self.node_sets[object_id] = ns
        # classification is purely by predicate: entities carry '...', usersets a relation
        (ns.entities if s_pred == '...' else ns.usersets).add(subject_id)
        mo = self.member_of.get(subject_id)
        if mo is None:
            mo = self.ops.new()
            self.member_of[subject_id] = mo
        mo.add(object_id)
        if self._view is not None:
            self._view.add(s_pred, s_type, s_name, relation, o_type, o_name)

        # Reverse-dependency candidate interning (spec §6.4 reverse propagation,
        # adapted): a stored tuple of relation r anchors -- on this very object --
        # every relation that reaches r in reverse through Computed chains or a
        # TTU tupleset, so intern those object keys now (the lookup semi-join can
        # then enumerate, and return real ids for, TTU-/Computed-only objects);
        # and intern the TTU from-chain userset (subject, target_rel) so expand /
        # lookup_reverse can represent it. Write-path only (reads stay
        # side-effect-free); rebuild() replays the same acquisitions, and
        # _apply_remove releases them symmetrically.
        for dep in self._object_deps.get((o_type, relation), ()):
            self.interner.acquire(o_type, o_name, dep)
        if s_pred == '...' and s_name != '*':
            for tgt in self._chain_targets.get((o_type, relation), ()):
                self.interner.acquire(s_type, s_name, tgt)

        # N10: flow-graph maintenance is deferred until the graph is built. During
        # replay (rebuild / constructor) ``_flow_built`` is False, so the whole
        # ``_derived_pairs`` fan-out is skipped -- the eventual lazy build reads the
        # final in-memory state. Once built, every accepted add maintains it
        # incrementally (``pairs`` is passed in by ``add_tuple``, already computed
        # for ``_validate``'s cycle check).
        if self._flow_built:
            for edge in self._stored_edges(s_pred, s_type, s_name, relation, o_type, o_name,
                                           pairs=pairs):
                self._flow_add_edge(*edge)
        self._changing = replaying

    def _apply_remove(self, s_pred, s_type, s_name, relation, o_type, o_name) -> None:
        subject_id = self.interner.get(s_type, s_name, s_pred)
        object_id = self.interner.get(o_type, o_name, relation)
        if subject_id is None or object_id is None:
            return
        self._changing = True
        if self._view is not None:
            self._view.remove(s_pred, s_type, s_name, relation, o_type, o_name)
        # Prune the membership entry, dropping now-empty node/member maps so nothing
        # accumulates for removed entities.
        ns = self.node_sets.get(object_id)
        if ns is not None:
            (ns.entities if s_pred == '...' else ns.usersets).discard(subject_id)
            if not ns.entities and not ns.usersets:
                self.node_sets.pop(object_id, None)
        mo = self.member_of.get(subject_id)
        if mo is not None:
            mo.discard(object_id)
            if len(mo) == 0:
                self.member_of.pop(subject_id, None)
        # N10: maintain the flow graph only once it is built; a remove arriving
        # first on a never-read (unbuilt) graph must not decrement it (the eventual
        # lazy build reads the post-remove state -- node_sets is pruned above).
        if self._flow_built:
            for edge in self._stored_edges(s_pred, s_type, s_name, relation, o_type, o_name):
                self._flow_remove_edge(*edge)
        # Release the reverse-dependency candidate references (mirrors _apply_add).
        for dep in self._object_deps.get((o_type, relation), ()):
            did = self.interner.get(o_type, o_name, dep)
            if self.interner.release(o_type, o_name, dep) is not None:
                # cast: release() freed it, so get() above found it interned
                self.node_sets.pop(cast(int, did), None)
                self.member_of.pop(cast(int, did), None)
        if s_pred == '...' and s_name != '*':
            for tgt in self._chain_targets.get((o_type, relation), ()):
                tid = self.interner.get(s_type, s_name, tgt)
                if self.interner.release(s_type, s_name, tgt) is not None:
                    # cast: release() freed it, so get() above found it interned
                    self.node_sets.pop(cast(int, tid), None)
                    self.member_of.pop(cast(int, tid), None)
        # Release interner references; a freed (recycled) id must not carry residual state.
        if self.interner.release(s_type, s_name, s_pred) is not None:
            self.node_sets.pop(subject_id, None)
            self.member_of.pop(subject_id, None)
        if self.interner.release(o_type, o_name, relation) is not None:
            self.node_sets.pop(object_id, None)
            self.member_of.pop(object_id, None)
        self._changing = False

    # ------------------------------------------------------------------ #
    # Flow-graph index (write-time cycle detection; loop-capable edges only)
    # ------------------------------------------------------------------ #

    def _derived_pairs(self, s_pred, s_type, s_name, relation, o_type, o_name) -> list[tuple[NodeKey, NodeKey]]:
        """ALL of the graph backend's derived (node_from, node_to) pairs for this raw
        tuple, u == v included (the trivial-cycle probe needs those; the flow graph
        skips them). Reuses the compiled RuleSet so the flow graph is byte-for-byte
        the graph index's edge set. Empty for schemas with no RuleSet."""
        if self._ruleset is None:
            return []
        triple = RelationalTriple(
            subject=Entity(s_type, s_name), relation=relation,
            object=Entity(o_type, o_name), subject_predicate=_denorm_pred(s_pred))
        return [((d.subject.type, d.subject.name, _norm_pred(d.subject_predicate)),
                 (d.object.type, d.object.name, d.relation))
                for d in self._ruleset.apply(triple)]

    def _loop_edges(self, pairs) -> list[tuple[FlowKey, FlowKey]]:
        """The position-tagged edges of ``pairs`` that the flow graph keeps and walks: not a
        self-edge, and between shapes the schema can close a loop through. The one filter for
        the build, the add, the remove and the cycle question, so their counts agree."""
        steps = self._loop_steps
        return [self._flow_pair(u, v) for u, v in pairs
                if u != v and ((u[0], u[2]), (v[0], v[2])) in steps]

    def _stored_edges(self, s_pred, s_type, s_name, relation, o_type, o_name, *,
                      pairs=None) -> list[tuple[FlowKey, FlowKey]]:
        """The flow edges one stored tuple is counted under, the same list for the build, the
        add and the remove. A family with no loop edge gives none and is not asked of the
        RuleSet, which refuses a tuple the current schema does not admit (TK-359)."""
        family = (o_type, relation, s_type, s_pred, s_name == '*')
        if family not in self._loop_families.get((o_type, relation), ()):
            return []
        if pairs is None:
            pairs = self._derived_pairs(s_pred, s_type, s_name, relation, o_type, o_name)
        return self._loop_edges(pairs)

    def _ensure_flow_graph(self) -> None:
        """N10: build the write-time cycle-detection flow graph lazily, exactly once,
        on the first flow-graph touch (a ``_would_cycle`` / ``_flow_reaches`` read, or
        a ``_flow_add_edge`` / ``_flow_remove_edge`` mutation). ``rebuild()`` and the
        constructor's replay skip all ``_derived_pairs`` work, so a read-only reopen
        never pays for state reads never consult.

        Only tuples of loop-capable families are read (``_loop_shapes``), found through the
        objects of those shapes, so the cost follows the hierarchy and nesting tuples rather
        than the store (TK-359).

        Reconstructed from the engine's own in-memory raw-tuple state -- ``node_sets``
        holds EXACTLY the stored septuples (it is populated only by real ``_apply_add``s,
        never by the §6.4 reverse-dependency candidate interning; the same completeness
        ``_tuple_present`` relies on to answer without a SELECT), so no DB read is
        needed. Iterating it and re-running ``_stored_edges`` over those memberships
        reproduces the identical edge multiset the old per-row replay built (
        ``_flow_add_edge`` is count-based and order-independent). ``_flow_built`` is set
        BEFORE populating so the ``_flow_add_edge`` calls below re-enter as no-ops.
        Boolean / ruleset-less schemas build nothing (``_derived_pairs`` is empty)."""
        if self._flow_built:
            return
        if self._ruleset is None:
            self._flow_built = True
            return
        changing, self._changing = self._changing, True
        self._flow_built = True
        for shape, families in self._loop_families.items():
            o_type, relation = shape
            bare = any(f[3] == '...' for f in families)
            userset = any(f[3] != '...' for f in families)
            star = self.interner.get(o_type, '*', relation)     # not in the shape mask
            for object_id in chain(self.interner.ids_of_shape.get(shape, ()),
                                   () if star is None else (star,)):
                ns = self.node_sets.get(object_id)
                if ns is None:
                    continue
                o_name = self.interner.key(object_id)[1]
                for subject_id in chain(ns.entities if bare else (),
                                        ns.usersets if userset else ()):
                    s_type, s_name, s_pred = self.interner.key(subject_id)
                    for edge in self._stored_edges(s_pred, s_type, s_name, relation,
                                                   o_type, o_name):
                        self._flow_add_edge(*edge)
        self._changing = changing

    # -- star-position tagging (mirrors src/zanzibar/graphindex/wildcard.py's distinct w_any/w_all) --
    #
    # The graph materializes a wildcard shape as TWO distinct nodes that both key as
    # (type, '*', pred): ``w_any`` (subject-position star -- concrete IN-bridges point
    # INTO it) and ``w_all`` (object-position star -- OUT-bridges point OUT of it). The
    # flow graph must keep them distinct so an IN-bridge and an OUT-bridge on the same
    # shape do not fuse into a spurious w_any->w_all path. In a derived pair the FROM
    # endpoint is always subject-position and the TO endpoint object-position, so a
    # star subject -> w_any and a star object -> w_all. Concretes stay 3-tuples; star
    # flow-keys are 4-tuples ``(type, '*', pred, 'any'|'all')``.

    @staticmethod
    def _fk_subject(node: NodeKey) -> FlowKey:
        t, n, p = node
        return (t, '*', p, 'any') if n == '*' else node

    @staticmethod
    def _fk_object(node: NodeKey) -> FlowKey:
        t, n, p = node
        return (t, '*', p, 'all') if n == '*' else node

    def _flow_pair(self, u: NodeKey, v: NodeKey) -> tuple[FlowKey, FlowKey]:
        """Map a raw derived (subject, object) node pair to its position-tagged flow
        keys. Used at every site that feeds the flow graph (stored edges AND the
        tentative edges ``_would_cycle`` hands ``_flow_reaches``) so tagging is uniform."""
        return (self._fk_subject(u), self._fk_object(v))

    def _shape_node_ref(self, key: FlowKey, delta: int) -> None:
        """Reference-count a concrete flow node in the shape->concrete index (OUT-bridge
        support only). Star keys (4-tuples) are ignored -- only concretes are OUT-bridge
        targets. Added on the first incident edge, dropped on the last."""
        if len(key) != 3:
            return
        r = self._flow_node_refs.get(key, 0) + delta
        if r <= 0:
            self._flow_node_refs.pop(key, None)
            t, _n, p = key
            s = self._shape_nodes.get((t, p))
            if s is not None:
                s.discard(key)
                if not s:
                    self._shape_nodes.pop((t, p), None)
        else:
            self._flow_node_refs[key] = r
            if r == 1:
                t, _n, p = key
                self._shape_nodes.setdefault((t, p), set()).add(key)

    def _flow_add_edge(self, u: FlowKey, v: FlowKey) -> None:
        self._ensure_flow_graph()
        c = self._edge_count.get((u, v), 0)
        self._edge_count[(u, v)] = c + 1
        if c == 0:
            self._flow_adj.setdefault(u, set()).add(v)
            if self._maintain_shape_index:
                self._shape_node_ref(u, +1)
                self._shape_node_ref(v, +1)

    def _flow_remove_edge(self, u: FlowKey, v: FlowKey) -> None:
        self._ensure_flow_graph()
        c = self._edge_count.get((u, v), 0)
        if c <= 1:
            self._edge_count.pop((u, v), None)
            succ = self._flow_adj.get(u)
            if succ is not None:
                succ.discard(v)
            if self._maintain_shape_index:
                self._shape_node_ref(u, -1)
                self._shape_node_ref(v, -1)
        else:
            self._edge_count[(u, v)] = c - 1

    def _flow_reaches(self, src: FlowKey, dst: FlowKey, extra: list[tuple[FlowKey, FlowKey]]) -> bool:
        """Is dst reachable from src in the flow graph plus `extra` (tentative) edges?

        BRIDGE-AWARE: the graph index materializes wildcard bridge edges the stored
        flow graph omits (src/zanzibar/graphindex/wildcard.py ``_ensure_bridges``), and a cycle can
        close only through one. We add those bridges VIRTUALLY at each visited node,
        computed from node identity + shape -- never enumerated or stored -- so the
        traversal sees exactly the graph's reachability:

          * concrete ``(T, x, p)`` with ``(T, p)`` in ``bridged_in_shapes`` -> a step to
            ``w_any(T, p)`` (the concrete->w_any IN-bridge);
          * ``w_all(T, p)`` with ``(T, p)`` in ``bridged_out_shapes`` -> a step to every
            concrete ``(T, x, p)`` present as a flow node (``_shape_nodes``) or as an
            ``extra`` endpoint (the w_all->concrete OUT-bridge);
          * ``w_any`` contributes only its stored rule-edge successors (IN-bridges point
            INTO w_any, never out).

        These fire for every visited node, tentative-edge endpoints included, so the new
        write's own concrete endpoints get their IN-bridge automatically.

        DEFENSE-IN-DEPTH ghost hop (F1/F2, 2026-07-17): for a DOUBLY-bridged shape
        (both a wildcard-userset shape and an object-wildcard shape) we ALSO step
        ``w_all(T,p) -> w_any(T,p)`` -- the virtual composition of the out-bridge and
        the in-bridge THROUGH any present-or-future concrete node of that shape (w_all ->
        [out-bridge] concrete -> [in-bridge] w_any). That closes the F1/F2 latent
        ``w_any -> w_all`` cycle at write time so set/graph admission stay in parity.
        This hop is UNREACHABLE for any constructible engine: compile rejects
        doubly-bridged schemas (``DoublyBridgedShapeError``), so ``self.doubly_bridged``
        is always empty. It fires only if that compile gate is bypassed/regressed; when
        it does, ``self._ghost_hop_fired`` flips True so a test can assert it never
        fires. See docs/spec-deviations.md 2026-07-17."""
        self._ensure_flow_graph()
        bridged_in = self.schema_info.bridged_in_shapes
        bridged_out = self.schema_info.bridged_out_shapes
        crossable = self.schema_info.crossable_shapes
        seen: set[FlowKey] = set()
        stack = [src]
        while stack:
            node = stack.pop()
            if node == dst:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(self._flow_adj.get(node, ()))
            stack.extend(v for (a, v) in extra if a == node)
            if len(node) == 3:
                # concrete (T, x, p), x != '*' (stars are 4-tuples): IN-bridge to w_any
                t, _x, p = node
                if (t, p) in bridged_in:
                    stack.append((t, '*', p, 'any'))
            elif node[3] == 'all' and (node[0], node[2]) in bridged_out:
                # w_all(T, p): OUT-bridge to every concrete (T, x, p) sibling present as
                # a flow node or as a tentative-edge endpoint.
                t, _s, p, _v = node
                ck: FlowKey
                for ck in self._shape_nodes.get((t, p), ()):
                    stack.append(ck)
                for (a, b) in extra:
                    for ck in (a, b):
                        if len(ck) == 3 and ck[0] == t and ck[2] == p:
                            stack.append(ck)
                # Defense-in-depth ghost hop: for a doubly-bridged shape, ALSO step
                # w_all -> w_any (out-bridge then in-bridge THROUGH any present-or-future
                # concrete of the shape). Unreachable for any constructible engine
                # (compile rejects doubly-bridged schemas); the flag lets a test pin
                # that it never fires. See the docstring + spec-deviations 2026-07-17.
                if (t, p) in self.doubly_bridged:
                    self._ghost_hop_fired = True
                    stack.append((t, '*', p, 'any'))
                # I14 CROSSING MIDDLE (TK69, 2026-09-16). The OUT-bridge loops above step
                # only to concretes the flow graph HOLDS, and it holds a node only once an
                # edge is incident on it (``_shape_node_ref``: "Added on the first incident
                # edge"). The graph index instead mints the middle ``(T, x, p)`` -- with
                # both bridges -- for every live ENTITY of type T
                # (``WildcardIndex._ensure_entity_middles``, invariant I14), so on a
                # CROSSABLE shape it can cross through an entity that no edge of that shape
                # touches. Add that middle VIRTUALLY, exactly as the bridges above are
                # virtual: one hop w_all -> w_any.
                #
                # ⚠ THE HOP IS SCHEMATIC AND UNGATED (TK70, 2026-09-17). It was added on
                # 2026-09-16 gated on ``_any_entity_of_type(t)``, with a comment saying the
                # gate "must not be dropped" because with no entity of type T the graph
                # minted no middle and ACCEPTED the same write -- so an ungated hop
                # over-rejected RELATIVE TO THE GRAPH. That premise was the `TK70` defect,
                # not a property worth matching: the graph was admitting a cycle that was
                # merely LATENT, and then permanently refusing whichever innocent write
                # later minted an entity of type T (the detonation). The graph now refuses
                # the latent write itself (``WildcardIndex::_reject_latent_star_cycle``),
                # so the two backends agree again -- and they agree on the SCHEMATIC rule,
                # which is the one the ghost hop three lines above has always stated:
                # the middle exists for any present-OR-FUTURE entity of the type, so a
                # cycle through it is a cycle by construction and the gate was reading
                # data where the rule is about the schema.
                #
                # Dropping the gate is what makes admission order-INDEPENDENT here: gated,
                # the same corpus refused a different write depending on whether an entity
                # of type T had arrived yet. Measured: docs/tk70-detonation-2026-09-17.md,
                # instrument formal/probes/tk70_latent_cycle_sweep_2026-09-17.py.
                elif (t, p) in crossable:
                    stack.append((t, '*', p, 'any'))
        return False

    # ------------------------------------------------------------------ #
    # Validation (§6.2) -- parity with the graph backend, side-effect free
    # ------------------------------------------------------------------ #

    def _validate(self, s_pred, s_type, s_name, relation, o_type, o_name,
                  pairs) -> None:
        # Every raise in this method is an `AdmissionRejected` (a `ValueError` subclass,
        # so every existing `except ValueError` is unaffected): this method IS the set
        # engine's admission gate, it runs BEFORE any mutation, and each of its three
        # refusals has a same-family counterpart in the graph index. Typing them keeps
        # the two backends' rejections one class, not two that happen to agree.
        # (1) object-wildcard gating: a T:* object is valid only for a declared shape.
        if o_name == '*' and (o_type, relation) not in self.schema_info.object_wildcard_shapes:
            raise AdmissionRejected(
                f"object wildcard {o_type}:* (relation {relation!r}) is not a declared "
                f"object-wildcard shape")

        # (2) type-restriction validity via the schema's strict Filters (same code as the
        #     graph backend). Subject-wildcard gating is encoded IN the Filters (a [T:*]
        #     restriction yields a subject_name='*' filter; [T] keeps rejecting T:*).
        triple = RelationalTriple(
            subject=Entity(s_type, s_name), relation=relation,
            object=Entity(o_type, o_name), subject_predicate=_denorm_pred(s_pred))
        if not any(f.apply(triple) for f in self.filters):
            # TK123 item 17: the same explanation the graph's ``RuleSet.apply`` gives.
            if self._declared is None:
                self._declared = declared_relations(self.ast, self._declared_types)
            raise AdmissionRejected(no_restriction_message(
                self._declared, tuple_text(s_pred, s_type, s_name, relation, o_type, o_name),
                o_type, relation))

        # (3) cycle rejection (§6.2): reject usersets whose membership would loop, matching
        #     the graph backend's cycle detection. Side-effect free -- uses existing ids only.
        if self._would_cycle(s_pred, s_type, s_name, relation, o_type, pairs):
            # TK177: name the way out, not only the cycle.
            raise AdmissionRejected(
                f"tuple {tuple_text(s_pred, s_type, s_name, relation, o_type, o_name)} would "
                f"create a cycle in the userset membership topology: with it, "
                f"{o_type}:{o_name} would end up inside itself (a group in its own members, "
                f"or an object that is its own ancestor through a recursive 'from'). "
                f"Instead, leave this tuple out, or remove the tuple that closes the loop")

    def _would_cycle(self, s_pred, s_type, s_name, relation, o_type, pairs) -> bool:
        # Since DEC-29 (TK-320) the constructor refuses every schema the graph refuses, so
        # ``_ruleset`` is never None here: the data-cycle asymmetry of census D10 (TK116,
        # 2026-10-04) is gone, pinned by
        # tests/test_tk116_oracle_only_setengine.py::test_data_cycle_admission_is_at_parity. The guard stays as a belt for a hand-poked engine.
        if self._ruleset is None:
            return False

        # Same-shape wildcard self-reference (e.g. group:*#member member group:g): a cycle
        # by construction that the graph backend also rejects (§1.5).
        if s_name == '*' and s_pred != '...' and (s_type, s_pred) == (o_type, relation):
            return True

        # The same self-reference at the ROUTED level: a rewrite can MINT the star
        # userset from a bare star subject -- e.g. `folder:* parent folder:f2` routes
        # (via the TTU rewrite's through-shape) to `folder:*#viewer viewer folder:f2`,
        # whose object participates in the wildcard's own (subject-wildcard) shape.
        # The graph rejects that write by construction: bridge-before-grant gives the
        # object node an in-bridge to the star userset node, and the grant edge closes
        # the two-cycle (wildcard.py's reworded cycle error). This one-hop guard stays
        # for documentation-exactness and cheapness; it is now largely SUBSUMED by the
        # bridge-aware reachability below (the star object v tags to w_all/w_any, the
        # concrete side takes its IN-bridge), but the raw-level guard above still cannot
        # see it (the raw subject is bare) and this catches it without a traversal. The
        # through-shape guard keeps it from over-rejecting: a routed star userset's shape
        # is always declared (`_expand_object_wildcard_shapes` / the D3 through-shape
        # derivation), so it never blocks a pair the graph would accept.
        for (ut, un, up), (vt, _vn, vr) in pairs:
            if (un == '*' and up != '...' and (ut, up) == (vt, vr)
                    and (ut, up) in self.schema_info.subject_wildcard_shapes):
                return True

        # A derived pair whose endpoints coincide is the trivial cycle (e.g.
        # doc:x#viewer viewer doc:x) -- blind-audit E3: the graph backend rejects
        # the same tuple.
        #
        # ⚠ PARITY PARTNER (ZT-P5-NEW, 2026-07-26). This rule is stated on the UNSPLIT
        # node key, so it also covers the STAR case ``u == v == (T,'*',p)`` -- the routed
        # edge the graph stores as ``w_any(T,p) -> w_all(T,p)`` across two distinct
        # node rows. The graph's core cycle check cannot see that as a self-loop, so it
        # used to ACCEPT while this rejected (accept/reject break + graph detonation on
        # the next innocent concrete write). ``WildcardIndex._reject_star_self_edge``
        # now restates exactly this rule for the position-split encoding. Keep the two
        # in step: they are ONE rule with two representations.
        if any(u == v for u, v in pairs):
            return True

        # Would adding any DERIVED edge u->v close a loop? (v already reaches u.) The
        # flow graph is now BRIDGE-AWARE (``_flow_reaches`` mirrors src/zanzibar/graphindex/wildcard.py
        # ``_ensure_bridges``: concrete->w_any IN-bridges and w_all->concrete OUT-bridges,
        # with w_any/w_all kept distinct), so a cycle that closes only through a
        # materialized wildcard bridge -- invisible to a bare RuleSet-edge walk -- is now
        # caught here. The tentative edges must carry the SAME star-position tagging as
        # the stored graph, so tag them via ``_flow_pair`` before feeding ``_flow_reaches``.
        # An edge that is not loop-capable is on no path back, so it asks nothing, and a
        # write with none of them never builds the flow graph.
        edges = self._loop_edges(pairs)
        for u, v in edges:
            if self._flow_reaches(v, u, edges):
                return True
        return False

    # ------------------------------------------------------------------ #
    # Object-node resolution shared by the evaluator
    # ------------------------------------------------------------------ #

    def _object_ids(self, o_type: str, o_name: str, rel: str) -> list[int]:
        """Interned ids for (o_type,o_name,rel) plus the star object (o_type,'*',rel) when
        declared and the query object is concrete (§6.3 object-side handling)."""
        ids: list[int] = []
        if o_name == '*':
            i = self.interner.get(o_type, '*', rel)          # intensional: star object only
            if i is not None:
                ids.append(i)
            return ids
        i = self.interner.get(o_type, o_name, rel)
        if i is not None:
            ids.append(i)
        if (o_type, rel) in self.schema_info.object_wildcard_shapes:
            si = self.interner.get(o_type, '*', rel)
            if si is not None:
                ids.append(si)
        return ids

    def _instances_of_type(self, t: str, memo: dict[str, set[str]]) -> set[str]:
        """Concrete instance names of a type (interner keys), for the strict ∀⇒∃
        expansion of star tuplesets. Rare path (star parents).

        N7: memoized per evaluation. This scans ALL interned keys (O(interner)); the
        interner never mutates during a read, so one scan per type serves an entire
        ``check`` / ``expand`` call. ``memo`` is a CALL-LOCAL dict, never persisted
        across writes (interner ids are only guaranteed stable within a single read).
        The returned set is shared read-only across calls in one evaluation -- callers
        only iterate it. The former ``query_names`` union arm is dropped: every call
        site passed ``frozenset()`` (query endpoints must never act as ∃-witnesses --
        strict ∀⇒∃), so the arm was always empty."""
        cached = memo.get(t)
        if cached is not None:
            return cached
        names = {n for (kt, n, _p) in self.interner.key_of.values() if kt == t and n != '*'}
        memo[t] = names
        return names

    # ------------------------------------------------------------------ #
    # check -- pointwise, short-circuiting (§6.3)
    # ------------------------------------------------------------------ #

    @_long_form_only("check('...', 'user', 'alice', 'viewer', 'doc', '1')", _SUBJECT_SIDE)
    def check(self, subject_predicate, subject_type: str, subject_name: str,
              relation: str, object_type: str, object_name: str) -> bool:
        """Is the subject related to the object? ``check("...", "user", "alice",
        "viewer", "doc", "d1")``, where ``subject_predicate`` is ``"..."`` for a bare
        subject or a relation for a userset (``"member", "group", "eng"``).

        Evaluated on demand over the stored tuples, ``and`` / ``but not`` included. It
        reads the engine's in-memory state only and issues no database query."""
        require_parts('check', _TUPLE_LONG, (subject_predicate, subject_type, subject_name, relation, object_type, object_name))  # TK179: a wrong type is a TypeError
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        reject_ellipsis_predicate(subject_predicate, 'check', write=False)  # TK123 item 9
        refuse_undeclared_subject(self._declared, 'check', subject_predicate,  # TK185
                                  s_type, s_name, (relation, o_type, o_name))
        refuse_undeclared_object(self._declared, 'check', o_type, relation)
        self._check_whole()
        s_pred = _norm_pred(subject_predicate)
        return self._check_eval(None, s_pred, s_type, s_name, relation, o_type, o_name)

    def check_many(self, requests) -> list[bool]:
        """``[self.check(*r) for r in requests]``: one answer per request, in order, each
        request the six parts of ``check`` (``SetEngine`` is long-form only, so a
        ``(user, relation, object)`` triple raises ``check``'s own ``TypeError``). Only the
        batch (a sequence) and each request's container type (tuple or list) are checked
        before any is answered; each request's arity, part types and undeclared type or
        relation are checked by ``check`` as that request is reached, so a bad later request
        raises after earlier ones were evaluated (nothing is returned, and a read has no
        side effect). ``Store.check_many`` and ``TupleSource.check_many`` do parse every
        request first."""
        if isinstance(requests, (str, bytes, dict)) or not hasattr(requests, '__iter__'):
            raise TypeError(f'check_many() requests must be a sequence of tuples, got '
                            f'{type(requests).__name__}')
        qs = list(requests)
        for i, q in enumerate(qs):
            if not isinstance(q, (tuple, list)):
                raise TypeError(f'check_many() request {i} must be a tuple of 6 parts, got '
                                f'{type(q).__name__}')
        return [self.check(*q) for q in qs]

    def _lookup_check(self, shared: '_LookupShared', s_pred, s_type: str, s_name: str,
                      relation: str, o_type: str, o_name: str) -> bool:
        """``check`` for ``lookup``'s own calls (TK-228): same answer, but the memo and the
        instance cache are the lookup's ``shared`` object. The subject was validated once by
        ``lookup``; the object refusal stays per call, as ``check`` has it."""
        refuse_undeclared_object(self._declared, 'check', o_type, relation)
        return self._check_eval(shared, s_pred, s_type, s_name, relation, o_type, o_name)

    def _check_eval(self, shared: '_LookupShared | None', s_pred, s_type: str, s_name: str,
                    relation: str, o_type: str, o_name: str) -> bool:
        subject = (s_type, s_name, s_pred)
        memo: dict[tuple[str, str, str], bool] = {}
        inst_memo: dict[str, set[str]] = {} if shared is None else shared.inst_memo   # N7
        stack: dict[tuple[str, str, str], int] = {}     # key -> stack depth
        # TK-228: shared mode only. ``taint`` counts events that make a frame's answer
        # root-relative: an in-stack hit, or a hit in the call-local memo (which holds only
        # frames that were NOT promoted). A frame is promoted to ``shared.memo`` iff ``taint``
        # did not move across its subtree, so a cycle rooted at a DESCENDANT also blocks it.
        taint = 0
        # Lowlink memo guard (see tests/oracle.py sat, kept in lockstep): a frame
        # whose subtree consulted an in-progress key computed only a provisional
        # answer -- memoizing it would poison non-short-circuiting boolean consumers
        # and make answers depend on bitmap/interner iteration order.
        _INF = float('inf')
        low = [_INF]
        # ZT-P1-6: every mutually-recursive frame below is a GENERATOR driven by
        # ``_drive`` on a heap stack -- ``x = yield f(...)`` is the recursive call.
        # The statements, their order and the short-circuiting are unchanged from the
        # recursive form (see ``_drive``); only the frames moved off the interpreter
        # stack, so a 2,000-long userset chain evaluates instead of raising
        # RecursionError.

        def sat(ot: str, on: str, rel: str) -> Generator[Any, Any, bool]:
            nonlocal taint
            key = (ot, on, rel)
            if shared is not None:
                cached = shared.memo.get(key)
                if cached is not None:
                    return cached
            cached = memo.get(key)
            if cached is not None:
                if shared is not None:
                    taint += 1
                return cached
            if key in stack:
                low[0] = min(low[0], stack[key])
                taint += 1
                return False
            expr = self.ast.get((ot, rel))
            if expr is None:
                if shared is not None:
                    shared.memo[key] = False
                    shared.promoted += 1
                else:
                    memo[key] = False
                return False
            taint_in = taint
            depth = len(stack)
            stack[key] = depth
            outer_low, low[0] = low[0], _INF
            # TK138/TK144: OpenFGA's implicit userset self-relation, kept in lockstep with
            # tests/oracle.py sat. A concrete userset subject o#r is a member of its own
            # declared node (o, r), outside the rewrite; star and bare subjects are not.
            if s_pred != '...' and s_name != '*' and subject == key:
                result = True
            else:
                result = yield sat_expr(expr, ot, on, rel)
            my_low = low[0]
            del stack[key]
            if my_low >= depth:
                if shared is not None and taint == taint_in:
                    shared.memo[key] = result               # TK-228: clean, root-independent
                    shared.promoted += 1
                else:
                    memo[key] = result
                    if shared is not None:
                        shared.unpromoted += 1
                low[0] = outer_low
            else:
                low[0] = min(outer_low, my_low)
            return result

        def sat_expr(expr, ot: str, on: str, rel: str) -> Generator[Any, Any, bool]:
            if isinstance(expr, Union):
                # any(...) over the children, in order, short-circuiting on True
                for c in expr.children:
                    if (yield sat_expr(c, ot, on, rel)):
                        return True
                return False
            if isinstance(expr, Intersection):
                # all(...) over the children, in order, short-circuiting on False
                for c in expr.children:
                    if not (yield sat_expr(c, ot, on, rel)):
                        return False
                return True
            if isinstance(expr, Exclusion):
                if not (yield sat_expr(expr.base, ot, on, rel)):
                    return False                      # `and`: subtract not evaluated
                return not (yield sat_expr(expr.subtract, ot, on, rel))
            if isinstance(expr, Direct):
                return (yield direct_leaf(expr, ot, on, rel))
            if isinstance(expr, Computed):
                return (yield sat(ot, on, expr.relation))
            if isinstance(expr, TTU):
                return (yield ttu_leaf(expr.target_rel, expr.tupleset_rel, ot, on))
            raise TypeError(f'unknown AST node {expr!r}')

        def direct_leaf(direct, ot: str, on: str, rel: str) -> Generator[Any, Any, bool]:
            restr = self._restrictions_of(direct)
            nodes = [self.node_sets[i] for i in self._object_ids(ot, on, rel) if i in self.node_sets]
            if not nodes:
                return False

            def in_entities(uid):
                return uid is not None and any(uid in ns.entities for ns in nodes)

            def in_usersets(uid):
                return uid is not None and any(uid in ns.usersets for ns in nodes)

            if s_name == '*':
                # intensional on this branch's own restrictions: the matching star
                # sentinel granted here...
                if s_pred == '...':
                    if (s_type, '...', True) in restr and in_entities(
                            self.interner.get(s_type, '*', '...')):
                        return True
                elif (s_type, s_pred, True) in restr and in_usersets(
                        self.interner.get(s_type, '*', s_pred)):
                    return True
                # ...or flow-through: '*' resolves through granted usersets like any
                # subject (blind-audit D1 -- a literal-subject reading, unverified against
                # OpenFGA, whose check refuses a `user:*` subject on a `but not` relation; the
                # graph closure and this engine's own expand already behave this way,
                # and per-branch-only is structurally unimplementable in the graph)
                return (yield member_via_usersets(nodes, restr))

            if s_pred == '...':
                # concrete bare entity
                if (s_type, '...', False) in restr and in_entities(
                        self.interner.get(s_type, s_name, '...')):
                    return True
                if (s_type, '...', True) in restr and in_entities(
                        self.interner.get(s_type, '*', '...')):
                    return True
                return (yield member_via_usersets(nodes, restr))

            # userset query subject
            if (s_type, s_pred, False) in restr and in_usersets(
                    self.interner.get(s_type, s_name, s_pred)):
                return True
            if (s_type, s_pred, True) in restr and in_usersets(
                    self.interner.get(s_type, '*', s_pred)):
                return True
            return (yield member_via_usersets(nodes, restr))

        def member_via_usersets(nodes, restr) -> Generator[Any, Any, bool]:
            # iterate only usersets (small, topology-shaped -- the §5 performance invariant)
            for ns in nodes:
                for uid in ns.usersets:
                    t, n, p = self.interner.key(uid)
                    if n != '*':
                        if (t, p, False) in restr and (yield sat(t, n, p)):
                            return True
                    elif (t, p, True) in restr:
                        # ∀-shaped grant (T:*#P): ∃ an INSTANCE of T whose P contains
                        # the subject. Instances come from tuple-mentioned names only
                        # (blind-audit: never from ids_of_shape, which misses members
                        # via Computed/TTU; and never from query endpoints, which
                        # would let a ghost witness its own existence -- strict ∀⇒∃)
                        for inst in self._instances_of_type(t, inst_memo):
                            if (yield sat(t, inst, p)):
                                return True
            return False

        def ttu_leaf(target_rel: str, tupleset_rel: str, ot: str,
                     on: str) -> Generator[Any, Any, bool]:
            nodes = [self.node_sets[i] for i in self._object_ids(ot, on, tupleset_rel)
                     if i in self.node_sets]
            for ns in nodes:
                # tupleset subjects (parents) live in entities (bare) -- iterated per §6.3;
                # userset tuplesets are unusual but handled for completeness.
                # N8: reads never mutate node_sets, so iterate lazily (no list copies).
                for pid in chain(ns.entities, ns.usersets):
                    pt, pn, _pp = self.interner.key(pid)
                    if pn != '*':
                        if (s_type, s_name, s_pred) == (pt, pn, target_rel):
                            return True                       # the from-chain userset itself
                        if (yield sat(pt, pn, target_rel)):
                            return True
                    else:
                        if (s_type, s_pred) == (pt, target_rel):
                            return True                       # star/userset subject of that shape
                        # tuple-mentioned instances only: query endpoints must not
                        # act as ∃-witnesses (strict ∀⇒∃; blind-audit O3)
                        for inst in self._instances_of_type(pt, inst_memo):
                            if (yield sat(pt, inst, target_rel)):
                                return True
            return False

        return _drive(sat(o_type, o_name, relation))

    # ------------------------------------------------------------------ #
    # expand -- bulk, memoized MemberSets (§6.3)
    # ------------------------------------------------------------------ #

    @_long_form_only("expand('viewer', 'doc', '1')", _OBJECT_SIDE)
    def expand(self, relation: str, o_type: str, o_name: str,
               memo: dict | None = None) -> MemberSet:
        """The full member set of (o_type, o_name, relation) as a MemberSet.

        Concrete entity/userset members land in ``pos``; subject wildcards become star
        shapes in ``stars`` (never enumerated). Never interns on read. The ids in the
        returned ``MemberSet`` are internal interner handles with no staleness check;
        callers wanting keys use ``lookup_reverse`` + ``result_keys`` / ``excluded_keys``."""
        if memo is None:   # TK179: the top-level call only, not each recursion
            require_parts('expand', ('relation', 'o_type', 'o_name'), (relation, o_type, o_name))
            refuse_undeclared_object(self._declared, 'expand', o_type, relation)  # TK185
        # Provenance (moved out of the docstring, TK123 item 14): §6.3.
        if memo is None:
            self._check_whole()
        top = memo is None   # TK-304: the listing boundary, as for the refusal above
        if memo is None:
            memo = {}
        inst_memo: dict[str, set[str]] = {}             # N7: per-eval _instances_of_type cache
        stack: dict[tuple[str, str, str], int] = {}     # key -> stack depth
        visited: set[tuple[str, str, str]] = set()      # TK144: every declared key evaluated
        ops, pop = self.ops, self.population
        # Lowlink memo guard, same as check()/the oracle: a frame whose subtree
        # consulted an in-progress key holds a provisional (under-approximated)
        # MemberSet and must not be memoized.
        _INF = float('inf')
        low = [_INF]
        # ZT-P1-6: generator frames driven by ``_drive`` on a heap stack, exactly as
        # in ``check`` (same statements, same order, same memo/cycle handling) --
        # ``lookup_reverse`` over a deep userset chain no longer raises RecursionError.

        def do(ot: str, on: str, rel: str) -> Generator[Any, Any, MemberSet]:
            key = (ot, on, rel)
            cached = memo.get(key)
            if cached is not None:
                return cached
            if key in stack:
                low[0] = min(low[0], stack[key])
                return ms.empty(ops)
            expr = self.ast.get((ot, rel))
            if expr is None:
                memo[key] = ms.empty(ops)
                return memo[key]
            visited.add(key)
            depth = len(stack)
            stack[key] = depth
            outer_low, low[0] = low[0], _INF
            r = yield do_expr(expr, ot, on, rel)
            my_low = low[0]
            del stack[key]
            if my_low >= depth:
                memo[key] = r
                low[0] = outer_low
            else:
                low[0] = min(outer_low, my_low)
            return r

        def do_expr(expr, ot, on, rel) -> Generator[Any, Any, MemberSet]:
            acc: MemberSet | None
            if isinstance(expr, Union):
                acc = ms.empty(ops)
                for c in expr.children:
                    acc = ms.union(acc, (yield do_expr(c, ot, on, rel)), ops, pop)
                return acc
            if isinstance(expr, Intersection):
                acc = None
                for c in expr.children:
                    m = yield do_expr(c, ot, on, rel)
                    acc = m if acc is None else ms.intersect(acc, m, ops, pop)
                return acc if acc is not None else ms.empty(ops)
            if isinstance(expr, Exclusion):
                base = yield do_expr(expr.base, ot, on, rel)      # base before subtract,
                sub = yield do_expr(expr.subtract, ot, on, rel)   # as in the call args
                return ms.subtract(base, sub, ops, pop)
            if isinstance(expr, Direct):
                return (yield direct_expand(expr, ot, on, rel))
            if isinstance(expr, Computed):
                return (yield do(ot, on, expr.relation))
            if isinstance(expr, TTU):
                return (yield ttu_expand(expr.target_rel, expr.tupleset_rel, ot, on))
            raise TypeError(f'unknown AST node {expr!r}')

        def direct_expand(direct, ot, on, rel) -> Generator[Any, Any, MemberSet]:
            restr = self._restrictions_of(direct)
            nodes = [self.node_sets[i] for i in self._object_ids(ot, on, rel) if i in self.node_sets]
            pos = ops.new()
            stars: set[tuple[str, str]] = set()
            acc = ms.empty(ops)
            for ns in nodes:
                for (rtype, rpred, rwild) in restr:
                    if rpred != '...':
                        continue
                    if rwild:
                        sid = self.interner.get(rtype, '*', '...')
                        if sid is not None and sid in ns.entities:
                            stars.add((rtype, '...'))
                    else:
                        # intersect the (small) node entities against the persistent
                        # type-population mask directly; wrapping pop(...) in ops.new()
                        # copied the whole O(population) mask per expand (& returns a
                        # new set, so neither operand is mutated). N8: drop the copy of
                        # ns.entities too -- `&` reads it without mutating.
                        pos |= (ns.entities & pop((rtype, '...')))
                for uid in ns.usersets:
                    t, n, p = self.interner.key(uid)
                    if n != '*':
                        if (t, p, False) in restr:
                            pos.add(uid)                              # the userset node itself
                            acc = ms.union(acc, (yield do(t, n, p)), ops, pop)
                    elif (t, p, True) in restr:
                        stars.add((t, p))                             # covers all usersets of shape
                        # tuple-mentioned instances, not ids_of_shape: an instance
                        # whose P-membership exists only via Computed/TTU never
                        # interns (T, n, P) and would be missed (blind-audit E2)
                        for inst in self._instances_of_type(t, inst_memo):
                            acc = ms.union(acc, (yield do(t, inst, p)), ops, pop)
            local = MemberSet(ops.freeze(pos), frozenset(stars), ops.freeze())
            return ms.union(local, acc, ops, pop)

        def ttu_expand(target, tupleset, ot, on) -> Generator[Any, Any, MemberSet]:
            nodes = [self.node_sets[i] for i in self._object_ids(ot, on, tupleset)
                     if i in self.node_sets]
            acc = ms.empty(ops)
            for ns in nodes:
                # N8: reads never mutate node_sets, so iterate lazily (no list copies).
                for pid in chain(ns.entities, ns.usersets):
                    pt, pn, _pp = self.interner.key(pid)
                    if pn != '*':
                        acc = ms.union(acc, (yield do(pt, pn, target)), ops, pop)
                        fid = self.interner.get(pt, pn, target)       # from-chain userset itself
                        if fid is not None:
                            acc = ms.union(acc, ms.singleton_entity(fid, ops), ops, pop)
                    else:
                        acc = ms.union(acc, ms.star((pt, target), ops), ops, pop)
                        # tuple-mentioned instances only (no endpoint witnesses; O3)
                        for inst in self._instances_of_type(pt, inst_memo):
                            acc = ms.union(acc, (yield do(pt, inst, target)), ops, pop)
            return acc

        m = _drive(do(o_type, o_name, relation))
        # Keys a caller-shared memo already held were evaluated by an earlier call, so
        # their subtrees are not in ``visited``; the memo's keys are a superset of them.
        m = self._self_relation_corrected(m, relation, o_type, o_name, visited | set(memo))
        # TK-304: the top-level call lists only subjects check() takes back; a recursion
        # (a caller-shared memo) gets the modelled MemberSet unpruned.
        return self._declared_members(m) if top else m

    def _declared_members(self, m: MemberSet) -> MemberSet:
        """``m`` without the members, stars and exclusions whose ``(type, predicate)``
        ``check`` refuses as a subject (``readcheck.py::lists_subject_shape``): a userset
        ``T:n#p`` a TTU target reached on a tupleset type ``T`` that declares no ``p``. Such a
        userset has no members, so this drops no user. ``m`` itself when nothing drops."""
        # Provenance: TK-304 (docs/tk304-prune-undeclared-usersets-2026-11-23.md D1). A
        # boundary post-filter, outside the modelled ``expand.do`` recursion.
        declared, key_of = self._declared, self.interner.key_of
        ok = functools.partial(lists_subject_shape, declared)
        drop_pos = [i for i in m.pos if not ok(key_of[i][0], key_of[i][2])]
        drop_neg = [i for i in m.neg if not ok(key_of[i][0], key_of[i][2])]
        stars = frozenset(s for s in m.stars if ok(s[0], s[1]))
        ipos = frozenset(k for k in m.ipos if ok(k[0], k[2]))
        ineg = frozenset(k for k in m.ineg if ok(k[0], k[2]))
        if not (drop_pos or drop_neg or len(stars) != len(m.stars)
                or len(ipos) != len(m.ipos) or len(ineg) != len(m.ineg)):
            return m
        ops = self.ops
        return MemberSet(ops.freeze(set(m.pos) - set(drop_pos)), stars,
                         ops.freeze(set(m.neg) - set(drop_neg)), ipos, ineg)

    def _self_relation_corrected(self, m: MemberSet, relation: str, o_type: str,
                                 o_name: str, candidates) -> MemberSet:
        """Apply OpenFGA's implicit userset self-relation to an expanded MemberSet
        (TK144; ``check`` already applies it pointwise).

        The algebra above expands WITHOUT the self-relation, so it is exact for every
        subject whose own node the evaluation never reaches; only a userset subject
        ``T:o#r`` whose node ``(T, o, r)`` the walk evaluated can answer differently, and
        the walk records every such key. Each candidate is decided by ``check`` (exact)
        and the MemberSet corrected: an interned id goes to ``pos`` / ``neg`` exactly as
        ``memberset._normalize`` would place it (pos never holds a star-covered id); a key
        with no id goes to the ``ipos`` / ``ineg`` key channel. Never interns."""
        pos, neg = set(m.pos), set(m.neg)
        ipos, ineg = set(m.ipos), set(m.ineg)
        changed = False
        for (t, n, p) in sorted(candidates):
            if n == '*' or p == '...' or (t, p) not in self.ast:
                continue        # star (D1), bare, or undeclared: no self-relation
            want = self.check(p, t, n, relation, o_type, o_name)
            covered = (t, p) in m.stars
            uid = self.interner.get(t, n, p)
            if uid is not None:
                have = uid in pos or (covered and uid not in neg)
                if want == have:
                    continue
                changed = True
                if want:
                    (neg.discard if covered else pos.add)(uid)
                else:
                    pos.discard(uid)
                    if covered:
                        neg.add(uid)
            else:
                key = (t, n, p)
                have = key in ipos or (covered and key not in ineg)
                if want == have:
                    continue
                changed = True
                if want:
                    (ineg.discard if covered else ipos.add)(key)
                else:
                    ipos.discard(key)
                    if covered:
                        ineg.add(key)
        if not changed:
            return m
        ops = self.ops
        return MemberSet(ops.freeze(pos), m.stars, ops.freeze(neg),
                         frozenset(ipos), frozenset(ineg))

    # ------------------------------------------------------------------ #
    # Lookups (§6.4)
    # ------------------------------------------------------------------ #

    @_long_form_only("lookup_reverse('viewer', 'doc', '1')", _OBJECT_SIDE)
    def lookup_reverse(self, relation: str, object_type: str, object_name: str) -> SetLookupResult:
        """Everything that can reach the object: expand rendered as a SetLookupResult.

        Concretes come from the MemberSet's ``pos``; star shapes become symbolic markers
        (never enumerated to concretes); the MemberSet's ``neg`` becomes
        ``excluded_node_ids`` -- "every subject of a marker's shape EXCEPT these", the
        same channel the graph index fills from a derived relation's residue. A caller
        listing users must subtract it: under ``define viewer: [user:*] but not banned``
        with a ``user:*`` grant and ``mallory`` banned, the result is the ``('user',
        '...')`` marker with mallory's id excluded (before 0.0.5, ``neg`` was dropped
        and the result read as "every user"). ``pos`` and ``neg`` are disjoint by
        construction, so the subtraction is unambiguous."""
        require_parts('lookup_reverse', _REVERSE_LONG, (relation, object_type, object_name))  # TK179: a wrong type is a TypeError
        # Provenance (moved out of the docstring, TK123 item 14): TK139.
        # Provenance (moved out of the docstring, TK123 item 14): §6.4.
        o_type, o_name = object_type, object_name  # TK123 item 7
        refuse_undeclared_object(self._declared, 'lookup_reverse', o_type, relation)  # TK185
        m = self.expand(relation, o_type, o_name)
        result = SetLookupResult(id_stamp=self._id_stamp())
        result.node_ids = set(m.pos)
        result.markers = set(m.stars)
        result.excluded_node_ids = set(m.neg)
        result.implicit_keys = set(m.ipos)              # TK144: members with no id
        result.implicit_excluded_keys = set(m.ineg)
        return result

    @_long_form_only("lookup_bitmap('...', 'user', 'alice', object_type='doc', "
                     "relation='viewer', ids=ids)", _SUBJECT_SIDE)
    def lookup_bitmap(self, subject_predicate, subject_type: str, subject_name: str, *,
                      object_type: str, relation: str, ids: IdSource) -> BitmapLookup:
        """Which objects of one type may the subject see, as one compressed set of integers
        (``Store.lookup_bitmap`` is the same question to the graph index).

        This engine keeps no numbers of its own that would survive it, so ``ids`` is required:
        a ``BitmapIds`` for yours, or a ``LibraryIds`` over a library map table. An allowed name
        without a number is only listed in ``unmapped``: a filter that ignores it leaves that
        row out. Computed anew on every call."""
        require_id_source('lookup_bitmap', ids, optional=False)
        refuse_undeclared_object(self._declared, 'lookup_bitmap', object_type, relation)
        s_pred = self._lookup_subject(subject_predicate, subject_type, subject_name)
        view = self._object_view()
        key = (object_type, relation)               # only what this one relation reads
        got = self._evaluator(view).lookup(s_pred, subject_type, subject_name, [key]).sets[key]
        # names first: the caller's resolver may write, which changes the view
        names = view.names_of(object_type, got.pos, subject_name)
        excluded = view.names_of(object_type, got.neg, subject_name)
        return resolve_lookup(names, ids, self.ops, covers_all=bool(got.stars),
                              excluded=excluded)

    @_long_form_only("lookup_reverse_bitmap('viewer', 'doc', '1', subject_type='user', "
                     "ids=ids)", _OBJECT_SIDE)
    def lookup_reverse_bitmap(self, relation: str, object_type: str, object_name: str, *,
                              subject_type: str, subject_predicate: str = '...',
                              ids: IdSource) -> BitmapLookup:
        """Which subjects of one type (and ``subject_predicate``, ``'...'`` for a plain user)
        have the relation on the object, as one compressed set of integers. ``ids`` is as in
        ``lookup_bitmap``."""
        require_id_source('lookup_reverse_bitmap', ids, optional=False)
        require_str('lookup_reverse_bitmap', 'subject_type', subject_type)
        require_str('lookup_reverse_bitmap', 'subject_predicate', subject_predicate)
        res = self.filter_result(self.lookup_reverse(relation, object_type, object_name),
                                 subject_type, subject_predicate)
        return self._as_bitmap(res, ids)

    def _as_bitmap(self, res: SetLookupResult, ids: IdSource) -> BitmapLookup:
        """``res``, already of ONE shape. A marker is then that shape's: everything of it,
        except the excluded keys."""
        names = {n for _t, n, _p in self.result_keys(res)}
        excluded = {n for _t, n, _p in self.excluded_keys(res)} if res.markers else set()
        return resolve_lookup(names, ids, self.ops, covers_all=bool(res.markers),
                              excluded=excluded)

    def filter_result(self, res: SetLookupResult, entity_type: str | None = None,
                      predicate: str | None = None) -> SetLookupResult:
        """A copy of a ``lookup`` / ``lookup_reverse`` result keeping only the entries of
        one type and/or predicate: every id, marker, excluded id and implicit key
        whose ``(type, predicate)`` matches every filter given. From ``lookup`` the
        entries are objects (``predicate`` is the relation); from ``lookup_reverse`` they
        are subjects (``predicate`` is ``"..."`` for a bare subject such as a user, or the
        relation of a userset). Both ``None`` returns ``res`` itself. An exclusion always
        has its marker's shape, so the filtered result still reads as "keys, plus every
        subject of a marker's shape, minus the excluded keys". The ids are classified
        through this instance's id map, so the same staleness rule as ``result_keys``
        applies (``StaleLookupIds``); the copy keeps the result's ``id_stamp``.

        ``predicate="..."`` is accepted because this one filter serves both directions;
        on a ``lookup`` result, whose entries are objects, it matches nothing and the
        copy is empty. (``Store.lookup(relation="...")`` refuses instead, since there
        the filter can only be a mistake.)"""
        # Provenance: TK156 (docs/tk156-lookup-filter-2026-10-19.md D1/D2). A post-filter
        # on purpose: ``lookup_reverse`` is a content-pinned anchor, and filtering a
        # computed result changes no modelled algorithm.
        matches = shape_filter('filter_result', entity_type, predicate)
        # TK185 step 4: the lookup filter rules; '...' (a bare subject) is legal because
        # this also filters lookup_reverse results
        refuse_undeclared_filter(self._declared, 'filter_result', 'entity_type',
                                 entity_type, 'predicate', predicate, bare=True)
        if matches is None:
            return res
        self._check_whole()
        key_of = self.interner.key_of

        def keep(ids, field_name):
            self._translate(res, ids, field_name)        # stamp + dead-id refusal
            return {i for i in ids if matches(key_of[i][0], key_of[i][2])}
        return SetLookupResult(
            node_ids=keep(res.node_ids, 'node_ids'),
            markers={m for m in res.markers if matches(m[0], m[1])},
            excluded_node_ids=keep(res.excluded_node_ids, 'excluded_node_ids'),
            id_stamp=res.id_stamp,
            implicit_keys={k for k in res.implicit_keys if matches(k[0], k[2])},
            implicit_excluded_keys={k for k in res.implicit_excluded_keys
                                    if matches(k[0], k[2])})

    def result_keys(self, res: SetLookupResult) -> set[NodeKey]:
        """Translate ``res.node_ids`` to their stable ``(type, name, predicate)``
        surrogate keys. Interner ids are recycled instance-local handles -- valid
        against THIS instance until an id is freed (a remove, or a catch-up applying
        another instance's remove) or the engine is rebuilt; after that, or on another
        instance, this raises ``StaleLookupIds``.

        This is the CONCRETE third of a lookup result only. A result that crosses a
        service boundary is three parts: these keys, ``res.markers`` (already
        portable ``(type, predicate)`` shapes), and ``excluded_keys(res)`` -- the
        subjects a marker covers but ``check`` refuses. Sending a marker without its
        exclusions over-grants: under ``define viewer: [user:*] but not banned`` with
        a ``user:*`` grant and ``mallory`` banned, ``lookup_reverse`` is the
        ``('user', '...')`` marker with mallory excluded, and ``result_keys`` alone is
        ``set()``.

        A key is ``(type, name, predicate)``, but ``check`` takes
        ``(subject_predicate, subject_type, subject_name, ...)``: for a key ``(t, n, p)``
        call ``check(p, t, n, ...)``."""
        require_instance('SetEngine.result_keys', 'res', res, SetLookupResult, what="lookup() or lookup_reverse()'s result")  # TK179
        # Provenance (moved out of the docstring, TK123 item 14): TK139 review,
        # ``docs/tk139-lookup-reverse-exclusions-2026-10-13.md``.
        self._check_whole()
        return self._translate(res, res.node_ids, 'node_ids') | set(res.implicit_keys)

    def excluded_keys(self, res: SetLookupResult) -> set[NodeKey]:
        """Translate ``res.excluded_node_ids`` to stable ``(type, name, predicate)``
        keys: the portable form of "every subject of a marker's shape EXCEPT these".
        The companion of ``result_keys``; a caller expanding ``res.markers`` must
        subtract these."""
        require_instance('SetEngine.excluded_keys', 'res', res, SetLookupResult, what="lookup() or lookup_reverse()'s result")  # TK179
        # Provenance (moved out of the docstring, TK123 item 14): TK139.
        self._check_whole()
        return (self._translate(res, res.excluded_node_ids, 'excluded_node_ids')
                | set(res.implicit_excluded_keys))

    def _id_stamp(self) -> tuple[int, int]:
        """TK154: the stamp a lookup result carries -- which id map, and how many frees."""
        return (self.interner.serial, self.interner.frees)

    def _check_id_stamp(self, res: SetLookupResult, field: str) -> None:
        """TK154: refuse a result read from another id map, or before an id was freed (a
        freed id may since have been re-acquired for another entity)."""
        stamp = res.id_stamp
        if stamp is None:
            return
        serial, frees = stamp
        if serial != self.interner.serial:
            raise StaleLookupIds(field, [], 'the engine was rebuilt, or the result came from '
                                 'another SetEngine instance, so its interner ids belong '
                                 'to a different id map')
        if frees != self.interner.frees:
            raise StaleLookupIds(field, [], 'a write (or catch-up) since the lookup freed an '
                                 'interner id, which may since have been reused for '
                                 'another entity')

    def _translate(self, res: SetLookupResult, ids, field: str) -> set[NodeKey]:
        """TK154: stamp check, then a named refusal for any id with no entity."""
        self._check_id_stamp(res, field)
        key_of = self.interner.key_of
        missing = sorted(i for i in ids if i not in key_of)
        if missing:
            raise StaleLookupIds(field, missing, f'they name no entity in this engine (store '
                                 f'{self.store_id!r}): the result predates a write that '
                                 f'removed them, or it came from another engine')
        return {key_of[i] for i in ids}

    def _reverse_neighbors(self, oid: int) -> list[int]:
        """Candidate object nodes one reverse membership hop from a node the subject
        is (a candidate) member of -- the dual of ``expand``'s forward edges:

        - **H1 userset fan-in:** ``member_of[oid]`` -- objects that granted this
          userset node a relation (``group:g#member viewer doc:x`` etc.).
        - **H2 same-object Computed/TTU-tupleset dependents:** ``_object_deps`` --
          relations ``R`` on the SAME object anchored by this node's relation.
        - **H3 TTU from-chain:** the entity's stored tupleset memberships
          (``member_of`` of the bare / star-bare node) crossed with ``_ttu_map`` -- a
          stored parent tuple lets ``parent#target_rel`` reach ``object#R``.

        Returns interned ids only; an unreachable/uninterned candidate is dropped
        (it can carry no result). Bare-entity/star nodes contribute their H1 edges
        but generate no H2/H3 (their relation slot is not a declared relation)."""
        return self._reverse_neighbors_key(*self.interner.key(oid), oid=oid)

    def _reverse_neighbors_key(self, t: str, n: str, rel: str,
                               oid: int | None = None) -> list[int]:
        """``_reverse_neighbors`` addressed by SURROGATE KEY rather than interned id,
        so the walk can seed from an UNINTERNED subject shape (H2/H3 need only the
        bare siblings interned, not the ``(t, n, rel)`` node itself). ``oid`` is the
        node's id when known (drives H1 ``member_of``); pass ``None`` for a key with
        no live node -- H1 is then empty, but the H1-star-coverage and H2/H3 hops
        still fire off the (interned) siblings. See ``_reverse_neighbors``."""
        out: list[int] = []
        if oid is None:
            oid = self.interner.get(t, n, rel)
        if oid is not None:
            mo = self.member_of.get(oid)                   # H1 direct fan-in
            if mo is not None:
                out.extend(mo)
        if n != '*':                                       # H1 star coverage
            # the wildcard sibling (t, '*', rel) covers this node: a `[t:*]`
            # (bare) or `[t:*#rel]` (userset) grant made to the star sentinel is
            # inherited by every concrete member of the shape (check's star-restr
            # branch). Verified downstream by check() like any other candidate.
            star_id = self.interner.get(t, '*', rel)
            if star_id is not None:
                mos = self.member_of.get(star_id)
                if mos is not None:
                    out.extend(mos)
        if rel != '...':
            for R in self._object_deps.get((t, rel), ()):  # H2
                rid = self.interner.get(t, n, R)
                if rid is not None:
                    out.append(rid)
            # H3 (TTU from-chain over bare parent tuplesets): the concrete bare
            # sibling (t, n, '...') carries this entity's stored parent tuples, and
            # -- when (t, n) is a concrete instance -- so does the STAR bare sibling
            # (t, '*', '...'). A stored star parent tuple `Q:q ts t:*` makes EVERY
            # tuple-mentioned instance of t a parent of Q:q (check's strict forall=>
            # exists, ttu_leaf's star branch), so a subject confirmed on (t, n, rel)
            # must hop to (Q, q, R) for R in _ttu_map[(Q, ts, rel)] just as for a
            # concrete parent. This is the bare twin of the H1 star fold above (line
            # ~1009). For n == '*' the concrete bare_id already IS the star bare, so
            # do not double-process. Candidates are check-confirmed at visit, so this
            # is a pure completeness addition (over-approx safe).
            bare_ids = [self.interner.get(t, n, '...')]     # H3 concrete bare parent
            if n != '*':
                bare_ids.append(self.interner.get(t, '*', '...'))  # H3 star bare parent
            for bare_id in bare_ids:
                if bare_id is None:
                    continue
                mob = self.member_of.get(bare_id)
                if mob is None:
                    continue
                for pid in mob:
                    ot, on, ts = self.interner.key(pid)
                    for R in self._ttu_map.get((ot, ts, rel), ()):
                        rid = self.interner.get(ot, on, R)
                        if rid is not None:
                            out.append(rid)
        return out

    @_long_form_only("lookup('...', 'user', 'alice')", _SUBJECT_SIDE)
    def lookup(self, subject_predicate, subject_type: str, subject_name: str) -> SetLookupResult:
        """Everything the subject can reach.

        Returns a ``SetLookupResult``: the concrete objects the subject has a relation
        to, plus intensional ``(type, relation)`` markers meaning "every object of that
        type", each with the objects it excludes (under ``but not`` / ``and``). The answer is
        exact, and computed set by set over the stored tuples: no object is checked one by
        one.

        The first lookup after opening or ``rebuild()`` also builds the engine's index of
        the tuples by object, which takes time and memory in proportion to the store;
        writes keep it up to date after that."""
        s_pred = self._lookup_subject(subject_predicate, subject_type, subject_name)
        result = SetLookupResult(id_stamp=self._id_stamp())
        view = self._object_view()
        got = self._evaluator(view).lookup(s_pred, subject_type, subject_name)
        id_of = self.interner.id_of
        for (t, rel), members in got.sets.items():
            if members.stars:
                result.markers.add((t, rel))
            for ordinals, ids, unnumbered in (
                    (members.pos, result.node_ids, result.implicit_keys),
                    (members.neg, result.excluded_node_ids, result.implicit_excluded_keys)):
                if not ordinals:
                    continue
                keys = list(zip(repeat(t), view.names_of(t, ordinals, subject_name), repeat(rel)))
                found = set(map(id_of.get, keys))
                if None in found:
                    # a key no tuple interned: the userset subject's own object (TK144)
                    found.discard(None)
                    unnumbered.update(k for k in keys if k not in id_of)
                ids.update(cast('set[int]', found))
            if members.stars:
                # the objects the marker covers are listed too, where they have an id
                covered = set(self.interner.ids_of_shape.get((t, rel), ()))
                result.node_ids |= covered - result.excluded_node_ids
                own = (t, subject_name, rel)
                if (s_pred != '...' and subject_name != '*' and t == subject_type
                        and own not in id_of and own not in result.implicit_excluded_keys):
                    result.implicit_keys.add(own)
        return result

    def _lookup_subject(self, subject_predicate, subject_type: str, subject_name: str) -> str:
        """What both lookups refuse of a subject; returns the normalised predicate."""
        require_parts('lookup', _LOOKUP_LONG, (subject_predicate, subject_type, subject_name))  # TK179: a wrong type is a TypeError
        self._check_whole()
        reject_ellipsis_predicate(subject_predicate, 'lookup', write=False)  # TK123 item 9
        refuse_undeclared_subject(self._declared, 'lookup', subject_predicate,  # TK185
                                  subject_type, subject_name)
        return _norm_pred(subject_predicate)

    def _evaluator(self, view: ObjectView) -> Evaluator:
        """The roaring engine's subject-bound evaluator over ``view`` (TK-358)."""
        if self._plan is None:
            self._plan = Plan(self.ast)             # schema only: kept across rebuilds
        return Evaluator(view, self._plan)

    def _lookup(self, subject_predicate, subject_type: str, subject_name: str,
                shared: '_LookupShared') -> SetLookupResult:
        """The reverse walk ``lookup`` answered with until TK-358, kept as the referee of
        its tests: every candidate is confirmed by ``check``. The arguments are not
        validated here."""
        # Implementation notes (moved out of the docstring, TK123 item 14 / A40):
        # The dual of ``expand``: a reverse BFS over membership edges from the subject
        # (seeded by its direct memberships, propagated by ``_reverse_neighbors``'s
        # H1/H2/H3 hops -- the mirror of ``check``'s direct-userset / Computed / TTU
        # recursion). Each surfaced candidate is confirmed by ``check`` (exact under
        # booleans, so an over-approximate candidate that an ``and``/``but not`` excludes
        # is dropped), and only confirmed nodes propagate -- so the walk touches the
        # subject's reachable neighborhood, never the whole store. Replaces the former
        # O(stored-tuples) candidate sweep (``_lookup_sweep``, kept as the differential
        # test reference); the write-time reverse-dependency interning (``_apply_add``)
        # still guarantees every reachable object key has an id for the walk to find.
        # Markers are intensional and exact by construction: one star-object check per
        # declared relation, so star coverage arriving through Computed/TTU hops
        # surfaces without enumerating names.
        #
        # N17 -- **wildcard-bridge seeding.** An object-wildcard grant ``s #... rel T:*``
        # makes ``s`` a member of every concrete ``(T, X, rel)``, but the reverse walk
        # only ever reaches the ``(T, '*', rel)`` star node, never the wildcard-covered
        # concrete siblings ``(T, X, rel)``. That is harmless while those concretes are
        # *direct* results -- the intensional marker ``(T, rel)`` covers them exactly
        # (S4) -- but the walk would then silently drop any DOWNSTREAM object whose
        # membership is inherited THROUGH such a concrete node (a TTU from-chain, or a
        # non-wildcard userset restriction), which no marker covers. ``check`` crosses
        # from one object's membership to another's by exactly two mechanisms (see
        # ``member_via_usersets`` / ``ttu_leaf``): (a) a NON-wildcard userset restriction
        # ``[T#r]`` lifts ``T:X#r``'s members onto a grantee, and (b) a TTU from-chain
        # ``R2: r from ts`` evaluates a stored tupleset parent ``T:X`` at ``r``. To keep
        # the whole walk O(reachable) rather than falling back to the O(store) sweep for
        # such schemas, when the walk DEQUEUES any star node ``(T, '*', p)`` (bare or
        # userset; the trigger is per-TYPE and fires before the entity-node skip and
        # regardless of the star node's own check outcome), it bridges T once: for each
        # declared shape ``(T, r0)`` and each relation ``r'`` the injection reaches
        # (``{r0} plus _object_deps[(T, r0)]`` -- ``_owc_bridge_reach[T]``), it enqueues
        # (1) every interned concrete ``(T, X, r')`` (``ids_of_shape`` -- stored userset
        # subjects, TTU chain-target-interned keys, dep-interned keys) so mechanisms (a)
        # and the concrete-parent arm of (b) are seeded, and (2) the star-parent cross
        # for the triple combo owc x star-parent x TTU where NO concrete ``(T, X, r')``
        # is interned: for each object ``Q:q`` that stored ``T:*`` as a tupleset parent
        # (``member_of`` of ``(T, '*', '...')``) and each ``R`` with ``R: r' from ts``,
        # it enqueues ``(Q, q, R)``. Bridged nodes then propagate through the normal
        # confirmed-only walk, so chained shapes compose.
        #
        # **Completeness (the bridge trigger + seeds cover every wildcard route):**
        # 1. Star-injection of the subject on shape ``(T, rel)`` requires the subject's
        #    membership among the star node ``(T, '*', rel)``'s direct members (the only
        #    truth source beyond stored-at-X tuples; ``_object_ids`` adds the star node
        #    only for shapes). Every such membership route enqueues a star node of T:
        #    (i) a direct grant / subject-star sentinel -> the seed's H1 (+ the H1 star
        #    fold); (ii) a stored userset ``u`` at the star node with ``sat(u)``
        #    true -> each intermediate hop is check-true and ``member_of``-connected, so
        #    ``u`` is visited & confirmed and ``member_of[u]`` contains the star node;
        #    (iii) a star userset sentinel ``(T2, '*', p)`` -> any confirmed instance
        #    ``(T2, inst, p)`` folds ``member_of[(T2, '*', p)]`` (the H1 star fold),
        #    which contains the star node; when the instance key is uninterned under
        #    boolean mixing, the stored non-star arm interns it via dep-interning and
        #    connects it (mixing requires stored arms). The trigger is per-TYPE (any
        #    dequeued ``(T, '*', *)``, bare included), strictly wider than per-shape.
        # 2. Given the trigger, every cross-object crossing out of a star-injected
        #    concrete is seeded: a userset lift needs a stored subject ``(T, X, r')``
        #    -> in ``ids_of_shape``; a TTU crossing from a concrete parent chain-interns
        #    ``(T, X, r')`` -> in ``ids_of_shape``; a TTU crossing from a STAR parent is
        #    seeded by the explicit star-parent cross (and ``(Q, q, R)`` is dep-interned
        #    by the parent-tuple write). Chained shapes compose because bridged nodes
        #    propagate through the normal confirmed-only walk, which can dequeue further
        #    star nodes.
        # 3. Soundness is unconditional: every candidate is confirmed by ``check`` before
        #    entering ``node_ids`` or propagating, and ``n == '*'`` nodes never enter
        #    ``node_ids`` (markers carry them).
        # Provenance (moved out of the docstring, TK123 item 14): §6.4.
        s_type, s_name = subject_type, subject_name
        s_pred = _norm_pred(subject_predicate)
        result = SetLookupResult(id_stamp=self._id_stamp())
        for (t, rel) in self.ast:                          # declared (type, relation)
            if self._lookup_check(shared, s_pred, s_type, s_name, rel, t, '*'):
                result.markers.add((t, rel))
                # TK116: a marker says "every t object", but under `but not` / `and` the
                # star-object answer can hold while a concrete object is refuted -- a
                # fail-open unless the marker carries its exceptions. Every tuple-anchored
                # object key is write-time interned (X1), so the interned shape is the
                # whole candidate set (stars are never in ``ids_of_shape``); an
                # uninterned object answers as the star does.
                for oid in self.interner.ids_of_shape.get((t, rel), ()):
                    if not self._lookup_check(shared, s_pred, s_type, s_name, rel, t,
                                      self.interner.key(oid)[1]):
                        result.excluded_node_ids.add(oid)
        # Seed from the subject's memberships, addressed by SHAPE via
        # ``_reverse_neighbors_key`` so an UNINTERNED subject is seeded too (it
        # resolves its own id for H1 when live). A ghost/uninterned subject can still
        # reach concretes -- through a `[type:*]` grant (H1 star coverage), or, for a
        # userset subject `T:X#r` (concrete, ghost, OR the `*` shape itself), as a
        # from-chain identity member of every object with a stored `T`/`T:*` tupleset
        # parent whose TTU targets `r` (ttu_leaf's concrete + star identity branches;
        # H3, needing only the bare siblings interned, not the subject node). A
        # star-sibling-only / empty seed missed the from-chain star identity for
        # uninterned userset subjects on star-able tuplesets.
        queue: list[int] = self._reverse_neighbors_key(s_type, s_name, s_pred)
        # TK144: OpenFGA's implicit userset self-relation. A concrete userset subject
        # T:o#p is a member of (T, o, p) itself and of every relation on T:o that reaches
        # it, whether or not those keys were ever interned (on an empty store none is).
        # The walk below only ever visits interned ids, so the subject's OWN object is
        # decided here, relation by relation, by ``check`` (exact): a member is listed by
        # id when interned and in ``implicit_keys`` otherwise, an uninterned refusal under
        # a marker goes to ``implicit_excluded_keys``, and every confirmed key seeds the
        # walk with its reverse neighbours (uninterned keys included -- H2/H3 fire off the
        # interned siblings). Beyond this object every answer is tuple-anchored, hence
        # write-time interned (X1), and the walk confirms it with the same ``check``.
        if s_pred != '...' and s_name != '*' and (s_type, s_pred) in self.ast:
            for (t, rel) in sorted(self.ast):
                if t != s_type:
                    continue
                rid = self.interner.get(s_type, s_name, rel)
                if self._lookup_check(shared, s_pred, s_type, s_name, rel, s_type, s_name):
                    if rid is not None:
                        result.node_ids.add(rid)
                    else:
                        result.implicit_keys.add((s_type, s_name, rel))
                    queue.extend(self._reverse_neighbors_key(s_type, s_name, rel, oid=rid))
                elif rid is None and (t, rel) in result.markers:
                    result.implicit_excluded_keys.add((s_type, s_name, rel))
        if not queue:
            return result                   # reaches nothing concrete: no seed, so no
                                            # star node can be dequeued to bridge (only
                                            # markers, if any)
        visited: set[int] = set()
        bridged_types: set[str] = set()     # N17: object-wildcard types already bridged
        while queue:
            oid = queue.pop()
            if oid in visited:
                continue
            visited.add(oid)
            t, n, p = self.interner.key(oid)
            # N17 wildcard-bridge seeding: on dequeuing any star node of a type that
            # declares an object-wildcard shape, enqueue the wildcard-covered concrete
            # siblings the reverse walk cannot reach on its own (see docstring). Fires
            # before the entity-node skip and regardless of this node's check outcome
            # (a star node refuted at the intensional '*' object can still be
            # star-injected at concretes under boolean mixing).
            if n == '*' and t not in bridged_types:
                reach = self._owc_bridge_reach.get(t)
                if reach is not None:
                    bridged_types.add(t)
                    bs = self.interner.get(t, '*', '...')       # star bare tupleset node
                    star_parents = self.member_of.get(bs) if bs is not None else None
                    for r_prime in reach:
                        # (1) userset/TTU intermediates: every interned concrete
                        # (t, X, r') (.get -- never index the defaultdict).
                        for iid in self.interner.ids_of_shape.get((t, r_prime), ()):
                            if iid not in visited:
                                queue.append(iid)
                        # (2) star-parent cross: owc x star-parent x TTU where no
                        # concrete (t, X, r') is interned (unconditional -- must not
                        # depend on the '*'-object confirmation of any star sibling).
                        if star_parents is not None:
                            for pid in star_parents:
                                qt, qn, ts = self.interner.key(pid)
                                for R in self._ttu_map.get((qt, ts, r_prime), ()):
                                    rid = self.interner.get(qt, qn, R)
                                    if rid is not None and rid not in visited:
                                        queue.append(rid)
            if p == '...':
                continue                    # entity node: not a relation result
            if not self._lookup_check(shared, s_pred, s_type, s_name, p, t, n):
                continue                    # over-approximate candidate refuted (boolean, etc.)
            if n != '*':
                result.node_ids.add(oid)    # concrete result; star objects carried by markers
            for nxt in self._reverse_neighbors(oid):        # propagate only from confirmed nodes
                if nxt not in visited:
                    queue.append(nxt)
        return result

    def _lookup_sweep(self, s_pred, s_type: str, s_name: str, result: SetLookupResult) -> None:
        """Exact O(stored-tuples) candidate sweep: every interned relation key is a
        candidate, confirmed by ``check`` (sound under booleans). The write-time
        reverse-dependency interning (``_apply_add``) guarantees TTU/Computed-only
        reachable object keys have ids, so this is complete; appends concrete ids to
        ``result.node_ids`` in place.

        No longer a runtime path: since N17 ``lookup`` walks on EVERY schema (the
        object-wildcard bridge is seeded inline). This is retained as the DIFFERENTIAL
        REFERENCE for that walk -- its trivially-complete sweep is the ground truth the
        property test ``test_owc_bridge_walk_vs_sweep`` asserts the walk's covered set
        (node_ids union marker-covered) equals over random add/remove states, the
        direct net for the N17 bridge-trigger completeness claim."""
        for (t, n, p) in list(self.interner.key_of.values()):
            if p == '...' or n == '*':
                continue                    # entity nodes are not relations; stars are markers
            if self.check(s_pred, s_type, s_name, p, t, n):
                oid = self.interner.get(t, n, p)
                if oid is not None:
                    result.node_ids.add(oid)


# The backend protocol (§6.5) is exactly SetEngine's surface: add_tuple / remove_tuple /
# check / lookup / lookup_reverse, constructed from (session, store_id, schema), plus
# rebuild() for open-replay.
SetEngineBackend = SetEngine
