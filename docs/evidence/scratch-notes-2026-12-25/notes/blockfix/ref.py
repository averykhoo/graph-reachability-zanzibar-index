import os,sys
src=open(os.path.dirname(os.path.abspath(__file__))+'/gen.py').read()
src=src.replace("if x!=y: bad('REFUSAL',(x,y)); break","""if x!=y:
            bad('REFUSAL',(x,y)); print(s); print('ops',ops); q=lambda w: w.session.execute(text("select max(indirect_edge_count) from zanzibar_edge where store_id=:s"),dict(s=w.store_id)).scalar(); print('max stored after: proto',q(a),'shipped (before)',q(b))
            nm=lambda w:{(f'{p}|{t}|{n}',f'{p2}|{t2}|{n2}'):c for p,t,n,p2,t2,n2,c in w.session.execute(text("select a.predicate,a.type,a.name,b.predicate,b.type,b.name,e.indirect_edge_count from zanzibar_edge e join zanzibar_node a on a.id=e.subject_id join zanzibar_node b on b.id=e.object_id where e.store_id=:s"),dict(s=w.store_id))}
            A,B=nm(a),nm(b); print('changed',{k:(B.get(k,0),A.get(k,0)) for k in {*A,*B} if A.get(k,0)!=B.get(k,0)})
            for how2 in ('again',):
                core.MAX_PATH_COUNT=LIM; print('shipped unlimited',go(b,False),q(b),'rows equal',a.rows()==b.rows())
            break""")
exec(compile(src,'gen','exec'))
