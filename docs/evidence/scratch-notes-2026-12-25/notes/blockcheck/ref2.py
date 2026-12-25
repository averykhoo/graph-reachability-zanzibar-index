import os,sys
src=open(os.path.dirname(os.path.abspath(__file__))+'/gen.py').read()
src=src.replace("if x!=y: bad('REFUSAL',(x,y)); break","""if x!=y:
            bad('REFUSAL',(x,y)); print(s); print('ops',ops)
            for w,fast in ((a,1),(b,0)):
                for k in range(1,len(ops)+1):
                    try:
                        if fast: glue.write(w.widx,w.proc,w.rs,ops[:k])
                        else:
                            wm=outbox_watermark(w.session,w.store_id)
                            for op,x_ in glue.triples(w.rs,ops[:k]): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*x_)
                            w.proc.run_cascade(wm)
                        w.session.flush(); r='ok'
                    except Exception as e: r=type(e).__name__+' '+str(e)[:300]
                    w.session.rollback(); print('proto' if fast else 'shipped','first',k,'ops:',r)
            break""")
exec(compile(src,'gen','exec'))
