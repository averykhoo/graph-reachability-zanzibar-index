"""
``ObjectView``: the set engine's tuples in memory, by object, for "what can X see".

The engine's own maps key a tuple's object side by ``(object, relation)`` node, so the
objects a subject holds under one relation are not a set of OBJECTS there, and no set
operation can join two relations. This view numbers the objects of each type and keeps,
for every ``(object type, relation, subject type, subject predicate)`` and subject, the
bitmap of objects: what ``evaluator.py`` reads (``evaluator.SubjectView``).

Invariant: it holds exactly the stored tuples. ``SetEngine`` builds it at the first lookup
and from then on tells it of every added and removed tuple; a removal it cannot find
raises, so the engine drops its state instead of answering from a stale bit. An entity no
tuple mentions has no number (it is freed and reused): no number outlives one read.
"""
# Provenance: TK-361; why lazy: docs/tk358-set-lookup-2026-12-26.md.

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .evaluator import STAR, VIRTUAL, Row
from .setops import SetOps

# (object type, relation, subject type, subject predicate)
Family = tuple[str, str, str, str]


class _Entities:
    """The numbered entities of one type. ``count``: the tuples that mention each."""
    __slots__ = ('number', 'names', 'count', 'free', 'live')

    def __init__(self, ops: SetOps) -> None:
        self.number: dict[str, int] = {}
        self.names: list[str | None] = []
        self.count: list[int] = []
        self.free: list[int] = []
        self.live = ops.new()

    def mention(self, name: str) -> int:
        i = self.number.get(name)
        if i is None:
            if self.free:
                i = self.free.pop()
                self.names[i] = name
            else:
                i = len(self.names)
                self.names.append(name)
                self.count.append(0)
            self.number[name] = i
            self.live.add(i)
        self.count[i] += 1
        return i

    def unmention(self, name: str) -> None:
        i = self.number[name]
        self.count[i] -= 1
        if not self.count[i]:
            del self.number[name]
            self.names[i] = None
            self.live.discard(i)
            self.free.append(i)


