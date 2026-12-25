"""The same builder writing the SHIPPED tables as plain rows, bounded memory; then the shipped invariant checker reads them."""
import sys, os, json, time, resource
from cmpx import *; from sinks import Collect
import atlassian_scale_gen as G
from zanzibar.graphindex.invariants import check_invariants
class Rows:
    def __init__(self, write, n=20000): self.w=write; self.n=n; self.e=[]; self.r=[]; self.f=[]; self.rcin={}; self.dout={}; self.pairs=0
    def node_in(self,o,rc): self.rcin[o]=self.rcin.get(o,0)+rc
    def _fl(self): self.w('zanzibar_edge',self.e); self.pairs+=len(self.e); self.e=[]
    def edges(self,o,pl,d):
        if len(pl)==1: self.e+=[('i',s,o,d.get(s,0),1,False) for s in pl[0]]
        else:
            c={}
            for i,p in enumerate(pl):
                for s in p: c[s]=c.get(s,0)+(1<<i)
            self.e+=[('i',s,o,d.get(s,0),k,False) for s,k in c.items()]
        if len(self.e)>=self.n: self._fl()
    def derived(self,o,S):
        self.e+=[('i',s,o,1,1,True) for s in S]; g=self.dout
        for s in S: g[s]=g.get(s,0)+1
        self.rcin[o]=self.rcin.get(o,0)+len(S)
        if len(self.e)>=self.n: self._fl()
    def residue(self,o,rel,w,neg,upos):
        self.r.append(('i',o,rel,json.dumps(sorted([self.b.wkey[x][1],self.b.wkey[x][0]] for x in w)),json.dumps(list(neg)),json.dumps(list(upos)),1))
        self.f+=[('i',x,o) for x in neg|upos]
        if len(self.r)>=self.n: self._fr()
    def _fr(self): self.w('zanzibar_residue',self.r); self.w('zanzibar_residue_ref',self.f); self.r=[]; self.f=[]
    def finish(self,b):
        self._fl(); self._fr(); buf=[]; g=self.rcin.get; h=self.dout.get
        for i in b.exists:
            p,t,nm,w=b.key_of(i); buf.append((i,'i',p,t,nm,w,i not in b.explicit,g(i,0)+b.out_rc.get(i,0)+h(i,0)))
            if len(buf)>=self.n: self.w('zanzibar_node',buf); buf=[]
        self.w('zanzibar_node',buf)
COLS={'zanzibar_edge':'store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived','zanzibar_residue':'store_id,object_node_id,relation,stars,neg,upos,version',
 'zanzibar_residue_ref':'store_id,subject_node_id,object_node_id','zanzibar_node':'id,store_id,predicate,type,name,wildcard,implicit,reference_count'}
def lite(cur):
    return lambda t,r: r and cur.executemany(f"insert into {t}({COLS[t]}) values({','.join('?'*len(r[0]))})",r)
def pg(cur):
    """zanzibar_edge has foreign keys to zanzibar_node, whose counts are known only at the end: rows wait in a file."""
    import tempfile; F={}
    def w(t,r):
        f=F.get(t)
        if f is None: f=F[t]=tempfile.TemporaryFile('w+',dir='/tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/data')
        if r: f.write('\n'.join(['\t'.join(map(str,x)) for x in r])+'\n')
    def done():
        for t in ('zanzibar_node','zanzibar_edge','zanzibar_residue','zanzibar_residue_ref'):
            if t in F: F[t].seek(0); cur.copy_expert(f'copy {t}({COLS[t]}) from stdin',F[t],1<<20)
    w.done=done
    return w
def go(url, schema, rows, mk, inv=True, owc=frozenset()):
    en=create_engine(url); SQLModel.metadata.drop_all(en); SQLModel.metadata.create_all(en)
    rs=parse_openfga_schema(schema,object_wildcard_shapes=owc) if owc else parse_openfga_schema(schema)
    from zanzibar.graphindex.models import IndexStore
    with Session(en) as q: q.add(IndexStore(id='i',description='')); q.commit()
    con=en.raw_connection(); cur=con.cursor()
    if 'postgres' in url: cur.execute('set constraints all deferred')
    c=time.process_time(); s=Rows(mk(cur)); b=Builder(rs,rs.schema_info,s); s.b=b; b.build(rows); getattr(s.w,'done',int)(); con.commit()
    cpu=time.process_time()-c; con.close()
    with Session(en) as ss:
        if inv: check_invariants(ss,'i',rs.schema_info,residue_versions={}); pr=(T._nodes_proj(ss,'i'),T._edges_proj(ss,'i'),T._residues_proj(ss,'i'))
        else: pr=None
    return s.pairs,round(cpu,1),pr
if __name__=='__main__':
    P='sqlite:////tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/data/rows.db'
    if sys.argv[1]=='check':
        L=[(n,s,o,t) for n,s,o,t,g in T._CORPORA]+[(w+pr,G.schema_text(w),frozenset(),list(G.generate(G.make_world(w,f,profile=pr,n_users=60)))) for w,f,pr in (('jira',.00002,'open'),('jira',.00002,'scoped'))]
        for n,sc,o,t in L:
            rr,a,e,r,c=shipped(sc,o,t); x=go('sqlite://' if 0 else P,sc,rr,lite,True,o); print(n,x[0],'invariants ok, rows equal',x[2]==(a,e,r),flush=True)
    else:
        w,f,pr,url=sys.argv[1],float(sys.argv[2]),sys.argv[3],(sys.argv[4] if len(sys.argv)>4 else P)
        rows=list(G.generate(G.make_world(w,f,profile=pr))); m0=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        x=go(url,G.schema_text(w),rows,pg if 'postgres' in url else lite,False); print(w,f,pr,'pairs',x[0],'cpu',x[1],'us/pair',round(x[1]*1e6/x[0],2),'rss before',m0>>10,'peak',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>>10)
