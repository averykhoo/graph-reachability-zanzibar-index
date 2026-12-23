"""
bitmapengine -- a roaring-bitmap backend that keeps its state in the database.

STATUS: a prototype. ``BitmapEngine`` writes, rebuilds and audits its view (``storage.py``)
and answers from it: ``lookup`` / ``lookup_ordinals`` ("what can this subject reach") with the
subject-bound evaluator (``evaluator.py``), ``check`` / ``check_many`` / ``lookup_reverse`` /
``expand`` ("who can") with the object-bound one (``objects.py``). Each module says how, and its
limits. ``check_agreement()`` audits the two against each other.

What is stored (all tables ``zanzibar_bm_*``; a view rebuildable from
``zanzibar_relation_tuple``, which stays the source of truth)
------------------------------------------------------------------------------------------
* ``BmEntity``: a uint32 ORDINAL per ``(store, type, name)``, dense per type, allocated on
  first mention and NEVER reused while the view lives (``rebuild()`` compacts), plus
  ``mentions``, the count of stored tuples that mention the entity in either position. A
  name whose mentions fall to 0 keeps its row, a GHOST. ``POP[T]`` = ordinals with
  ``mentions > 0``. A star (``'*'``) has no row; keys write it as ``STAR`` (-1).
* ``BmSubj`` (subject to objects) and ``BmObj`` (object to subjects): the two L0
  adjacency tables, exact transposes. A logical row is a key plus a roaring bitmap of
  ordinals of the OTHER side's type plus a ``star`` flag (the other side is the wildcard
  ``T:*``). Stored whole (``seg == -1``) while its no-run portable size is at most
  ``SEGMENT_THRESHOLD`` bytes, else one row per roaring container (``seg`` = ordinal >> 16);
  the layout is a function of content alone.
* ``BmStore``: format, blob encoding (portable roaring bytes, readable under either
  ``SetOps``), a random ``stamp`` replaced by every applied write, a random ``generation``
  replaced by every build of the ordinals, the ``fingerprint`` of the tuples the view was
  built from, and the ``watermark`` and stall fields for a view fed by a log. A view of
  another format is refused, never read.

Writes
------
``BitmapEngine.add_tuple`` / ``remove_tuple`` (aliases ``add`` / ``remove``) have
``SetEngine``'s signatures and refusals, because an internal ``SetEngine`` admits the
write and stages the ``RelationTuple`` row; the engine then applies the tuple to L0. The
CALLER commits. A duplicate add changes nothing, counts included; a remove of an absent
tuple raises ``AdmissionRejected``. ``BitmapView.apply_add`` / ``apply_remove`` are the
admission-free L0 writes (return False with nothing changed on a no-op).

A rollback (whole or to a savepoint) is safe: the view rolls back with the tuples, and the
next write notices by the fingerprint and replays the admission engine. Opening an engine
compares the fingerprint with ``RelationTuple`` and rebuilds a view that something else has
written past; both cost a read of every tuple.

A write or rebuild that an interrupt (``KeyboardInterrupt`` and the like) cuts off makes the
caller's commit raise ``InterruptedWrite`` until the session is rolled back.

The internal read API for the evaluator (``BitmapEngine.store``, a ``BitmapView``)
-----------------------------------------------------------------------------------
Every call returns fresh mutable sets of the engine's ``SetOps`` kind and issues Core SQL
in the caller's session; a missing key reads as an empty bitmap. ``Row`` is
``(bitmap, star)``.

* ``subj_row(obj_type, relation, subj_type, subj_pred, subj_ord) -> Row``: SINGLE ROW,
  the objects of ``obj_type`` the subject holds ``relation`` on; ``star`` = ``obj_type:*``
  is named. ``subj_ord=STAR`` is the STAR ROW of the shape (``subj_type:*``), shared by
  every subject of that shape.
* ``obj_row(obj_type, relation, obj_ord, subj_type, subj_pred) -> Row``: SINGLE ROW, the
  subjects of that shape named on one object; ``star`` = ``subj_type:*`` is named.
  ``obj_ord=STAR`` is the row of the object wildcard ``obj_type:*``.
* ``subj_rows(obj_type, relation, subj_type, subj_pred, subj_ords=None) -> {subj_ord: Row}``
  and ``obj_rows(...)`` likewise on ``obj_ord``: the RANGE / IN read. ``None`` is a range
  scan of everything stored under the relation key and shape (one index range: "the
  children of ANY parent under a tupleset"); a list is an IN read over many bound
  entities, chunked, and returns only keys that have rows.
* ``obj_shapes(obj_type, relation, obj_ord) -> {(subj_type, subj_pred): Row}``: everything
  granted on one object key (the usersets stored at a leaf are the non-``'...'`` shapes).
* ``ordinal(type, name)`` (``STAR`` for ``'*'``, None if never mentioned),
  ``ordinals(type, names)``, ``names(type, ordinals)`` and ``nonces(type, ordinals)`` (IN
  reads), ``mentions``,
  ``population(type)`` (``POP[T]``), ``next_ordinal(type)``.
* ``header(log_head=None) -> Header | None``: the ``BmStore`` row in one statement, and with
  it the head of a log the caller names; ``stamp()``, ``generation()``, ``fingerprint()``.

Invariants: ``check_invariants()`` (on the engine and the store) raises ``AssertionError``
on a BI1 violation (L0 is exactly ``RelationTuple``, both tables transposes, every group in
its canonical layout) or a BI4 violation (``mentions`` equals a recount; no ordinal without
an entity row).

Limits, stated plainly
----------------------
No lock row and no isolation handling: one writer per store, the caller's job. A write
reads the whole stored bitmap of the keys it touches. No ``TupleLog`` / ``Store``
integration (a store id a ``Store`` owns is refused, asked once per transaction: see
``BitmapEngine`` for what that leaves), no async apply, no pins.
A read runs in the caller's session and is not a snapshot: beside a concurrent writer it can
mix two states. ``BitmapView`` with ``Evaluator`` or ``ObjectEvaluator`` on the session of
``zanzibar.store.source.snapshot_read`` do not.
What a plain ``SetEngine`` writes to a store while a ``BitmapEngine`` is open on it is not
seen until ``rebuild()`` or a reopen, a revocation included, and no read notices. Admission is the set
engine's, so a writing process holds it in memory. Ordinals never shrink until
``rebuild()``. SQLite and PostgreSQL.
"""
# Provenance: TK-332. Design: docs/tk332-bitmap-engine-design-2026-12-12.md (sections 4, 5.1, 7.2);
# docs/tk332-finish-plan-2026-12-23.md (D5: view format 2; D8: the object side).

from .engine import BitmapEngine, ObjectMembers
from .models import MAX_ORDINAL, STAR, VIRTUAL, WHOLE, BmEntity, BmObj, BmStore, BmSubj
from .objects import ObjectEvaluator
from .storage import BitmapView, Header, Row, SEGMENT_THRESHOLD

__all__ = ['BitmapEngine', 'ObjectMembers', 'ObjectEvaluator', 'BitmapView', 'Header', 'Row', 'STAR', 'WHOLE', 'VIRTUAL',
           'MAX_ORDINAL', 'SEGMENT_THRESHOLD',
           'BmEntity', 'BmObj', 'BmStore', 'BmSubj']
