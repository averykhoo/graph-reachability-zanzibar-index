"""The changes the delta processor's cascade has not heard yet, held in memory.

For each store a session's transaction writes to: which objects changed, and for which
subjects, under their names. A write adds to it (``Overlay._feed``), the cascade takes
everything out (``drain``), and the end of the root transaction drops it. The cascade does
not read the outbox.

The invariant: a change may be heard twice, or after a rollback undid it (the cascade then
only looks again), and is never lost. So a rolled back savepoint keeps what was written in
it, and gets back what a cascade took out in it. It follows the transactions of the
``Session``, with the bound of ``cascade_mark``: a cascade on another ``Session`` than the
writer's, or a savepoint of the raw ``Connection``, is not seen.
"""
# TK-404 (plan sections 2.2 to 2.4).

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import NamedTuple

from pyroaring import BitMap
from sqlalchemy import event
from sqlmodel import Session

_SETS = 'zanzibar_unheard'                  # ``session.info`` key: {store id: Unheard}
_KEPT = 'zanzibar_unheard_kept'             # ``session.info`` key: [(txn, store id, objects)]
_DRAINS = 'zanzibar_unheard_drains'         # ``session.info`` key: ``drained``
_LISTENS = 'zanzibar_unheard_listens'       # ``session.info`` key: listeners installed

Subject = tuple[int, str, str, str]         # (node id, predicate, type, name)
ObjectKey = tuple[str, str, str]            # (type, name, predicate): a node id can be reused


class Heard(NamedTuple):
    """One subject whose reach of one object changed, as ``_map_deltas_to_keys`` reads it."""
    subject_node_id: int
    subject_predicate: str
    subject_type: str
    subject_name: str
    object_predicate: str
    object_type: str
    object_name: str


class Unheard:
    """One store's changes in one transaction."""
    __slots__ = ('numbers', 'subjects', 'objects')

    def __init__(self) -> None:
        self.numbers: dict[Subject, int] = {}       # the place of each in ``subjects``
        self.subjects: list[Subject] = []
        self.objects: dict[ObjectKey, BitMap] = {}

    def add(self, flips: Iterable[tuple[int, int, bool]],
            named: Callable[[int], tuple[str, str, str]]) -> None:
        """``(subject id, object id, added)`` of pairs that flipped; ``named``: the
        ``(predicate, type, name)`` of a node id as it is now."""
        numbers: dict[int, int] = {}                # by node id, good for this call only
        sets: dict[int, BitMap] = {}
        for s, o, _added in flips:
            number = numbers.get(s)
            if number is None:
                subject = (s, *named(s))
                number = self.numbers.get(subject)
                if number is None:
                    number = self.numbers[subject] = len(self.subjects)
                    self.subjects.append(subject)
                numbers[s] = number
            members = sets.get(o)
            if members is None:
                predicate, o_type, name = named(o)
                key = (o_type, name, predicate)
                members = self.objects.get(key)
                if members is None:
                    members = self.objects[key] = BitMap()
                sets[o] = members
            members.add(number)

    def chunks(self, objects: dict[ObjectKey, BitMap], size: int) -> Iterator[list[Heard]]:
        """``objects``, emptied as it is read, at most ``size`` rows at a time."""
        subjects, chunk = self.subjects, []
        for key in list(objects):
            o_type, name, predicate = key
            for number in objects.pop(key):
                chunk.append(Heard(*subjects[number], predicate, o_type, name))
                if len(chunk) == size:
                    yield chunk
                    chunk = []
        if chunk:
            yield chunk


def add(session: Session, store_id: str, flips: Iterable[tuple[int, int, bool]],
        named: Callable[[int], tuple[str, str, str]]) -> None:
    """Note these flips as not heard."""
    if _LISTENS not in session.info:
        event.listen(session, 'after_soft_rollback', _after_soft_rollback)
        event.listen(session, 'after_transaction_end', _after_transaction_end)
        session.info[_LISTENS] = True
    sets = session.info.setdefault(_SETS, {})
    have = sets.get(store_id)
    if have is None:
        have = sets[store_id] = Unheard()
    have.add(flips, named)


def drain(session: Session, store_id: str, size: int) -> Iterator[list[Heard]]:
    """Take out everything not heard yet. This call fixes what that is: what is added while
    the result is read belongs to the next call."""
    have = session.info.get(_SETS, {}).get(store_id)
    if have is None or not have.objects:
        return iter(())
    objects, have.objects = have.objects, {}
    session.info[_DRAINS] = drained(session) + 1
    savepoint = session.get_nested_transaction()
    if savepoint is not None:                   # a rollback of it must give them back
        session.info.setdefault(_KEPT, []).append((savepoint, store_id, objects))
        objects = dict(objects)
    return have.chunks(objects, size)


def drained(session: Session) -> int:
    """Goes up with every ``drain`` that takes something out: a caller that fails after one
    cannot run again."""
    return session.info.get(_DRAINS, 0)


def waiting(session: Session, store_id: str) -> Iterator[Heard]:
    """What the next ``drain`` would give, left where it is (tests)."""
    have = session.info.get(_SETS, {}).get(store_id)
    if have is not None:
        for chunk in have.chunks(dict(have.objects), 1000):
            yield from chunk


def _after_soft_rollback(session: Session, previous_transaction) -> None:
    kept = session.info.get(_KEPT)
    if not kept:
        return
    still = []
    for savepoint, store_id, objects in kept:
        txn = savepoint
        while txn is not None and txn is not previous_transaction:
            txn = txn.parent
        if txn is None:
            still.append((savepoint, store_id, objects))
            continue
        back = session.info[_SETS][store_id].objects
        for key, members in objects.items():
            if key in back:
                back[key] |= members
            else:
                back[key] = members
    session.info[_KEPT] = still


def _after_transaction_end(session: Session, transaction) -> None:
    if transaction.parent is None:              # the root: commit, rollback or close
        session.info.pop(_SETS, None)
        session.info.pop(_KEPT, None)
