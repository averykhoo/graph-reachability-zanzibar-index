"""``LocalBitmap``: the bitmap engine's reads with a writer that stays in the CALLER's transaction.

``BitmapStore`` commits every write and reads in snapshots of its own. The tests of the layers
below it need a rollback, a savepoint or a foreign writer in the middle, so this puts the product's
own parts together without the log: ``Admission``, one ``RelationTuple`` row,
``BitmapView.apply_add`` / ``apply_remove``. It decides nothing itself. What ``BitmapStore`` adds is
tested in ``test_bitmap_store.py``.
"""
from sqlalchemy import delete

from zanzibar._interrupt import run_marked
from zanzibar.bitmapengine import SEGMENT_THRESHOLD, BitmapEngine, BitmapSchema, BitmapView
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import DEFAULT_SETOPS

_PARTS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type',
          'object_name')


class LocalBitmap(BitmapEngine):
    """Opens the view of ``store_id``, and builds it from the stored tuples when there is none."""

    def __init__(self, session, store_id, schema, *, object_wildcard_shapes=frozenset(),
                 set_ops=None, segment_threshold=SEGMENT_THRESHOLD):
        if not isinstance(schema, BitmapSchema):
            schema = BitmapSchema(schema, object_wildcard_shapes)
        super().__init__(BitmapView(session, store_id, set_ops or DEFAULT_SETOPS,
                                    segment_threshold=segment_threshold), schema)
        if self.store.header() is None:
            self.store.rebuild()

    def add(self, *raw):
        """True when the tuple was stored, False when it was there already."""
        if not self.schema.admission.admit_add(self.store, *raw):
            return False
        return run_marked(self.session, 'LocalBitmap.add', self._put, (True, raw), {})

    def remove(self, *raw):
        self.schema.admission.admit_remove(self.store, *raw)
        run_marked(self.session, 'LocalBitmap.remove', self._put, (False, raw), {})

    add_tuple, remove_tuple = add, remove

    def _put(self, add, raw):
        row = dict(zip(_PARTS, raw, strict=True), store_id=self.store_id)
        if add:
            self.session.add(RelationTuple(**row))
            self.session.flush()
            assert self.store.apply_add(*raw)
        else:
            t = RelationTuple.__table__
            gone = self.session.execute(delete(t).where(*(t.c[k] == v for k, v in row.items())))
            assert gone.rowcount == 1
            assert self.store.apply_remove(*raw)
        return True

    def rebuild(self):
        self.store.rebuild()


def unchecked(session, store_id, ops, ast):
    """The reads for a schema the compiler refuses; there is no admission, so nothing can be
    written through it."""
    schema = BitmapSchema.__new__(BitmapSchema)
    schema._prepare_reads(ast, frozenset(t for t, _rel in ast) | {'user'})
    return LocalBitmap(session, store_id, schema, set_ops=ops)
