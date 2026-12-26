"""
``BitmapEngine``: the reads of the bitmap engine, over one ``BitmapView``.

It answers from the ``zanzibar_bm_*`` tables alone and writes nothing. Reads about a subject
(``lookup``, ``lookup_ordinals``) go to ``evaluator.py``; those about an object (``check``,
``check_many``, ``lookup_reverse``, ``expand``) to ``objects.py``. Writes, and the question
whether the view is up to date, belong to ``zanzibar.store.bitmap.BitmapStore``, which is the
door an application uses.

A read is many statements, and this class runs them in whatever session its view has. IT IS NOT
A SNAPSHOT BY ITSELF: at READ COMMITTED, beside a concurrent writer, the statements can see
different states of the database, and the answer can then be an ALLOW that was true in none of
them. ``BitmapStore`` gives every call a view in a snapshot of its own.
"""
# Provenance: TK-332. The object side: docs/tk332-finish-plan-2026-12-23.md D8. No writer and no set
# engine in here: that plan's D1 and build step 4.

from __future__ import annotations

import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.schema import TTU, Direct, RuleSet, compile_ruleset, norm_pred
from zanzibar.schema.argcheck import require_instance
from zanzibar.schema.compiler import _validate_object_wildcard_shapes, derive_schema_info
from zanzibar.schema.errors import reject_ellipsis_predicate
from zanzibar.schema.parser import _parse_schema_ast_checked
from zanzibar.schema.readcheck import (refuse_undeclared_filter, refuse_undeclared_object,
                                       refuse_undeclared_subject)
from zanzibar.schema.syntax import declared_relations
from zanzibar.schema.tuplestr import (_LOOKUP_LONG, _REVERSE_LONG, _TUPLE_LONG, require_parts,
                                      shape_filter)
from zanzibar.setengine.engine import SetLookupResult, StaleLookupIds
from .admission import Admission
from zanzibar.setengine.evaluator import Evaluator, Plan, components
from .models import VIRTUAL
from .objects import ObjectEvaluator
from .storage import BitmapView, Header, Order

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


class BitmapSchema:
    """Everything the engine takes from a schema, compiled once from ONE text: the parsed
    relations, the rules that admit a write, and the plan that answers a read. It holds no tuple
    and can be shared between threads.

    Raises what ``parse_openfga_schema`` raises. ``ruleset`` saves a second compile when the
    caller has just compiled the same text with the same shapes; it is taken on trust."""

    def __init__(self, text: str,
                 object_wildcard_shapes: frozenset[tuple[str, str]] = frozenset(), *,
                 ruleset: RuleSet | None = None):
        ast, types = _parse_schema_ast_checked(text)
        if ruleset is None:
            _validate_object_wildcard_shapes(ast, object_wildcard_shapes, types)
            info = derive_schema_info(ast, object_wildcard_shapes, declared_types=types)
            ruleset = compile_ruleset(ast, info, declared_types=types)
        self.ruleset = ruleset
        self.admission = Admission(ast, ruleset)
        self._prepare_reads(ast, types)

    def _prepare_reads(self, ast, types: frozenset[str]) -> None:
        self.ast = ast
        #: what the schema declares: the read refusals' input
        self.declared = declared_relations(self.ast, types)
        self.plan = Plan(self.ast)
        # A lookup id is ``index in keys << 32 | ordinal``. The relation keys of ``lookup``, then
        # the bare shapes that only ``lookup_reverse`` lists.
        self.keys: list[tuple[str, str]] = (sorted(self.ast)
                                            + [(t, '...') for t in sorted(self.declared.types)])
        self.numbers = {key: i for i, key in enumerate(self.keys)}
        #: results of one compiled schema are not translated by another
        self.serial = secrets.randbits(64)

    def order(self, group_by: Mapping[str, str] | None = None,
              method: str = 'BitmapSchema.order') -> dict[str, Order]:
        """How a rebuild numbers the entities of each type, for ``BitmapView.rebuild``.

        From the relations that a ``from`` of the type follows: the first one, in the order they
        are declared, that can store a parent of another type gives the groups (the project of a
        ticket), and the first one that can store a parent of the type itself gives the tree (the
        parent of a page), with the relations that decide, beside the parent, who gets down it.

        ``group_by``, ``{type: relation}``, names the relation to use instead, for both where it
        can store both; its definition needs a ``[...]`` list with more than ``type:*`` in it. An
        unknown type or relation raises ``UndeclaredTypeOrRelation``. ``method`` is the caller's
        name in a refusal. Types come after those they are grouped by."""
        chosen: dict[str, Order] = {}
        group_by = {} if group_by is None else group_by
        for t, relation in group_by.items():
            refuse_undeclared_object(self.declared, method, t, relation)
            if not self._stores(t, relation):
                raise ValueError(f'{method}() group_by: no tuple can name a subject under '
                                 f'{t}#{relation} (its definition has no [...] list with '
                                 f'something other than type:*), so it groups nothing')
        deps: dict[str, set[str]] = {t: set() for t in self.declared.types}
        for t in deps:
            followed = {leaf.tupleset_rel for key, leaves in self.plan.leaves.items()
                        for leaf in leaves if key[0] == t and isinstance(leaf, TTU)}
            group = tree = None
            for of, relation in self.ast:
                if of == t and relation in followed:
                    stored = self._stores(t, relation)
                    group = relation if group is None and stored - {t} else group
                    tree = relation if tree is None and t in stored else tree
            if t in group_by:
                group = group_by[t]
                tree = group if t in self._stores(t, group) else tree
            if group is not None:
                deps[t] = self._stores(t, group) - {t}
            if group is not None or tree is not None:
                down = [key for key, leaves in self.plan.leaves.items() if key[0] == t and any(
                    isinstance(leaf, TTU) and leaf.tupleset_rel == tree for leaf in leaves)]
                apart = {relation for key in self.plan.needed(down) if key[0] == t
                         for relation in self.plan.reads[key]} - followed
                chosen[t] = Order(group, tree, frozenset(apart))
        return {t: chosen[t] for types, _ in components(deps, sorted(deps)) for t in types
                if t in chosen}

    def _stores(self, t: str, relation: str) -> set[str]:
        """The types of the subjects that tuples of the relation can name, ``*`` aside."""
        return {r.type for leaf in self.plan.leaves[(t, relation)] if isinstance(leaf, Direct)
                for r in leaf.restrictions if not r.wildcard}


