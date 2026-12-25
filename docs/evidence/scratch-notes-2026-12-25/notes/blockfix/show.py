import json,statistics as st,collections
R=[json.loads(l) for l in open('/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/nine.jsonl')]
D=collections.defaultdict(list); K={}; W={}
for r in R: k=(r['world'],r['kind'],r['db'],r['run'],r['step']); D[k].append(r['ms']); K[k]=r['statements']; W.setdefault(k,[]).append(r['raw'])
m=lambda *k: round(st.median(D[k])); q=[]
for w,kinds in (('300i','new_issue level widest narrow site_join'),('1000i','new_issue level widest narrow site_join'),('conf','site_join restrict new_page move_page')):
    for k in kinds.split():
        c=[]
        for db in ('sqlite','pg'):
            for v in ('old','new'): c.append(f"{m(w,k,db,v,'do')}; {m(w,k,db,v,'undo')}")
            c.append(' -> '.join(dict.fromkeys(f"{K[w,k,db,v,'do']}/{K[w,k,db,v,'undo']}" for v in ('old','new'))))
            for s in ('do','undo'): q.append((st.median(D[w,k,db,'new',s])/st.median(D[w,k,db,'old',s]),w,k,db,s))
        print('|',w,k,'|',' | '.join(c),'|')
for db in ('sqlite','pg'): x=sorted(a for a in q if a[3]==db); print(db,'ratio median',round(st.median(a[0] for a in x),3),x[0],x[-1])
print({k:v for k,v in W.items() if k[:3]==('1000i','widest','sqlite')})
