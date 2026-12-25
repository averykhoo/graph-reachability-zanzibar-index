import json,sys,statistics as st
for f in sys.argv[1:]:
    print('==',f); L=[]
    for l in open(f):
        if l.startswith('{'):
            d=json.loads(l)
            if d['cell'] in('what can X see','who can see Y'): L.append(d)
            elif d['cell'] in ('checks','random relations','pair probe alone, raw driver','done'): print({k:v for k,v in d.items() if k!='examples'})
    for c in('what can X see','who can see Y'):
        x=[d for d in L if d['cell']==c]
        if x:
            r=lambda k:(min(d[k] for d in x),st.median(d[k] for d in x),max(d[k] for d in x))
            print(c,len(x),'same',sum(d['same'] for d in x),'answers',r('answers'),'stmts',r('statements'),'client',r('client_ms'),'server',r('server_ms'),'roaring',r('roaring_client_ms'),'everyone',sum(d['everyone'] for d in x),'nonempty',sum(d['answers']>0 or d['everyone'] for d in x))
