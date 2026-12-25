import random,resource,sys
from benchmarks import atlassian_scale_gen as gen
for world in sys.argv[1:]:
    w=gen.make_world(world,1.0); keep=set(); n=0
    for t in gen.generate(w):
        n+=1
        if t[3]=='role_developers': keep.add((t[2],t[5]))
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024
    qs=(gen.jira_queries if world=='jira' else gen.confluence_queries)(w,n_checks=5000)
    print(world,n,'rss MB',round(rss),'after queries',round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024))
    if world=='jira':
        r=random.Random(20261206+7); ix=w.index
        for i in range(200): r.randrange(ix.n_projects); r.choice(ix.users); r.choice(ix.users)
        hit=sum((lambda p,u:(u,f'P{p}') in keep)(r.randrange(ix.n_projects),r.choice(ix.users)) for _ in range(200))
        print('no-op role adds of 200:',hit,len(keep),ix.n_projects)
