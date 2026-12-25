"""N new people banned on N different docs in one write (N over one statement's 900), then undone; answers read from the tables"""
import sys; n=int(sys.argv[1]); sys.argv=['x','0','0']
from g2 import *
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define a: [user, user:*, group#member]\n    define no: [user]\n    define view: a but not no\n    define see: view and a\n'
DSN=KEEP('DSN')
for star in (0,1):
    for bound in (50000,700):
        e=create_engine(DSN) if DSN else W._memory_engine(None)
        if DSN: SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
        w=W.World(e,S,paranoia='off'); seam.BOUND=50000; k=n if not star else 0; go=lambda ops,how='pub': (send(w,ops,how,random.Random(1)),w.session.commit())
        P=[('user',f'u{i}') for i in range(n)]+[('user','ghost')]; keys=[('doc',r,f'd{i}') for r in ('view','see') for i in range(n)]
        go([('add',('...','user','*','a','doc',f'd{i}') if star else ('member','group','g','a','doc',f'd{i}')) for i in range(n)]); go([('add',('...','user',f'u{i}','member','group','g')) for i in range(3)])
        r0=w.rows(); seam.BOUND=bound; bans=[('...','user',f'u{i}','no','doc',f'd{(i*7+3)%n}') for i in range(n)]
        def bad(on):
            got=table(w,keys,P); b=0
            for (t,r,d) in keys:
                want=set(P) if star else set(P[:3]); 
                if on: want=want-{('user',x[2]) for x in on.get(d,())}
                b+=len(got[t,r,d]^want)
            return b
        by={}
        for x in bans: by.setdefault(x[5],[]).append(x)
        s0=seam.STAT['ex']; go([('add',x) for x in bans],'one'); s1=seam.STAT['ex']; b1=bad(by); go([('remove',x) for x in reversed(bans)],'one'); print('star' if star else 'group','bound',bound,'n',n,'wrong with bans',b1,'statements',s1-s0,seam.STAT['ex']-s1,'wrong after undo',bad(0),'rows as before',w.rows()==r0,flush=True); w.close()
