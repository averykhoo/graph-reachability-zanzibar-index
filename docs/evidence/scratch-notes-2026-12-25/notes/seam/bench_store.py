"""The nine writes sent the way ``Store`` sends them: ``advance_index`` over log rows, one commit. Same arguments as bench.py."""
import os, sys
E='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path.insert(0,E); sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
import bench
from types import SimpleNamespace as NS
from contextlib import nullcontext
from zanzibar.store import apply as A
from zanzibar.graphindex.outbox import outbox_watermark
def write(self, ops):
    w=self.writer; widx=w.be; idx=widx.idx
    rows=[NS(id=i,op='ADD' if o=='add' else 'REMOVE',subject_predicate=x[0],subject_type=x[1],subject_name=x[2],relation=x[3],object_type=x[4],object_name=x[5]) for i,(o,x) in enumerate(ops)]
    idx._lock_store()
    if hasattr(A,'_routed'):
        with idx._write_call() as m:
            wm=m.watermark(); routed=[A._routed(r,w.ruleset) for r in rows]
            widx._prepare_tuples(m,[(r.op=='ADD',s,o) for r,e in zip(rows,routed) for s,o in e])
            for r,e in zip(rows,routed): A._apply_row(r,e,widx)
            w.proc.run_cascade(wm)
    else:
        with idx._node_cache_scope():
            wm=outbox_watermark(self.sess,idx.store_id)
            for r in rows: A._apply_row(r,widx,w.ruleset)
            w.proc.run_cascade(wm)
    self.sess.commit(); self.count+=1
bench.World.write=write
bench.main()
