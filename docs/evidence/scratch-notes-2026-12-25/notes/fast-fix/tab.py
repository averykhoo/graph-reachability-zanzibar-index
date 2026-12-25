import json
from collections import defaultdict
d=defaultdict(dict)
for l in open('bench.jsonl'):
    if l[0]!='{': continue
    x=json.loads(l); d[x['world'],x['db'],x['kind']].setdefault((x['tables'],x['version']),{})[x['step']]=x
N=dict(new_issue='new issue; removed',level='security level; undone',widest='widest group join; leave',narrow='narrow group join; leave',site_join='person joins the site; leaves',restrict='page restricted; lifted',new_page='new page; removed',move_page='page moved; back')
f=lambda v: f"{v['do']['ms']:,.0f}, {v['undo']['ms']:,.0f} / {v['do']['statements']:,}, {v['undo']['statements']:,}"
cols=[('step3',None),('before','fast'),('after','fast'),('before-raw','fast'),('after-raw','fast'),('after-raw','fast-ref')]
for w in ('300i','1000i','conf'):
    for db in ('sqlite','pg'):
        print(f'\n**{w} {db}**\n')
        for (a,b,k),v in d.items():
            if (a,b)==(w,db):
                cells=[]
                for t,ver in cols:
                    m=[y for (tt,vv),y in v.items() if tt==t and (ver is None or vv==ver)]; cells.append(f(m[0]) if m else '-')
                print('|',N[k],'|',' | '.join(cells),'|')
