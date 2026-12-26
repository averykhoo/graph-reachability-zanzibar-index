import json,sys
a=[json.loads(l) for l in open(f'eq/a{sys.argv[1]}.jsonl')]; b=[json.loads(l) for l in open(f'eq/b{sys.argv[1]}.jsonl')]
n=0
for x,y in zip(a,b):
    p,q=x[-1],y[-1]
    if p!=q and len(p)<30 and n<4:
        n+=1; print(x[:3])
        for u,v in zip(p,q): print('  ' if u==v else '# ',' '.join(u).ljust(50),' '.join(v))
