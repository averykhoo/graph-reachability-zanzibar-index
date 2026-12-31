"""What the cascade is told a write changed, seen by a test: every pair that became reachable
or stopped being so, in order, with its direction and the names of its two nodes.

It is read at ``unheard.add``, where the overlay hands its flips to the cascade's memory. A
write whose index owes no cascade (a plain schema's facade, a build) feeds nothing.

The list only grows: a rollback takes nothing out of it, so a test that rolls back takes a
new mark after it. There is one list (``SEEN``), filled only while the ``changes`` fixture or
``recorded_changes`` is on: reading it otherwise fails, so no comparison is of two empties.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, NamedTuple

import pytest
from sqlalchemy import text

from zanzibar.graphindex import unheard


class Change(NamedTuple):
    action: str                      # 'ADDED' | 'REMOVED'
    subject_node_id: int
    object_node_id: int
    subject_predicate: str
    subject_type: str
    subject_name: str
    object_predicate: str
    object_type: str
    object_name: str
    store_id: str


class Changes(list):
    on = False

    def mark(self, session=None) -> int:
        """The place to read on from. With ``session``, the changes an open write call of it
        still holds are sent first, so they fall before the mark."""
        assert self.on, 'nothing records the changes: use the `changes` fixture'
        if session is not None:
            session.execute(text('select 1'))
        return len(self)

    def of(self, store_id: str, mark: int = 0) -> list[Change]:
        """Those of one store, from the place ``mark`` on."""
        assert self.on, 'nothing records the changes: use the `changes` fixture'
        return [c for c in self[mark:] if c.store_id == store_id]


SEEN = Changes()


@contextmanager
def recorded_changes() -> Iterator[Changes]:
    assert not SEEN.on
    real = unheard.add

    def add(session, store_id, flips, named, took=None) -> None:
        flips = list(flips)
        SEEN.extend(Change('ADDED' if added else 'REMOVED', s, o, *named(s), *named(o), store_id)
                    for s, o, added in flips)
        real(session, store_id, flips, named, took)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(unheard, 'add', add)
        SEEN.on = True
        try:
            yield SEEN
        finally:
            SEEN.on = False
            SEEN.clear()


@pytest.fixture
def changes() -> Iterator[Changes]:
    with recorded_changes() as seen:
        yield seen
