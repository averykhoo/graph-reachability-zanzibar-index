"""
bitmapengine -- a roaring-bitmap backend that keeps its state in the database.

STATUS: unfinished, and not part of a release yet. An application uses
``zanzibar.store.bitmap.BitmapStore``, which owns the transactions, the locks, the tuple log and
the snapshots. This package is what it is made of: the view and its upkeep (``storage.py``), which
writes are accepted (``admission.py``), "what can this subject reach" (``lookup``, in
``evaluator.py``), "who can" and ``check`` (``objects.py``), and ``BitmapEngine``, which puts the
reads behind one door (``engine.py``). Each module says how, and its limits.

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
``BitmapView.apply_add`` / ``apply_remove`` put one raw tuple in or take it out, in the caller's
transaction, with the id of the log row it comes from. They return False, with nothing changed,
on a no-op, and ask no question about the schema: ``Admission`` does that, from the same tables.
``rebuild()`` makes the view again from ``RelationTuple``; with an ``Order`` per type
(``BitmapSchema.order``) it numbers the entities so that those of one group are neighbours, and
the children of neighbours too. No answer depends on the numbering. No memory of the tuples is
kept between calls, so a rollback, whole or to a savepoint, leaves nothing to repair.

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
* ``obj_many([(obj_type, relations, obj_ords), ...]) -> {(obj_type, relation, obj_ord): shapes}``:
  the same for many keys in one statement. ``ancestors(type, relations, ordinals)``: the ordinals
  above some in a tree, all levels in one statement; a hint, which can miss some.
* ``ordinal(type, name)`` (``STAR`` for ``'*'``, None if never mentioned),
  ``ordinals(type, names)``, ``ordinals_of({type: names})``, ``names(type, ordinals)`` and ``nonces(type, ordinals)`` (IN
  reads), ``mentions``,
  ``population(type)`` (``POP[T]``), ``next_ordinal(type)``.
* ``header(log_head=None) -> Header | None``: the ``BmStore`` row in one statement, and with
  it the head of a log the caller names; ``stamp()``, ``generation()``, ``fingerprint()``.

Invariants: ``check_invariants()`` (on the engine and the view) raises ``InvariantViolation``
on a BI1 violation (L0 is exactly ``RelationTuple``, both tables transposes, every group in
its canonical layout) or a BI4 violation (``mentions`` equals a recount; no ordinal without
an entity row).

Limits, stated plainly
----------------------
A write reads the whole stored bitmap of the keys it touches. Nothing in here takes a lock or a
snapshot unasked: ``BitmapEngine`` on a view in an ordinary session can mix two states beside a
concurrent writer. Ordinals never shrink until ``rebuild()``. An ordinal seen inside a
transaction that is then rolled back can go to another name. No answer is kept between reads.
SQLite and PostgreSQL.
"""
# Provenance: TK-332. Design: docs/tk332-bitmap-engine-design-2026-12-12.md (sections 4, 5.1, 7.2);
# docs/tk332-finish-plan-2026-12-23.md (D5: view format 2; D8: the object side;
# D1 to D7: the front door).

from .admission import Admission
from .engine import BitmapEngine, BitmapSchema, ObjectMembers
from .models import MAX_ORDINAL, STAR, VIRTUAL, WHOLE, BmEntity, BmObj, BmStore, BmSubj
from .objects import ObjectEvaluator
from .storage import BitmapView, Header, Order, Row, SEGMENT_THRESHOLD

__all__ = ['Admission', 'BitmapEngine', 'BitmapSchema', 'ObjectMembers', 'ObjectEvaluator',
           'BitmapView', 'Header', 'Order', 'Row', 'STAR', 'WHOLE', 'VIRTUAL', 'MAX_ORDINAL',
           'SEGMENT_THRESHOLD',
           'BmEntity', 'BmObj', 'BmStore', 'BmSubj']
