import sys
from sqlmodel import SQLModel, Session, create_engine
import zanzibar
from zanzibar.store import rebuild_index
db, cmd = sys.argv[1], sys.argv[2]
if cmd == 'bitmap':
    from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
eng = create_engine('sqlite:///' + db); SQLModel.metadata.create_all(eng); s = Session(eng)
try:
    if cmd == 'rebuild':
        print('rebuild ok, cursor', rebuild_index(s, 'st').cursor.applied_log_id)
    else:
        build_bitmap_view(s, 'st'); b = BitmapStore(s, 'st'); b.remove_tuple('user:ann', 'granted', 'doc:d')
        print('bitmap revoke accepted beside the old graph index; bitmap check ann =', b.check('user:ann', 'viewer', 'doc:d'))
except Exception as e:
    print('RAISED', type(e).__name__, str(e)[:150])
