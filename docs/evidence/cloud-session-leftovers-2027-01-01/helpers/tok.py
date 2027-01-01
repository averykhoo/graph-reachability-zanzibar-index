import json,glob,collections,os
P='/root/.claude/projects'
best={};lines=0;nomid=0
for f in glob.glob(P+'/**/*.jsonl',recursive=True):
    for l in open(f,errors='replace'):
        if '"usage"' not in l: continue
        try:d=json.loads(l)
        except Exception: continue
        if d.get('type')!='assistant': continue
        m=d['message'];u=m.get('usage')
        if not u or m.get('model')=='<synthetic>': continue
        lines+=1
        k=m.get('id') or d['uuid']
        r=(u.get('output_tokens') or 0)
        v=(d['timestamp'][:10],os.path.basename(d.get('cwd') or ''),m['model'],u.get('input_tokens') or 0,u.get('cache_creation_input_tokens') or 0,u.get('cache_read_input_tokens') or 0,r,d.get('cwd'),d.get('sessionId'),d['timestamp'])
        o=best.get(k)
        if o is None: best[k]=v
        elif r>o[6]: best[k]=o[:3]+v[3:7]+o[7:]
print('lines',lines,'messages',len(best))
print(collections.Counter(v[8] for v in best.values()))
print(min(v[9] for v in best.values()),max(v[9] for v in best.values()))
print(collections.Counter((v[0],v[2]) for v in best.values()))
for c,n in collections.Counter(v[7] for v in best.values()).most_common(60): print(n,c)
import datetime
def ser(d): return (d-datetime.datetime(1899,12,30)).total_seconds()/86400
now=round(ser(datetime.datetime.utcnow()),5)
g=collections.defaultdict(lambda:[0]*5)
for v in best.values():
    a=g[(v[0],v[1],v[2])]; a[0]+=1
    for i in range(4): a[i+1]+=v[3+i]
rows=[[now,int(ser(datetime.datetime.fromisoformat(k[0]))),"cloud: Zanzibar","session_01NTUtEG7ApXsCTCrrFin3A1",k[1],k[2]]+a for k,a in sorted(g.items())]
print(json.dumps(rows)); print('TOTAL',[sum(r[i] for r in rows) for i in range(6,11)])
