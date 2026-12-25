import sys,json
for l in sys.stdin:
    v,_,j=l.partition(' ')
    try: d=json.loads(j)
    except Exception: print(l[:200].rstrip()); continue
    print(v,d['version'],d['kind'],d['step'],'scaled',d['ms'],'raw',d['raw'],'stmts',d['statements'],d.get('rows',''))
