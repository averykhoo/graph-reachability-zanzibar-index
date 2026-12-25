import sys,random,time,warnings; warnings.simplefilter('ignore'); sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtsb/benchmarks')
from atlassian_scale_gen import make_world,generate,schema_text; from zanzibar.schema import parse_openfga_schema
from sb import Builder; from split import Null
rs=parse_openfga_schema(schema_text('confluence')); base=[t for t in generate(make_world('confluence',.001)) if t[4] in('group','organization','space')]
for n in (1000,4000,16000):
    r=random.Random(1); rows=list(base); p=list(range(n)); r.shuffle(p)
    for i in range(n):
        P=f'X{p[i]}'; rows+=[('...','page',f'X{p[(i+1)%n]}','parent','page',P),('...','space','SP0','home_space','page',P),('...','user','*','view_open','page',P),('...','user','*','edit_open','page',P)]
        if i%50==0: rows.append(('...','space',f'SP{i%7}','space','page',P))
        if i%3==0: rows.append(('...','page',f'X{r.randrange(n)}','parent','page',P))
    rows=list(dict.fromkeys(x for x in rows if x[2]!=x[5])); k=Null(); t=time.process_time(); b=Builder(rs,rs.schema_info,k).build(rows)
    print(n,'pages in one cycle group: cpu',round(time.process_time()-t,1),dict(b.st),k.st,flush=True)