class ObjectView:
    """Rows of ONE engine. Not thread safe, as its engine is not."""
    in_memory = True

    def __init__(self, ops: SetOps) -> None:
        self.ops = ops
        self._types: dict[str, _Entities] = {}
        # family -> subject number (STAR for the ``T:*`` subject) -> its objects: one object
        # as a bare int (most rows of a large store), two or more as a set
        self._rows: dict[Family, dict[int, Any]] = {}
        # family -> the subjects that hold it on the object ``T:*``
        self._stars: dict[Family, set[int]] = {}

    def _of(self, entity_type: str) -> _Entities:
        got = self._types.get(entity_type)
        if got is None:
            got = self._types[entity_type] = _Entities(self.ops)
        return got

    # -- writes ----------------------------------------------------------- #

    def add(self, s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
            o_name: str) -> None:
        """One stored tuple. The caller adds each tuple once."""
        s = STAR if s_name == '*' else self._of(s_type).mention(s_name)
        family = (o_type, relation, s_type, s_pred)
        if o_name == '*':
            self._stars.setdefault(family, set()).add(s)
            return
        o = self._of(o_type).mention(o_name)
        rows = self._rows.get(family)
        if rows is None:
            rows = self._rows[family] = {}
        have = rows.get(s)
        if have is None:
            rows[s] = o
        elif type(have) is int:
            rows[s] = self.ops.new((have, o))
        else:
            have.add(o)

    def remove(self, s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
               o_name: str) -> None:
        """Take one stored tuple out; ``KeyError`` if the view does not hold it."""
        s = STAR if s_name == '*' else self._of(s_type).number[s_name]
        family = (o_type, relation, s_type, s_pred)
        if o_name == '*':
            stars = self._stars[family]
            stars.remove(s)
            if not stars:
                del self._stars[family]
        else:
            o = self._of(o_type).number[o_name]
            rows = self._rows[family]
            have = rows[s]
            if type(have) is int:
                if have != o:
                    raise KeyError((family, s, o))
                del rows[s]
                if not rows:
                    del self._rows[family]
            else:
                if o not in have:
                    raise KeyError((family, s, o))
                have.discard(o)
                if len(have) == 1:
                    rows[s] = next(iter(have))
            self._of(o_type).unmention(o_name)
        if s != STAR:
            self._of(s_type).unmention(s_name)

    # -- reads (``evaluator.SubjectView``) --------------------------------- #

    def ordinal(self, entity_type: str, name: str) -> int | None:
        if name == '*':
            return STAR
        got = self._types.get(entity_type)
        return None if got is None else got.number.get(name)

    def mentions(self, entity_type: str, name: str) -> int:
        got = self._types.get(entity_type)
        i = None if got is None else got.number.get(name)
        return 0 if i is None else got.count[i]  # type: ignore[union-attr]

    def population(self, entity_type: str):
        got = self._types.get(entity_type)
        return self.ops.new() if got is None else self.ops.new(got.live)

    def next_ordinal(self, entity_type: str) -> int:
        got = self._types.get(entity_type)
        return 0 if got is None else len(got.names)

    def subj_rows(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                  subj_ords: Iterable[int] | None = None) -> dict[int, Row]:
        family = (obj_type, relation, subj_type, subj_pred)
        rows = self._rows.get(family, {})
        stars = self._stars.get(family, set())
        wanted = rows.keys() | stars if subj_ords is None else subj_ords
        out: dict[int, Row] = {}
        for s in wanted:
            have = rows.get(s)
            star = s in stars
            if have is None:
                if star:
                    out[s] = Row(self.ops.new(), True)
            else:
                out[s] = Row(self.ops.new((have,) if type(have) is int else have), star)
        return out

    def subj_union(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                   subj_ords: Any) -> Row:
        """``subj_ords`` is a set of this view's ``SetOps`` kind: stored subjects only
        count, so the smaller of it and the family is walked. ``STAR`` is never in it."""
        family = (obj_type, relation, subj_type, subj_pred)
        acc = self.ops.new()
        rows = self._rows.get(family)
        if rows is not None:
            if len(rows) < len(subj_ords):
                found = (have for s, have in rows.items() if s != STAR and s in subj_ords)
            else:
                found = (have for have in map(rows.get, subj_ords) if have is not None)
            single = []
            for have in found:
                if type(have) is int:
                    single.append(have)
                else:
                    self.ops.update(acc, have)
            self.ops.update(acc, single)
        stars: set[int] = self._stars.get(family, set())
        return Row(acc, bool(stars) and any(s in stars for s in subj_ords))

    # -- names ------------------------------------------------------------- #

    def names_of(self, entity_type: str, ordinals: Any, own: str) -> list[str]:
        """The names of ``ordinals`` (a set); ``own`` is the name ``VIRTUAL`` stands for."""
        got = self._types.get(entity_type)
        names = [] if got is None else got.names
        if VIRTUAL in ordinals:
            return [names[i] for i in ordinals if i != VIRTUAL] + [own]
        return [names[i] for i in ordinals]

    def contents(self) -> tuple[dict, dict]:
        """Everything it holds, by name, for comparing two views (tests): the mention count of
        each entity, and per ``(family, subject name)`` its objects (``'*'`` for ``T:*``)."""
        mentions = {(t, n): e.count[i] for t, e in self._types.items()
                    for n, i in e.number.items()}

        def name(t: str, i: int) -> str:
            got = '*' if i == STAR else self._types[t].names[i]
            assert got is not None, f'a row names the freed number {i} of {t!r}'
            return got
        rows: dict[tuple[Family, str], list[str]] = {}
        for family, by_subject in self._rows.items():
            for s, have in by_subject.items():
                objects = (have,) if type(have) is int else have
                rows[family, name(family[2], s)] = sorted(name(family[0], o) for o in objects)
        for family, subjects in self._stars.items():
            for s in subjects:
                rows.setdefault((family, name(family[2], s)), []).insert(0, '*')
        for t, e in self._types.items():
            assert set(e.live) == set(e.number.values()), f'the population of {t!r} is stale'
        return mentions, rows
