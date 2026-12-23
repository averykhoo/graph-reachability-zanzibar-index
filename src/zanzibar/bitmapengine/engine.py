"""
``BitmapEngine``: the third backend's front door.

Admission is DELEGATED: an internal ``SetEngine`` on the
same session and store validates every write exactly as the set engine does (identifier
checks, the schema's filters, object-wildcard gating, cycle refusal) and stages the
``RelationTuple`` row, so this engine's accept and refuse set is the set engine's by
construction, and so is the rule that the CALLER owns the transaction and commits. This
engine then applies the same tuple to the bitmap view (``BitmapView``). Consequences, plainly:
the bitmap engine is not independent in what it accepts, and any process that writes still
holds the in-memory set engine.

That in-memory engine takes its own writes back on a rollback (``setengine/write_journal.py``)
but does not see another instance's write, so every write first compares the view's
``fingerprint``, which lives in the database, with the one the admission engine was last known
to match, and replays ``RelationTuple`` when they differ. A rollback changes the fingerprint
too, so a write after one still costs a replay of the store, though the memory was right.

Reads answer from the ``zanzibar_bm_*`` tables and never ask the set engine. Those about a
subject (``lookup``, ``lookup_ordinals``) go to ``evaluator.py``; those about an object
(``check``, ``check_many``, ``lookup_reverse``, ``expand``) to ``objects.py``. A read runs in the
CALLER's session, whose uncommitted writes it sees, so IT IS NOT A SNAPSHOT: beside a concurrent
writer its statements can see different states of the database, and the answer can then be an
ALLOW that was true in none of them.
"""
# Provenance: TK-332. Admission by delegation: docs/tk332-bitmap-engine-design-2026-12-12.md, open
# call 1. The object side: docs/tk332-finish-plan-2026-12-23.md D8. Snapshot reads and the end of the
# delegation are that plan's build step 4.

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from sqlmodel import Session

from zanzibar.schema import norm_pred
from zanzibar.schema.argcheck import require_instance
from zanzibar.schema.errors import reject_ellipsis_predicate
from zanzibar.schema.readcheck import (refuse_undeclared_filter, refuse_undeclared_object,
                                       refuse_undeclared_subject)
from zanzibar.schema.tuplestr import (_LOOKUP_LONG, _REVERSE_LONG, _TUPLE_LONG, require_parts,
                                      shape_filter)
from zanzibar.setengine.engine import (SetEngine, SetLookupResult, StaleLookupIds,
                                       store_has_schema_record)
from zanzibar.setengine.setops import DEFAULT_SETOPS, SetOps, require_setops
from .evaluator import Evaluator
from .models import VIRTUAL
from .objects import ObjectEvaluator
from .storage import SEGMENT_THRESHOLD, BitmapView, Header, marked

_ORDINALS_ARGS = ('subject_predicate', 'subject_type', 'subject_name', 'object_type',
                  'relation')


@dataclass
class BitmapLookupResult(SetLookupResult):
    """A ``SetLookupResult`` plus what tells a reused ordinal from the one that was read."""
    #: Per entity type in the result: its highest ordinal here and that row's nonce. A
    #: rollback can only take back the LAST ordinals allocated, so if the highest one is
    #: still the same allocation, all of them are.
    anchors: tuple[tuple[str, int, int], ...] = field(default=(), compare=False, repr=False)


class ObjectMembers(NamedTuple):
    """What ``BitmapEngine.expand`` returns: every subject that has the relation on the object, as
    portable ``(type, name, predicate)`` keys. The three parts are those of
    ``zanzibar.ExpandResult`` and are read together: the ``keys``, plus EVERY subject of a
    ``markers`` shape ``(type, predicate)``, except the ``excluded_keys``."""
    keys: frozenset[tuple[str, str, str]]
    markers: frozenset[tuple[str, str]]
    excluded_keys: frozenset[tuple[str, str, str]]


