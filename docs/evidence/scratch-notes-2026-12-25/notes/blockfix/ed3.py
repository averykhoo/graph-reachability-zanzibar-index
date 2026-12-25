import os; os.chdir(os.environ['F'])
def sub(f,a,b):
    s=open(f).read(); assert s.count(a)==1,(f,a[:60],s.count(a)); open(f,'w').write(s.replace(a,b))
sub('fuzz.py','each write ONE call).','sent the way ROUTE says: routes.py, default ``mix``).')
sub('fuzz.py','import seam, glue\n','import seam, glue, routes\n')
sub('fuzz.py','''            glue.write(a.widx, a.proc, a.rs, ops); a.session.commit(); ok = True''','''            how = routes.pick(os.environ.get('ROUTE', 'mix'), f'{seed} {step}'); C['route ' + how] += 1; routes.send(a, ops, how); a.session.commit(); ok = True''')
sub('fuzz.py','''            try: b.run(*ops); ok2 = True
            except AdmissionRejected: ok2 = False''','''            try: routes.send(b, ops, how); b.session.commit(); b.stored = now; ok2 = True
            except AdmissionRejected: b.session.rollback(); b.proc._bumped.clear(); ok2 = False''')
sub('fuzz2.py','FBOUND forces one).','FBOUND forces one), each write sent by one of the routes of routes.py (ROUTE).')
sub('fuzz2.py','import seam, glue; glue.install()','import seam, glue, routes; glue.install()')
sub('fuzz2.py','''        def ship(w,o):
            wm=W.outbox_watermark(w.session,w.store_id)
            for op,x in glue.triples(w.rs,o): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*x)
            w.proc.run_cascade(wm)
        x=run(a,lambda w,o: glue.write(w.widx,w.proc,w.rs,o)); y=run(b,ship) if b else x;''','''        how=routes.pick(os.environ.get('ROUTE','mix'),f'{seed} {step}'); C['route '+how]+=1; send=lambda w,o: routes.send(w,o,how)
        x=run(a,send); y=run(b,send) if b else x;''')