class BitmapEngine:
    """The reads of ``schema`` over ``view``. Cheap to make: one per read is fine.

    ``header`` is what ``view.header()`` returned in the snapshot the view reads in; the engine
    then trusts it for its whole life. Without it, every call reads the header itself."""

    def __init__(self, view: BitmapView, schema: BitmapSchema, header: Header | None = None):
        self.store = view
        self.session = view.session
        self.store_id = view.store_id
        self.ops = view.ops
        self.schema = schema
        self.ast = schema.ast
        self._declared = schema.declared
        self._given = header
        self.evaluator = Evaluator(view, schema.plan)
        self.objects = ObjectEvaluator(view, schema.plan)

    def _header(self) -> Header:
        if self._given is not None:
            return self._given
        header = self.store.header()
        if header is None:
            # Empty tables would answer False to everything, silently.
            raise RuntimeError(f'store {self.store_id!r} has no bitmap view (it was never built, '
                               f'the transaction that created it was rolled back, or its rows '
                               f'were deleted): build it first')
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
        ``SetEngine.check``. Reads the object's side: about one statement for each step from
        object to object (a tree of parents is one step, however deep), and it stops at the first
        grant when the relation has no ``and`` or ``but not`` under it."""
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
               ) -> BitmapLookupResult:
        """Everything the subject can reach, as a ``SetLookupResult``.

        ``object_type`` / ``relation`` keep only the objects of that type and/or relation, and
        only what those need is evaluated.

        It means what ``SetEngine.lookup``'s result means (the keys, plus every object of a
        marker's shape, minus the excluded keys) in a NORMAL FORM: ``node_ids`` never lists
        an object a marker already covers, where ``SetEngine`` may list it as well. Ids are
        this engine's own (relation number and object ordinal); translate them with
        ``result_keys`` / ``excluded_keys``, which refuse after a rebuild of the view and after
        a rollback that took back an object the result names."""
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

    def lookup_reverse(self, relation: str, object_type: str, object_name: str, *,
                       subject_type: str | None = None, subject_predicate: str | None = None
                       ) -> BitmapLookupResult:
        """Everything that has the relation on the object, as ``SetEngine.lookup_reverse``
        answers it: the subjects listed, plus every subject of a marker's shape, minus the
        excluded ones. A caller listing users must subtract those: under ``[user:*] but not
        banned`` the result is the marker ``('user', '...')`` with the banned users excluded.

        ``subject_type`` / ``subject_predicate`` keep only the subjects of that type and/or
        predicate, markers and exclusions included; ``'...'`` is a bare subject.

        The ids are this engine's own, as in ``lookup``; ``result_keys`` / ``excluded_keys``
        translate them, with the same refusals."""
        return self._reverse('lookup_reverse', relation, object_type, object_name,
                             subject_type, subject_predicate)

    def expand(self, relation: str, object_type: str, object_name: str) -> ObjectMembers:
        """``lookup_reverse`` with the names already read: portable keys, no ids. Outside a
        snapshot it raises ``StaleLookupIds`` when the view was rebuilt between the two."""
        res = self._reverse('expand', relation, object_type, object_name)
        return ObjectMembers(frozenset(self.result_keys(res)), frozenset(res.markers),
                             frozenset(self.excluded_keys(res)))

    def _reverse(self, method: str, relation: str, object_type: str, object_name: str,
                 subject_type: str | None = None, subject_predicate: str | None = None
                 ) -> BitmapLookupResult:
        require_parts(method, _REVERSE_LONG, (relation, object_type, object_name))
        wanted = shape_filter(method, subject_type, subject_predicate,
                              ('subject_type', 'subject_predicate'))
        header = self._header()
        refuse_undeclared_object(self._declared, method, object_type, relation)
        refuse_undeclared_filter(self._declared, method, 'subject_type', subject_type,
                                 'subject_predicate', subject_predicate, bare=True)
        members = self.objects.members(relation, object_type, object_name)
        return self._as_result(header, [
            (shape, part.star, () if part.star else part.ids, part.ids if part.star else ())
            for shape, part in members.items() if wanted is None or wanted(*shape)],
            (object_type, object_name))

    def _as_result(self, header: Header, parts: list[tuple[tuple[str, str], bool, Any, Any]],
                   own: tuple[str, str] | None) -> BitmapLookupResult:
        """``(shape, is it a marker, listed ordinals, excluded ordinals)`` as a result. ``own``
        names the entity that ``VIRTUAL`` stands for: no tuple mentions it, so there is no
        ordinal to translate back and it goes out by key, as ``SetEngine`` does it."""
        # The generation read BEFORE the ordinals: a rebuild in between makes the result stale,
        # where one read after them would pass new numbers off as old.
        result = BitmapLookupResult(id_stamp=(self.schema.serial, header.generation))
        top: dict[str, int] = {}
        for shape, star, listed, excluded in parts:
            if star:
                result.markers.add(shape)
            t, pred = shape
            base = self.schema.numbers[shape] << 32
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
        are stable until the view is rebuilt, or until the transaction that allocated them is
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
        (``SetEngine.result_keys``). Raises ``StaleLookupIds`` after a rebuild of the view or for
        another store object's result, and when the result names an object whose allocation
        was ROLLED BACK (its ordinal goes to another name). A plain write does not make a
        result stale: ordinals are not otherwise reused."""
        require_instance('result_keys', 'res', res, SetLookupResult,
                         what="lookup() or lookup_reverse()'s result")
        return self._translate(res, res.node_ids, 'node_ids') | set(res.implicit_keys)

    def excluded_keys(self, res: SetLookupResult) -> set[tuple[str, str, str]]:
        """The keys ``res.markers`` cover but ``check`` refuses; a caller expanding a marker
        must subtract them (``SetEngine.excluded_keys``)."""
        require_instance('excluded_keys', 'res', res, SetLookupResult,
                         what="lookup() or lookup_reverse()'s result")
        return (self._translate(res, res.excluded_node_ids, 'excluded_node_ids')
                | set(res.implicit_excluded_keys))

    def _id_stamp(self) -> tuple[int, int]:
        """The compiled schema, and the ordinal generation (anyone may rebuild)."""
        return (self.schema.serial, self._header().generation)

    def _translate(self, res: SetLookupResult, ids, field: str) -> set[tuple[str, str, str]]:
        if res.id_stamp is not None and res.id_stamp != self._id_stamp():
            raise StaleLookupIds(field, [], 'the view was rebuilt since the lookup, or the '
                                 'result came from another store object')
        for t, ordinal, nonce in getattr(res, 'anchors', ()):
            if self.store.nonces(t, [ordinal]).get(ordinal) != nonce:
                raise StaleLookupIds(field, [], 'a transaction the lookup read from was '
                                     'rolled back since')
        keys = self.schema.keys
        by_type: dict[str, set[int]] = {}
        names: dict[str, dict[int, str]] = {}
        missing = sorted(i for i in ids if not 0 <= i >> 32 < len(keys))
        if not missing:
            for i in ids:
                by_type.setdefault(keys[i >> 32][0], set()).add(i & 0xFFFFFFFF)
            names = {t: self.store.names(t, ords) for t, ords in by_type.items()}
            missing = sorted(i for i in ids
                             if i & 0xFFFFFFFF not in names[keys[i >> 32][0]])
        if missing:
            raise StaleLookupIds(field, missing, 'they name no entity in this view')
        out = set()
        for i in ids:
            t, rel = keys[i >> 32]
            out.add((t, names[t][i & 0xFFFFFFFF], rel))
        return out

    # ------------------------------------------------------------------ #

    def check_invariants(self) -> None:
        """Raise ``InvariantViolation`` (an ``AssertionError``) when the view is not that of the
        stored tuples, or not stored in its one form. See ``BitmapView.check_invariants``."""
        self.store.check_invariants()

    def check_agreement(self, sample: int = 3) -> int:
        """Audit the reads against each other, and return how many questions were asked:
        ``check``, ``lookup_reverse`` and the subject-bound evaluator behind ``lookup`` work
        differently, so they must agree. Raises ``InvariantViolation`` where they do not.

        Asked for the first and last ``sample`` objects and subjects of every type, for wildcards
        and for a name no tuple mentions, on every relation, and at everything in between that
        those answers depend on. It needs no ``RelationTuple`` row, and cannot see a tuple that is
        missing from the view: ``check_invariants`` does that. Costs an evaluation per subject."""
        self._header()
        asked, wrong = self.objects.disagreements(sample, f'absent-{secrets.token_hex(16)}')
        if wrong:
            raise InvariantViolation(f'BI3: {len(wrong)} of {asked} answers differ:\n'
                                     + '\n'.join(wrong[:20]))
        return asked
