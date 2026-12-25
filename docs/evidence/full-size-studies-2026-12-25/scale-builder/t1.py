import sys, traceback, random, collections
from cmpx import *
mode=sys.argv[1]
def one(name, *a, **k):
    try: d,st=compare(*a,**k)
    except Unsupported as e: return 'UNSUPPORTED '+str(e)
    if d:
        print('DIFF',name,st)
        for x in d: print('   ',x[0],x[1]); [print('       ',y) for y in x[2]]
        return 'DIFF'
    return 'ok '+st[4]+(' fix' if st[5].get('fixpoints') else '')+(' grp' if st[5].get('grouped_entities') else '')
if mode=='corpora':
    for n,s,o,t,g in T._CORPORA: print(n, one(n,s,o,t))
    import atlassian_scale_gen as G
    for w,f,nu,prof in (('jira',0.00002,60,'open'),('jira',0.00002,60,'scoped'),('confluence',0.00005,60,'open')):
        W_=G.make_world(w,f,n_users=nu,profile=prof); rows=list(dict.fromkeys(G.generate(W_)))
        print(w,prof,len(rows),one(w,G.schema_text(w),frozenset(),rows))
else:
    import test_hypothesis as H
    from zanzibar.schema import unparse_schema_ast as unparse_schema
    a,b=int(sys.argv[2]),int(sys.argv[3]); c=collections.Counter()
    for seed in range(a,b):
        r=random.Random(seed); ch=H._RandomChoices(r)
        owc=frozenset()
        if mode=='rand':
            ast=H._schema_ast(ch,self_ref_motif=None); text=unparse_schema(ast); pool=H._op_pool(ast)
        elif mode=='bsb':
            q=H._bool_star_bridge_draw(ch); text,owc,pool=q.schema,q.owc,q.pool
        elif mode=='sb':
            tt=r.choice(H._SB_TYPES); A=r.choice(H._SB_RELS); B_=r.choice(H._SB_RELS)
            owc=frozenset(x for x in ((tt,'parent'),(tt,A),(tt,B_)) if r.random()<.4)
            text=H._star_bridge_schema(tt,A,B_); pool=H._star_bridge_pool(tt,A,B_,owc)
        else:
            q=H._rec_schema(r.choice(('and','inner')),r.random()<.5,r.random()<.5,r.random()<.5,r.random()<.5,r.random()<.5); text,pool=q[0],q[2]
        if mode=='ring':
            nd=int(__import__('os').environ.get('ND','9')); ds=[f'd{i}' for i in range(nd)]; ring=ds[:]; r.shuffle(ring); k=r.randint(4,nd); ring=ring[:k]
            pool=[('...','doc',ring[i],'parent','doc',ring[(i+1)%k]) for i in range(k)]+[('...','doc',r.choice(ds),'parent','doc',r.choice(ds)) for _ in range(int(__import__('os').environ.get('EXTRA','3')))]
            pool+=[('...','user',u,'ok','doc',d) for u in ('u1','u2','u3') for d in ds if r.random()<.85]+[('...','user',f'u{j}','entry','doc',r.choice(ds)) for j in (1,2,3)]
            if 'parent2' in text: pool+=[('...','doc',r.choice(ds),'parent2','doc',r.choice(ds)) for _ in range(4)]
            pool=list(dict.fromkeys(pool)); r.shuffle(pool); o_=pool
        pool=list(pool); ops=r.sample(pool,min(len(pool),r.choice((6,12,25,60)))) if mode!='ring' else pool
        try: res=one((seed,text,ops) if '-v' in sys.argv else seed,text,owc,ops)
        except Exception as e:
            res=type(e).__name__+' '+str(e)[:90]
            if '-v' in sys.argv: traceback.print_exc(); print(text)
        c[res]+=1
    for k,v in c.most_common(): print(v,k)
