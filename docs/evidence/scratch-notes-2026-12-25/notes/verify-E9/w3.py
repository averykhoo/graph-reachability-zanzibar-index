# deferred: tuple and log committed, view left behind; the next read or write catches up
import sys, zanzibar.store.bitmap as sb, runpy, os
S=sb.BitmapStore; o=S._write; ap=S._apply; st={'w':False}
def w(self,op,*raw):
    s=self.session
    sb.lock_source(s,self.store_id); view,h=self._lock_view(s); self._apply_log(view,h.watermark)
    if op=='REMOVE': self._schema.admission.admit_remove(view,*raw)
    elif not self._schema.admission.admit_add(view,*raw): sb.commit_owned(s); return h.watermark
    t=self._store_tuple(op,*raw); s.commit(); return t
S._write=w
sys.argv=['x','none',*sys.argv[1:]]
runpy.run_path(os.environ['N']+'/sab.py',run_name='__main__')
