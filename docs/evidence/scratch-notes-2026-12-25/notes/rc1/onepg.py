"""ONE tuple removed, default bound, public path: a group of P people taken out of a group granted on N docs"""
exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/blockcheck/spill.py').read().split('bound,n,npl')[0])
PGE=create_engine(os.environ['DSN']); SQLModel.metadata.drop_all(PGE); SQLModel.metadata.create_all(PGE)
n,p=int(sys.argv[1]),int(sys.argv[2])
S=S.replace('define member: [user]','define member: [user, group#member]'); w=W.World(PGE,S,paranoia='off'); print('default cap',w.widx.idx.max_closure_fanout,'bound',seam.BOUND); 
w2=lambda ops:(glue.write(w.widx,w.proc,w.rs,ops),w.session.commit())
w2([('add',('member','group','g','e','doc',f'd{j}')) for j in range(n)]); w2([('add',W.bare(f'u{i}','member','group:team')) for i in range(p)])
one=('member','group','team','member','group','g'); w.widx.idx.max_closure_fanout=0; w2([('add',one)])
c=lambda r: w.session.execute(text("select count(*) from zanzibar_edge e join zanzibar_node a on a.id=e.subject_id join zanzibar_node b on b.id=e.object_id where a.type='user' and b.predicate=:r and b.type='doc'"),dict(r=r)).scalar()
print('before see',c('see')); w.run(('remove',one)); print('after removing ONE tuple: view',c('view'),'see',c('see'),'want 0',flush=True)