class BitmapEngine:
    """Raw-tuple engine over per-type ordinals and roaring adjacency rows on disk.

    Constructor arguments mirror ``SetEngine`` (``set_ops`` is its ``ops``). Opening the
    engine opens the internal ``SetEngine`` (which replays every tuple into memory, for
    admission) and then the bitmap view, rebuilding the view from ``RelationTuple`` when it
    does not exist yet or was built from other tuples, and raising ``RuntimeError`` when it has
    another format. ``segment_threshold`` is a test hook (see ``BitmapView``).

    Refuses, with ``NotImplementedError``, a store id that a ``Store`` / ``TupleSource``
    owns: their writes do not maintain this view (design stage 4), so it would keep
    answering ALLOW after a revocation. The constructor asks, and so does every public
    read, write and ``rebuild()``, at most once per transaction of the session: a ``Store``
    may take the id after this engine was opened. What that leaves: once a transaction has
    asked, a claim that becomes visible later IN THE SAME transaction (committed by another
    session under READ COMMITTED, or staged on this one by ``save_schema`` alone; opening a
    ``Store`` commits, which ends the transaction) is refused only from the next transaction
    on, and until then the answers here can miss the new owner's writes, a revocation
    included.

    For the same reason a plain ``SetEngine`` must not write a store while a
    ``BitmapEngine`` is open on it, and THAT IS NOT DETECTED BY READS: after such a
    revocation ``check`` still answers ALLOW until ``rebuild()`` or a reopen. A read cannot
    notice it cheaply: ``SetEngine`` writes only the ``RelationTuple`` row, and a deleted row
    leaves no trace in the database short of reading the store's other rows (no version, no
    log; ``count(*)`` reads them all, ``max(id)`` misses the delete). ``add_tuple`` does
    notice the one case that would lose a write (see there)."""

    #: the ``SessionTransaction`` in which the store id was last seen unowned (identity only)
    _unowned_txn: object | None = None

    def __init__(self, session: Session, store_id: str, schema: str | None = None, *,
                 object_wildcard_shapes: frozenset[tuple[str, str]] = frozenset(),
                 set_ops: SetOps | None = None,
                 ruleset=None,
                 segment_threshold: int = SEGMENT_THRESHOLD):
        if set_ops is None:
            set_ops = DEFAULT_SETOPS
        require_setops(set_ops)
        # The admission engine validates every argument the two engines share, and raises
        # the same refusals for a bad store id, session, schema or shape set.
        self.set_engine = SetEngine(session, store_id, schema,
                                    object_wildcard_shapes=object_wildcard_shapes,
                                    ops=set_ops, ruleset=ruleset)
        self.session = session
        self.store_id = store_id
        self.ops = set_ops
        self.ast = self.set_engine.ast
        self.store = BitmapView(session, store_id, set_ops,
                                segment_threshold=segment_threshold)
        self._open_view()
        #: the fingerprint of the tuples the admission engine holds; None = not known
        self._admitted: str | None = self.store.fingerprint()
        self._prepare_reads(self.set_engine._declared)

    def _prepare_reads(self, declared) -> None:
        # What the schema declares (a schema fact, not an answer): the read refusals' input.
        self._declared = declared
        self.evaluator = Evaluator(self.store, self.ast)
        self.objects = ObjectEvaluator(self.store, self.evaluator.plan)
        # A lookup id is ``index in _keys << 32 | ordinal``. The relation keys of ``lookup``, then
        # the bare shapes that only ``lookup_reverse`` lists.
        self._keys: list[tuple[str, str]] = (sorted(self.ast)
                                             + [(t, '...') for t in sorted(declared.types)])
        self._numbers = {key: i for i, key in enumerate(self._keys)}
        self._serial = secrets.randbits(64)

    @marked
    def _open_view(self) -> None:
        self._refuse_store_owned()
        if self.session.new or self.session.dirty or self.session.deleted:
            # Session(autoflush=False): the replay did not see the pending tuples
            self.session.flush()
            self.set_engine.rebuild()
        self.store.open()

    def _refuse_store_owned(self) -> None:
        """Refuse if a ``Store`` / ``TupleSource`` owns the store id, asking the database at
        most once per ``SessionTransaction``: memoised on the OBJECT, as in
        ``SetEngine._probe_log_governance``, so the memo never matches a later transaction.
        Only the answer "not owned" is remembered, so a claim that is rolled back stops
        refusing. The residual is in the class docstring."""
        txn = self.session.get_transaction()
        if txn is not None and txn is self._unowned_txn:
            return
        if store_has_schema_record(self.session, self.store_id):
            raise NotImplementedError(
                f'store {self.store_id!r} is owned by a Store / TupleSource, whose writes do '
                f'not maintain the bitmap view: BitmapEngine under a Store is design stage 4 '
                f'(TK-332). Use a store id that no Store owns')
        self._unowned_txn = self.session.get_transaction()

    # ------------------------------------------------------------------ #
    # Writes (the caller commits)
    # ------------------------------------------------------------------ #

    def _sync_admission(self) -> None:
        """Before a write: make the admission engine (and a view whose creation was rolled
        back) hold what the database holds. Refuses a store id a ``Store`` has taken."""
        self._refuse_store_owned()
        now = self.store.fingerprint()
        if now is not None and now == self._admitted:
            return
        self._admitted = None
        self.store.open()
        self.set_engine.rebuild()
        self._admitted = self.store.fingerprint()

    @marked
    def add_tuple(self, subject_predicate, subject_type: str, subject_name: str,
                  relation: str, object_type: str, object_name: str) -> bool:
        """Add one raw tuple; True if added, False for the idempotent duplicate (nothing
        changes, counts included). Same refusals as ``SetEngine.add_tuple``, raised before
        any mutation. Stages the ``RelationTuple`` row and the bitmap rows; does not
        commit. Raises ``RuntimeError`` instead of False when the "duplicate" is not stored:
        a plain ``SetEngine`` removed it behind this engine, and False would lose the add."""
        self._sync_admission()
        added = self.set_engine.add_tuple(subject_predicate, subject_type, subject_name,
                                          relation, object_type, object_name)
        if not added:
            # the admission engine answers from memory: one lookup by the tuple's unique key
            if not self.store.is_stored('...' if subject_predicate is None else
                                        subject_predicate, subject_type, subject_name,
                                        relation, object_type, object_name):
                raise RuntimeError(
                    f'store {self.store_id!r} was written by something that does not maintain '
                    f'the bitmap view (a plain SetEngine?): a tuple the view holds is no '
                    f'longer stored, so answers may be stale; rebuild() it')
            return False
        self._admitted = None           # until the view has caught up
        self.session.flush()            # a unique violation surfaces here, not at the commit
        s_pred = '...' if subject_predicate is None else subject_predicate
        try:
            applied = self.store.apply_add(s_pred, subject_type, subject_name, relation,
                                           object_type, object_name)
        except OverflowError:           # refused before the view changed: take it back
            self.set_engine.remove_tuple(subject_predicate, subject_type, subject_name,
                                         relation, object_type, object_name)
            raise
        if not applied:
            raise RuntimeError('the set engine added a tuple the bitmap view already holds: '
                               'the view is out of step with RelationTuple, rebuild() it')
        self._admitted = self.store.fingerprint()
        return True

    @marked
    def remove_tuple(self, subject_predicate, subject_type: str, subject_name: str,
                     relation: str, object_type: str, object_name: str) -> None:
        """Remove one raw tuple. Raises ``AdmissionRejected`` for a tuple that is not
        stored (as ``SetEngine.remove_tuple`` does), before any mutation. Does not
        commit."""
        self._sync_admission()
        self.set_engine.remove_tuple(subject_predicate, subject_type, subject_name,
                                     relation, object_type, object_name)
        self._admitted = None           # until the view has caught up
        s_pred = '...' if subject_predicate is None else subject_predicate
        if not self.store.apply_remove(s_pred, subject_type, subject_name, relation,
                                       object_type, object_name):
            raise RuntimeError('the set engine removed a tuple the bitmap view does not '
                               'hold: the view is out of step with RelationTuple, '
                               'rebuild() it')
        self._admitted = self.store.fingerprint()

    # The names of the pinned interface; ``SetEngine``'s own names are the ``_tuple`` ones.
    add = add_tuple
    remove = remove_tuple

    @marked
    def rebuild(self) -> None:
        """Replay ``RelationTuple`` into the admission engine and rebuild the bitmap view
        (ordinals are re-allocated compactly)."""
        self._refuse_store_owned()
        self._admitted = None
        self.store.rebuild()            # flushes first
        self.set_engine.rebuild()
        self._admitted = self.store.fingerprint()

    # ------------------------------------------------------------------ #
    # Reads (served from the ``zanzibar_bm_*`` tables; the set engine is not asked)
    # ------------------------------------------------------------------ #

    def _header(self) -> Header:
        self._refuse_store_owned()
        header = self.store.header()
        if header is None:
            # Empty tables would answer False to everything, silently.
            raise RuntimeError(f'store {self.store_id!r} has no bitmap view any more (the '
                               f'transaction that created it was rolled back, or its rows '
                               f'were deleted): rebuild() it')
        return header

    def _refuse_subject(self, method: str, subject_predicate, subject_type: str,
                        subject_name: str, rest: tuple = ()) -> str:
        reject_ellipsis_predicate(subject_predicate, method, write=False)
        refuse_undeclared_subject(self._declared, method, subject_predicate, subject_type,
                                  subject_name, rest)
        return norm_pred(subject_predicate)

    def _subject(self, method: str, subject_predicate, subject_type: str,
                 subject_name: str, rest: tuple = ()) -> tuple[str, Header]:
        """The refusals every subject-bound read shares, ``SetEngine``'s included; returns the
        normalised predicate and the state of the view."""
        header = self._header()
        return self._refuse_subject(method, subject_predicate, subject_type, subject_name,
                                    rest), header

    def check(self, subject_predicate, subject_type: str, subject_name: str,
              relation: str, object_type: str, object_name: str) -> bool:
        """Is the subject related to the object? Same arguments, answers and refusals as
        ``SetEngine.check``. Reads the object's side: about one query per relation and level of
        what the answer depends on, and it stops at the first grant when the relation has no
        ``and`` or ``but not`` under it."""
        self._header()
        return self.objects.check_many([self._request((
            subject_predicate, subject_type, subject_name, relation, object_type,
            object_name))])[0]

    def check_many(self, requests) -> list[bool]:
        """``[self.check(*r) for r in requests]``, in order, each request the six parts of
        ``check``. What the objects depend on is read once for the whole batch. Every request is
        checked before any is answered, and the first bad one raises what ``check`` raises."""
        if isinstance(requests, (str, bytes, dict)) or not hasattr(requests, '__iter__'):
            raise TypeError(f'check_many() requests must be a sequence of tuples, got '
                            f'{type(requests).__name__}')
        asked = list(requests)
        for i, q in enumerate(asked):
            if not isinstance(q, (tuple, list)):
                raise TypeError(f'check_many() request {i} must be a tuple of 6 parts, got '
                                f'{type(q).__name__}')
        self._header()
        return self.objects.check_many([self._request(q) for q in asked])

    def _request(self, parts) -> tuple[str, str, str, str, str, str]:
        """A ``check`` request, refused as ``SetEngine.check`` refuses it."""
        if len(parts) != len(_TUPLE_LONG):
            raise TypeError(f'check() takes {len(_TUPLE_LONG)} arguments '
                            f'({", ".join(_TUPLE_LONG)}); got {len(parts)}')
        require_parts('check', _TUPLE_LONG, tuple(parts))
        subject_predicate, subject_type, subject_name, relation, object_type, object_name = parts
        s_pred = self._refuse_subject('check', subject_predicate, subject_type, subject_name,
                                      (relation, object_type, object_name))
        refuse_undeclared_object(self._declared, 'check', object_type, relation)
        return s_pred, subject_type, subject_name, relation, object_type, object_name

    def lookup(self, subject_predicate, subject_type: str, subject_name: str, *,
               object_type: str | None = None, relation: str | None = None
               ) -> SetLookupResult:
        """Everything the subject can reach, as a ``SetLookupResult``.

        ``object_type`` / ``relation`` keep only the objects of that type and/or relation, and
        only what those need is evaluated.

        It means what ``SetEngine.lookup``'s result means (the keys, plus every object of a
        marker's shape, minus the excluded keys) in a NORMAL FORM: ``node_ids`` never lists
        an object a marker already covers, where ``SetEngine`` may list it as well. Ids are
        this engine's own (relation number and object ordinal); translate them with
        ``result_keys`` / ``excluded_keys``, which refuse after a ``rebuild()`` and after a
        rollback that took back an object the result names."""
        require_parts('lookup', _LOOKUP_LONG, (subject_predicate, subject_type, subject_name))
        matches = shape_filter('lookup', object_type, relation, ('object_type', 'relation'))
        s_pred, header = self._subject('lookup', subject_predicate, subject_type, subject_name)
        refuse_undeclared_filter(self._declared, 'lookup', 'object_type', object_type,
                                 'relation', relation, bare=False)
        sets, virtual = self.evaluator.lookup(
            s_pred, subject_type, subject_name,
            None if matches is None else [key for key in sorted(self.ast) if matches(*key)])
        return self._as_result(header, [
            (key, bool(got.stars), got.pos, got.neg) for key, got in sets.items()],
            None if virtual is None else (virtual[0], subject_name))

    def lookup_reverse(self, relation: str, object_type: str, object_name: str
                       ) -> SetLookupResult:
        """Everything that has the relation on the object, as ``SetEngine.lookup_reverse``
        answers it: the subjects listed, plus every subject of a marker's shape, minus the
        excluded ones. A caller listing users must subtract those: under ``[user:*] but not
        banned`` the result is the marker ``('user', '...')`` with the banned users excluded.

        The ids are this engine's own, as in ``lookup``; ``result_keys`` / ``excluded_keys``
        translate them, with the same refusals."""
        return self._reverse('lookup_reverse', relation, object_type, object_name)

    def expand(self, relation: str, object_type: str, object_name: str) -> ObjectMembers:
        """``lookup_reverse`` with the names already read: portable keys, no ids. Raises
        ``StaleLookupIds`` when the view was rebuilt between the two."""
        res = self._reverse('expand', relation, object_type, object_name)
        return ObjectMembers(frozenset(self.result_keys(res)), frozenset(res.markers),
                             frozenset(self.excluded_keys(res)))

    def _reverse(self, method: str, relation: str, object_type: str, object_name: str
                 ) -> SetLookupResult:
        require_parts(method, _REVERSE_LONG, (relation, object_type, object_name))
        header = self._header()
        refuse_undeclared_object(self._declared, method, object_type, relation)
        members = self.objects.members(relation, object_type, object_name)
        return self._as_result(header, [
            (shape, part.star, () if part.star else part.ids, part.ids if part.star else ())
            for shape, part in members.items()],
            (object_type, object_name))

    def _as_result(self, header: Header, parts: list[tuple[tuple[str, str], bool, Any, Any]],
                   own: tuple[str, str] | None) -> BitmapLookupResult:
        """``(shape, is it a marker, listed ordinals, excluded ordinals)`` as a result. ``own``
        names the entity that ``VIRTUAL`` stands for: no tuple mentions it, so there is no
        ordinal to translate back and it goes out by key, as ``SetEngine`` does it."""
        # The generation read BEFORE the ordinals: a rebuild in between makes the result stale,
        # where one read after them would pass new numbers off as old.
        result = BitmapLookupResult(id_stamp=(self._serial, header.generation))
        top: dict[str, int] = {}
        for shape, star, listed, excluded in parts:
            if star:
                result.markers.add(shape)
            t, pred = shape
            base = self._numbers[shape] << 32
            for ordinals, ids, keys in (
                    (listed, result.node_ids, result.implicit_keys),
                    (excluded, result.excluded_node_ids, result.implicit_excluded_keys)):
                for i in ordinals:
                    if i == VIRTUAL:
                        assert own is not None and own[0] == t
                        keys.add((t, own[1], pred))
                    else:
                        ids.add(base | i)
                        top[t] = max(top.get(t, 0), i)
        # -1 (no nonce): the row went during this read, so the result is stale from the start
        result.anchors = tuple((t, o, self.store.nonces(t, [o]).get(o, -1))
                               for t, o in sorted(top.items()))
        return result

    def lookup_ordinals(self, subject_predicate, subject_type: str, subject_name: str,
                        object_type: str, relation: str):
        """The bitmap (of this engine's ``SetOps`` kind) of the ordinals of every
        TUPLE-MENTIONED object of ``object_type`` the subject has ``relation`` on; subject
        arguments and refusals as in ``check``. An object wildcard is expanded over the
        mentioned objects, exclusions applied. An object no tuple mentions is never in it,
        a userset subject's own object included. ``store.names`` gives the names; ordinals
        are stable until ``rebuild()``, or until the transaction that allocated them is
        rolled back (raw ordinals carry nothing that could refuse then)."""
        require_parts('lookup_ordinals', _ORDINALS_ARGS, (
            subject_predicate, subject_type, subject_name, object_type, relation))
        s_pred, _ = self._subject('lookup_ordinals', subject_predicate, subject_type,
                                  subject_name)
        refuse_undeclared_object(self._declared, 'lookup_ordinals', object_type, relation)
        return self.evaluator.lookup_ordinals(s_pred, subject_type, subject_name,
                                              object_type, relation)

    def result_keys(self, res: SetLookupResult) -> set[tuple[str, str, str]]:
        """The ``(type, name, predicate)`` keys of ``res.node_ids``, implicit keys included: the
        predicate is the relation held (``lookup``) or the subject's own (``lookup_reverse``)
        (``SetEngine.result_keys``). Raises ``StaleLookupIds`` after a ``rebuild()`` or for
        another instance's result, and when the result names an object whose allocation
        was ROLLED BACK (its ordinal goes to another name). A plain write does not make a
        result stale: ordinals are not otherwise reused."""
        require_instance('BitmapEngine.result_keys', 'res', res, SetLookupResult,
                         what="lookup() or lookup_reverse()'s result")
        return self._translate(res, res.node_ids, 'node_ids') | set(res.implicit_keys)

    def excluded_keys(self, res: SetLookupResult) -> set[tuple[str, str, str]]:
        """The keys ``res.markers`` cover but ``check`` refuses; a caller expanding a marker
        must subtract them (``SetEngine.excluded_keys``)."""
        require_instance('BitmapEngine.excluded_keys', 'res', res, SetLookupResult,
                         what="lookup() or lookup_reverse()'s result")
        return (self._translate(res, res.excluded_node_ids, 'excluded_node_ids')
                | set(res.implicit_excluded_keys))

    def _id_stamp(self) -> tuple[int, int]:
        """This instance, and the ordinal generation (another instance may rebuild)."""
        return (self._serial, self.store.generation() or 0)

    def _translate(self, res: SetLookupResult, ids, field: str) -> set[tuple[str, str, str]]:
        self._refuse_store_owned()
        if res.id_stamp is not None and res.id_stamp != self._id_stamp():
            raise StaleLookupIds(field, [], 'the view was rebuilt since the lookup, or the '
                                 'result came from another engine instance')
        for t, ordinal, nonce in getattr(res, 'anchors', ()):
            if self.store.nonces(t, [ordinal]).get(ordinal) != nonce:
                raise StaleLookupIds(field, [], 'a transaction the lookup read from was '
                                     'rolled back since')
        by_type: dict[str, set[int]] = {}
        names: dict[str, dict[int, str]] = {}
        missing = sorted(i for i in ids if not 0 <= i >> 32 < len(self._keys))
        if not missing:
            for i in ids:
                by_type.setdefault(self._keys[i >> 32][0], set()).add(i & 0xFFFFFFFF)
            names = {t: self.store.names(t, ords) for t, ords in by_type.items()}
            missing = sorted(i for i in ids
                             if i & 0xFFFFFFFF not in names[self._keys[i >> 32][0]])
        if missing:
            raise StaleLookupIds(field, missing, 'they name no entity in this view')
        out = set()
        for i in ids:
            t, rel = self._keys[i >> 32]
            out.add((t, names[t][i & 0xFFFFFFFF], rel))
        return out

    # ------------------------------------------------------------------ #

    def check_invariants(self) -> None:
        """Raise ``AssertionError`` on a BI1 or BI4 violation (design 7.2)."""
        self._refuse_store_owned()
        self.session.flush()
        self.store.check_invariants()

    def check_agreement(self, sample: int = 3) -> int:
        """Audit the reads against each other, and return how many questions were asked:
        ``check``, ``lookup_reverse`` and the subject-bound evaluator behind ``lookup`` work
        differently, so they must agree. Raises ``AssertionError`` where they do not.

        Asked for the first and last ``sample`` objects and subjects of every type, for wildcards
        and for a name no tuple mentions, on every relation, and at everything in between that
        those answers depend on. It needs no ``RelationTuple`` row, and cannot see a tuple that is
        missing from the view: ``check_invariants`` does that. Costs an evaluation per subject."""
        self._header()
        asked, wrong = self.objects.disagreements(sample, f'absent-{secrets.token_hex(16)}')
        if wrong:
            raise AssertionError(f'BI3: {len(wrong)} of {asked} answers differ:\n'
                                 + '\n'.join(wrong[:20]))
        return asked
