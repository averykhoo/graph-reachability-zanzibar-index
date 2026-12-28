import sys,statistics as st,collections,itertools
import zanzibar; print(zanzibar.__file__)
from benchmarks import atlassian_scale_gen as g
def q(x,p): x=sorted(x); return x[round(p*(len(x)-1))]
for f in map(float,sys.argv[1:]):
    w=g.make_world('jira',f,profile='team')
    # everything derived from EMITTED tuples, not from Index/counts
    team=collections.defaultdict(set); org=set(); proj=collections.defaultdict(list); issues=collections.Counter(); tp={}
    rep={}; asg=collections.defaultdict(set); sch={}; grants=collections.defaultdict(set); rels=collections.Counter()
    n=0
    for sp,sty,sn,rel,ot,on in g.generate(w):
        n+=1; rels[(rel,ot)]+=1
        if ot=='group': team[on].add(sn)
        elif ot=='organization': org.add(sn)
        elif rel=='role_developers': proj[on].append(sn)
        elif rel=='scheme': sch[on]=sn
        elif ot=='permission_scheme': grants[on].add((rel,sty,sn,sp))
        elif rel=='project': issues[sn]+=1; tp[on]=sn
        elif rel=='reporter': rep[on]=sn
        elif rel=='assignee': asg[on].add(sn)
    sz=[len(v) for v in team.values()]; pp=collections.Counter(u for v in team.values() for u in v)
    print(f'\n== f={f} tuples={n} users={len(org)} teams={len(team)} projects={len(sch)} issues={len(tp)}')
    print('team size min/p10/med/mean/p90/max',min(sz),q(sz,.1),q(sz,.5),round(st.mean(sz),2),q(sz,.9),max(sz),'| <5:',sum(s<5 for s in sz),'>20:',sum(s>20 for s in sz), sorted(collections.Counter(sz).items()))
    print('teams/person',sorted(collections.Counter(pp.values()).items()),'people with none',len(org-set(pp)))
    pub=[p for p,s in sch.items() if any(r=='browse_grant' for r,*_ in grants[s])]
    hd=[p for p,s in sch.items() if s=='SH']; ordi=[p for p in sch if p not in pub+hd]
    own=collections.Counter(proj[p][0] for p in ordi)
    print('owned/team',sorted(collections.Counter(own[t] for t in team).items()),'teams/ordinary project',sorted(collections.Counter(len(proj[p]) for p in ordi).items()))
    seen=collections.Counter(t for p in ordi for t in proj[p]); print('projects a team SEES',sorted(collections.Counter(seen[t] for t in team).items()))
    viewers=[len(set().union(*(team[t] for t in proj[p]))) for p in ordi]; print('people per ordinary project min/med/mean/max',min(viewers),q(viewers,.5),round(st.mean(viewers),1),max(viewers))
    iss=[issues[p] for p in ordi]; print('issues/ordinary med/mean/p75/p90/max',q(iss,.5),round(st.mean(iss)),q(iss,.75),q(iss,.9),max(iss),'share<=3000',round(sum(i<=3000 for i in iss)/len(iss),3),'share 1-2k',round(sum(1000<=i<=2000 for i in iss)/len(iss),3))
    print('helpdesk',hd,[issues[p] for p in hd],'agents',len(team[proj[hd[0]][0]]),'grants',sorted(grants['SH'])); print('public',pub,[issues[p] for p in pub], 'larger ordinary than helpdesk:',sum(i>issues[hd[0]] for i in iss))
    ag=team[proj[hd[0]][0]]; H=[t for t,p in tp.items() if p==hd[0]]
    extra=[len(asg[t]-ag-{rep[t]}) for t in H]; tot=[len(ag|asg[t]|{rep[t]}) for t in H]
    print('hd extra named: 0:',round(sum(e==0 for e in extra)/len(H),3),'1-5:',round(sum(1<=e<=5 for e in extra)/len(H),3),'6+:',round(sum(e>5 for e in extra)/len(H),3),'max',max(extra),'mean',round(st.mean(extra),2),'visible to mean',round(st.mean(tot),1),'max',max(tot),'distinct reporters',len({rep[t] for t in H}))
    ordrep=sum(rep[t] not in set().union(*(team[x] for x in proj[p])) for t,p in tp.items() if p in set(ordi)); print('ordinary issues whose reporter is off-team',ordrep)
    rows=sum(v*issues[p] for v,p in zip(viewers,ordi)); print('viewer pairs ordinary/helpdesk/public',rows,sum(tot),len(org)*sum(issues[p] for p in pub))
    if f<=.3:
        Q=g.team_queries(w); a=Q['checks'][:500]; print('first-500 classes',collections.Counter(c for c,_ in a), 'lookup[:4] labels',[l for l,_ in Q['lookups'][:4]])
