# Independent check of docs/graph-index-redesign-2026-12-24.md (2026-12-24): notes and scripts

FROZEN: evidence, as recorded on 2026-12-24.

Copied unchanged from the checking agent's scratch folder; the paths inside are of that machine.

# Independent check of docs/graph-index-redesign-2026-12-24.md at 1bc117c
Scripts: /tmp/claude-0/s/625499367457/scratchpad/fchk/{ev,r1,r2,r3,full,db,lost,lost2,selfrel,leafplug}.py. Own evaluator = ev.py (python sets, no engine).
## 1 Leaf sinks: SOUND WITH CONDITIONS
- RUN: closure rows whose subject is a leaf: 0 of 574,055 (open), 0 of 1,222,223 (team); 0 at 1,327 commits of 4 pytest groups (matrix, bulk_build, tk312, wildcard_property/i14/unproven; 114 tests passed). READ: wildcard.py::lookup says "a leaf node is never a closure SUBJECT today"; admission refuses '.' predicates, rules rewrite only the relation, TTU subjects and bridges use public names.
- RUN: into leaves 986,503 team (80.7%) / 246,182 open (42.9%); removable (non-direct) 979,641 / 244,763; direct edges that stay 6,862 / 1,419.
- RUN lost delta (lost2.py): `viewer: [user, group#member] but not banned`, u in g, g granted. Remove the grant: the only row left is `group:g#member -> viewer.0`; nothing names u. Today u is named by his own leaf row. Same when membership+grant go in one catch_up batch, either order: at map time the edge/membership is already gone, so u cannot be found by walking. Re-checking only named subjects leaves u's derived edge = stale ALLOW. Condition: a direct edge change into a leaf => whole-object reconcile (its audit set holds current members).
- READ, "only the processor reads leaf rows" is wrong: public check of a USERSET subject on a derived relation (wildcard.py::_check_derived -> _derived_read_eval -> leaf_check) and public lookup_reverse (_self_reverse_derived -> _derived_reverse_candidates -> _untainted_reverse_userset_keys(leaf)) read them.
- READ/REASONED other readers: leaf_check/leaf_stars become a join over the leaf's direct subjects (1 probe -> 1+k; k 1 to 6 on Jira, unbounded for direct grants because a computed leaf copies the raw grants); _leaf_concretes = union of k reverse lookups; _fan_out via='userset' uses lookup_reachable(us_node), needs the w_any bridge hop added; I1 checker, verify_outbox_deltas, bulk_build/backfill need the exemption.
- REASONED: rows fall, checks do not: a new team issue still has 1,000 licensed people as positive leaf concretes, each re-checked.
## 2 Audiences
RUN r1.py: 78 / 11,238 / 2,927,804; 1,620, 39 bases, 2,572, 2,297; team 269 / 4,484 / 61,945; Confluence 418 / 8,347 / 421,940; can_edit rows too: all identical. selfrel.py: _self_relation_corrected on == off for people, 150 objects x 3 worlds; engine check vs own sets 0 mismatches of 4,500.
RUN: 3,617 of 6,080 Confluence pages (59%) are visible to NOBODY; full size 420,534 of 600,800 (70%); 242,893 of 284,365 keys empty.
RUN full size: Jira open by key 1,877,073 members (481x). Confluence by content 15,301 sets, 318,824 members (87x), by key 594,952 (47x), 27.9M pairs. Team 7,144 sets, 92,136 members, 6,190,506 pairs = 67x, not "about 100 times larger" than 14x. Team exceptions up to 16 per issue (helpdesk), 36,991 in all.
RUN sensitivity f=0.003 (distinct can_view / fall): see r3 output: open 78/260x; 30% issues on 8 shared levels 720/27x; 100% 2,134/1.9x; own level on 3% 151/190x, 30% 940/41x, 100% 2,996/1.0x with 3,000 keys. Scoped, reporter+assignee flag on every scheme: 2,646/1.1x raw, 39 keys + 4,451 exceptions.
Confluence f=0.01 restricted share 5/20/50/80%: 198/324/418/324 sets, fall 240x/65x/51x/3.9x.
Provenance READ: distributions doc backs the TEAM profile only (team sizes, issues per project, helpdesk). Section 5: no public data on levels/restrictions. Guesses: 3% leveled, 150 levels, 70% org browse_grant, 0.7/0.5 reporter flags, uniform reporter, 5 projects at f=0.003, Confluence 50% restricted, overlap 0.6, 1-4 principals.
## 3
RUN rebuild: 574,055 and 1,222,223 rows; one cut 53.55% / 5.99%; edge 35,762,176 B, outbox 46,678,016 B (team 76.5/100.7 MB). Per-issue table reproduced. 22M: four answer relations alone 24,343,712 exact at full size; plus 16.4 other kept rows per issue (32,306 kept ticket rows / 300 = 108, not 91) = about 28M (REASONED sum).
## 4
RUN: page 1397, unrestricted, already had an EMPTY audience: ancestors 872 [u633] ... 294 [u7], 804 [u7] vs 805's list, in a space of 84 viewers.
## 5
READ apply.py::advance_index: `for row in rows: _apply_row`, then one run_cascade. A cascade is several stratum rounds.
## 6
RUN: insert removed from bulk_build: 12 failed 64 passed in the outbox/bulk/rebuild tests, all pins on the rows themselves (test_bulk_build identity x8, tk121 x1, tk339 x3), no wrong answer. READ: in-tree consumers read above a watermark; HA replicas tail TupleLog. An external drain_deltas consumer starting at 0, or living through rebuild_index, would see nothing.
READ tk333-probe: 0.02 to 0.5 s are PREDICTED on SQLite; 55 MB is the open 1M-issue Jira object side, payload only, not the team tenant; Confluence missed its 0.25 s goal.

## db.py

```python
import sqlite3,sys
from collections import Counter,defaultdict
for db in sys.argv[1:]:
    c=sqlite3.connect(db); node={i:(t,p,w) for i,t,p,w in c.execute("select id,type,predicate,wildcard from zanzibar_node where store_id='gidx'")}
    R=c.execute("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id='gidx'").fetchall()
    leaf={i for i,(t,p,w) in node.items() if '.' in p and p!='...'}
    print(db,'rows',len(R),'out of leaf nodes',sum(s in leaf for s,*_ in R),'into leaf',sum(r[1] in leaf for r in R),'direct into leaf',sum(r[1] in leaf and r[2]>0 for r in R),'non-direct into leaf',sum(r[1] in leaf and r[2]==0 for r in R))
    t_leaf_direct=sum(1 for r in R if r[1] in leaf and r[2]>0 and node[r[1]][0]=='ticket'); print(' ticket leaf direct',t_leaf_direct,' direct preds per leaf',Counter(Counter(r[1] for r in R if r[1] in leaf and r[2]>0).values()).most_common(6))
    print(' ticket rows excluding leaf non-direct',sum(1 for r in R if node[r[1]][0]=='ticket' and not(r[1] in leaf and r[2]==0)), 'all ticket',sum(1 for r in R if node[r[1]][0]=='ticket'))
    # own hub cut: organization#member; pairs whose every path passes hub
    hub=next(i for i,(t,p,w) in node.items() if (t,p)==('organization','member'))
    succ=defaultdict(set)
    for s,o,d,*_ in R:
        if d: succ[s].add(o)
    memo={}
    sys.setrecursionlimit(10000)
    def reach(v):
        if v in memo: return memo[v]
        out=set()
        for x in succ.get(v,()):
            if x!=hub: out.add(x); out|=reach(x)
        memo[v]=out; return out
    kept=sum(len(reach(v)) for v in node if v!=hub); touch=sum(1 for r in R if hub in r[:2])
    lost=[(s,o) for s,o,*_ in R if hub not in(s,o) and o not in reach(s)]
    print(' cut organization#member keeps',kept+touch,(kept+touch)/len(R),' dropped rows by object',Counter((node[o][0],'leaf' if o in leaf else node[o][1]) for s,o in lost).most_common(8))
    print(' direct edges in the rows; sinks (nodes w/o outgoing) that are not leaf:',Counter(node[o][:2] for o in set(r[1] for r in R)-set(r[0] for r in R)-leaf).most_common(8))
    for q in ("select count(*),sum(pgsize) from dbstat where name like '%zanzibar_edge%'","select count(*),sum(pgsize) from dbstat where name like '%outbox%'","select count(*) from zanzibar_delta_outbox","select sum(pgsize) from dbstat"): print(' ',c.execute(q).fetchone())
```

## ev.py

```python
"""own evaluator: python sets, no zanzibar import except the generator."""
import sys, json, random
from collections import defaultdict, Counter
from benchmarks import atlassian_scale_gen as gen
def load(w, tweak=None):
    D=defaultdict(lambda: defaultdict(list))   # (rel,otype)->oname->[(sp,st,sn)]
    n=0
    for sp,st,sn,rel,ot,on in gen.generate(w):
        D[(rel,ot)][on].append((sp,st,sn)); n+=1
    return D,n
class J:
    def __init__(s,D,users):
        s.D=D; s.U=frozenset(users); s.m={}
    def get(s,rel,ot,on): return s.D[(rel,ot)].get(on,())
    def st(s,rel,ot,on):
        k=(rel,ot,on)
        if k in s.m: return s.m[k]
        o=set()
        for sp,t,n in s.get(rel,ot,on):
            if sp=='...':
                if t=='user': o|= s.U if n=='*' else {n}
            else: o|=s.st(sp,t,n)
        s.m[k]=frozenset(o); return s.m[k]
    def par(s,rel,ot,on): return [n for sp,t,n in s.get(rel,ot,on)]
    def frm(s,rel,ts,ot,on,pt):
        o=frozenset()
        for n in s.par(ts,ot,on): o|=s.st(rel,pt,n)
        return o
    def proj(s,P):
        k=('P',P)
        if k in s.m: return s.m[k]
        sc=lambda r:s.frm(r,'scheme','project',P,'permission_scheme'); ro=lambda r:s.st(r,'project',P)
        lic=s.frm('member','organization','project',P,'organization')
        bn=sc('browse_grant')|(ro('role_administrators')&sc('browse_to_administrators'))|(ro('role_developers')&sc('browse_to_developers'))|(ro('role_users')&sc('browse_to_users'))|(ro('lead')&sc('browse_to_lead'))
        v=(bn&lic)|sc('browse_public')
        en=sc('edit_grant')|(ro('role_developers')&sc('edit_to_developers'))
        r=dict(lic=lic,viewer=v,br=sc('browse_to_reporter'),ba=sc('browse_to_assignee'),er=sc('edit_to_reporter'),ea=sc('edit_to_assignee'),en=en,dev=ro('role_developers'))
        s.m[k]=r; return r
    def ticket(s,T):
        P,=s.par('project','ticket',T); p=s.proj(P)
        rep=s.st('reporter','ticket',T); a=s.st('assignee','ticket',T)
        b=p['viewer']|(((rep&p['br'])|(a&p['ba']))&p['lic'])
        L=lambda r:s.frm(r,'security_level','ticket',T,'security_level')
        lm=L('member')|(p['dev']&L('to_developers'))|(rep&L('to_reporter'))|(a&L('to_assignee'))
        cv=b-(s.st('has_level','ticket',T)-lm)
        eg=(p['en']&p['lic'])|(rep&p['er'])|(a&p['ea'])
        return cv,(cv&eg)-s.st('archived','ticket',T)
    def space(s,S):
        k=('S',S)
        if k in s.m: return s.m[k]
        o=lambda r:s.frm(r,'organization','space',S,'organization'); m=lambda r:s.st(r,'space',S)
        cu=o('member')
        # logged-in users only: anonymous_visitor holds anonymous:* so user part of anonymous_view is empty
        r=dict(v=(m('perm_view')&cu)|(m('anonymous_open')&o('anonymous_enabled')&o('anonymous_visitor'))|(m('anonymous_open')&cu)|o('admin'),adm=o('admin'),e=m('perm_add_page')&cu)
        s.m[k]=r; return r
    def page(s,P):
        k=('PG',P)
        if k in s.m: return s.m[k]
        c=frozenset()
        for q in s.par('parent','page',P): c|=s.page(q)[0]
        for q in s.par('space','page',P): c|=s.space(q)['v']
        ok=s.st('view_open','page',P)|s.st('restricted_viewer','page',P)|s.st('restricted_editor','page',P)
        sup=frozenset();e=frozenset()
        for q in s.par('home_space','page',P): sup|=s.space(q)['adm']; e|=s.space(q)['e']
        cv=(c&ok)|sup
        s.m[k]=(cv,cv&e&(s.st('edit_open','page',P)|s.st('restricted_editor','page',P)))
        return s.m[k]
def summ(a,groups=None):
    c=Counter(a.values()); r=dict(objects=len(a),distinct=len(c),pairs=sum(map(len,a.values())),once=sum(len(x) for x in c),empty_objects=c.get(frozenset(),0),nonempty_distinct=len([x for x in c if x]))
    if groups:
        by=defaultdict(list)
        for n,x in a.items(): by[groups[n]].append(x)
        ex=bm=0; mx=0
        for g,l in by.items():
            b=Counter(l).most_common(1)[0][0]; bm+=len(b)
            for x in l: d=len(x^b); ex+=d; mx=max(mx,d)
        r.update(bases=len(by),base_members=bm,exceptions=ex,max_exc=mx)
    return r
```

## full.py

```python
import sys,resource; sys.path.insert(0,sys.argv[1])
from ev import *
def view_base(world,prof):
    w=gen.make_world(world,1.0,profile=prof); D=defaultdict(lambda: defaultdict(list)); ed={}
    for sp,st,sn,rel,ot,on in gen.generate(w):
        if ot in('ticket','blogpost'): continue
        if ot=='page':
            if rel=='restricted_editor': ed.setdefault(int(on[2:]),[]).append(sn)
            continue
        D[(rel,ot)][on].append((sp,st,sn))
    return w,D,ed
w,D,_=view_base('jira','open'); ix=w.index; e=J(D,ix.users); keys=Counter((ix.t_project[t],ix.t_level.get(t,-1)) for t in range(ix.n_issues)); 
once=pairs=0; sets=set()
for (p,l),n in keys.items():
    q=e.proj(f'P{p}'); b=q['viewer']
    if l>=0: b=b&(e.st('member','security_level',f'L{l}')|(q['dev']&e.st('to_developers','security_level',f'L{l}')))
    once+=len(b); pairs+=n*len(b); sets.add(b)
print('jira open f=1 base only: issues',ix.n_issues,'keys',len(keys),'members by key',once,'pairs',pairs,'fall by key',round(pairs/once,1),'distinct base sets',len(sets),'members once',sum(map(len,sets)))
w,D,ed=view_base('confluence','open'); ix=w.index; e=J(D,ix.users); canon={}; A=[None]*ix.n_pages; pairs=empty=once=0; seen=set(); nk=ek=0; G={g:frozenset(m) for g,m in ix.group_users.items()}
for p in range(ix.n_pages):
    q=ix.p_parent[p]; a=A[q] if q>=0 else e.space(f'SP{ix.p_space[p]}')['v']; k=None
    if p in ix.p_list:
        ok=set(ed.get(p,()))
        for kind,n in ix.p_list[p]: ok|= {n} if kind=='user' else G[n]
        a=a&ok; a=canon.setdefault(a,a); once+=len(a); nk+=1; ek+=not a
    elif q<0 and ix.p_space[p] not in seen: seen.add(ix.p_space[p]); once+=len(a); nk+=1
    A[p]=a; pairs+=len(a); empty+=not a
c=Counter(A)
print('confluence f=1: pages',ix.n_pages,'pairs',pairs,'distinct',len(c),'members once',sum(map(len,c)),'keys',nk,'members by key',once,'fall by content',round(pairs/sum(map(len,c)),1),'by key',round(pairs/once,1),'empty pages',empty,'empty keys',ek)
print('rss MB',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)
```

## leafplug.py

```python
"""pytest plugin: at every Session commit look for a closure row whose SUBJECT is a leaf node."""
from sqlalchemy import event, text
from sqlalchemy.orm import Session
C=dict(commits=0,rows=0,leafrows=0,bad=0,ex=[])
Q="""select count(*), sum(case when o.predicate like '%.%' and o.predicate<>'...' then 1 else 0 end),
 sum(case when s.predicate like '%.%' and s.predicate<>'...' then 1 else 0 end)
 from zanzibar_edge e join zanzibar_node s on s.id=e.subject_id join zanzibar_node o on o.id=e.object_id"""
@event.listens_for(Session,'before_commit')
def f(sess):
    try:
        sess.flush(); a,b,c=sess.connection().exec_driver_sql(Q).fetchone()
    except Exception: return
    C['commits']+=1; C['rows']+=a or 0; C['leafrows']+=b or 0; C['bad']+=c or 0
def pytest_terminal_summary(terminalreporter): terminalreporter.write_line(f'LEAFPLUG {C}')
```

## lost.py

```python
import warnings; warnings.simplefilter('ignore')
from sqlmodel import Session, SQLModel, create_engine, select
from zanzibar.store import Store, build_index
import inspect
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.models import Edge, Node
SCH="""model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define editor: [user, group#member]
    define banned: [user]
    define viewer: editor but not banned
"""
CAP=[]
real=DeltaProcessor._map_deltas_to_keys
def spy(self,rows):
    out=real(self,rows)
    if not rows: return out
    s=self.session; ns={}
    fam=self.compiled.leaf_families
    # rows a leaf-sink index would still have: everything but NON-DIRECT leaf rows
    def nid(p,t,n): x=self._node(p,t,n); return x.id if x else None
    kept=[]; naive=set()
    for r in rows:
        isleaf=(r.object_type,r.object_predicate) in fam
        # was it a direct edge?  test schema: a leaf's direct subjects are doc-grant subjects
        direct = isleaf and (r.subject_name,r.subject_predicate) in DIRECT
        if isleaf and not direct: continue
        kept.append((r.action,r.subject_type,r.subject_name,r.subject_predicate,r.object_predicate,r.object_name))
        if isleaf: naive.add((r.object_name,r.subject_name,r.subject_predicate))
        else:
            o=nid(r.object_predicate,r.object_type,r.object_name)
            if o:
                for e in s.exec(select(Edge).where(Edge.subject_id==o,Edge.direct_edge_count>0)).all():
                    x=s.get(Node,e.object_id)
                    if (x.type,x.predicate) in fam: naive.add((x.name,r.subject_name,r.subject_predicate))
    CAP.append((dict(out),kept,naive)); return out
DeltaProcessor._map_deltas_to_keys=spy
DIRECT={('g','member')}
def show(t,sync,ops):
    eng=create_engine('sqlite://'); SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        from zanzibar.store import save_schema
        save_schema(s,'s',SCH,frozenset()); s.commit()
        build_index(s,'s'); st=Store(s,'s',sync=sync)
        def ad(*a): st.add_tuple(*a)
        def rm(*a): st.remove_tuple(*a)
        ad('...','user','u','member','group','g'); ad('member','group','g','editor','doc','d'); s.commit()
        if not sync: st.catch_up(); s.commit()
        a=st.check('...','user','u','viewer','doc','d'); CAP.clear()
        for o in ops: rm(*o)
        s.commit()
        if not sync: st.catch_up(); s.commit()
        print('==',t,'| before',a,'after',st.check('...','user','u','viewer','doc','d'))
        for m,k,n in CAP[:2]: print('  today keys',m,'\n  rows left without closed leaf rows',k,'\n  subject-only mapping would re-check',n,'-> user u covered:',any(x[1]=='u' for x in n))
G=('member','group','g','editor','doc','d'); M=('...','user','u','member','group','g')
show('one write: remove the grant',True,[G])
show('one write: remove the membership',True,[M])
show('batch: membership then grant',False,[M,G]); show('batch: grant then membership',False,[G,M])
```

## lost2.py

```python
import warnings; warnings.simplefilter('ignore')
from sqlmodel import Session, SQLModel, create_engine, select
from zanzibar.store import Store, build_index
import inspect
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.models import Edge, Node
SCH="""model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define editor: [user, group#member]
    define banned: [user]
    define viewer: [user, group#member] but not banned
"""
CAP=[]
real=DeltaProcessor._map_deltas_to_keys
def spy(self,rows):
    out=real(self,rows)
    if not rows: return out
    s=self.session; ns={}
    fam=self.compiled.leaf_families
    # rows a leaf-sink index would still have: everything but NON-DIRECT leaf rows
    def nid(p,t,n): x=self._node(p,t,n); return x.id if x else None
    kept=[]; naive=set()
    for r in rows:
        isleaf=(r.object_type,r.object_predicate) in fam
        # was it a direct edge?  test schema: a leaf's direct subjects are doc-grant subjects
        direct = isleaf and (r.subject_name,r.subject_predicate) in DIRECT
        if isleaf and not direct: continue
        kept.append((r.action,r.subject_type,r.subject_name,r.subject_predicate,r.object_predicate,r.object_name))
        if isleaf: naive.add((r.object_name,r.subject_name,r.subject_predicate))
        else:
            o=nid(r.object_predicate,r.object_type,r.object_name)
            if o:
                for e in s.exec(select(Edge).where(Edge.subject_id==o,Edge.direct_edge_count>0)).all():
                    x=s.get(Node,e.object_id)
                    if (x.type,x.predicate) in fam: naive.add((x.name,r.subject_name,r.subject_predicate))
    CAP.append((dict(out),kept,naive)); return out
DeltaProcessor._map_deltas_to_keys=spy
DIRECT={('g','member')}
def show(t,sync,ops):
    eng=create_engine('sqlite://'); SQLModel.metadata.create_all(eng)
    with Session(eng) as s:
        from zanzibar.store import save_schema
        save_schema(s,'s',SCH,frozenset()); s.commit()
        build_index(s,'s'); st=Store(s,'s',sync=sync)
        def ad(*a): st.add_tuple(*a)
        def rm(*a): st.remove_tuple(*a)
        ad('...','user','u','member','group','g'); ad('member','group','g','viewer','doc','d'); s.commit()
        if not sync: st.catch_up(); s.commit()
        a=st.check('...','user','u','viewer','doc','d'); CAP.clear()
        for o in ops: rm(*o)
        s.commit()
        if not sync: st.catch_up(); s.commit()
        print('==',t,'| before',a,'after',st.check('...','user','u','viewer','doc','d'))
        for m,k,n in CAP[:2]: print('  today keys',m,'\n  rows left without closed leaf rows',k,'\n  subject-only mapping would re-check',n,'-> user u covered:',any(x[1]=='u' for x in n))
G=('member','group','g','viewer','doc','d'); M=('...','user','u','member','group','g')
show('one write: remove the grant',True,[G])
show('one write: remove the membership',True,[M])
show('batch: membership then grant',False,[M,G]); show('batch: grant then membership',False,[G,M])
```

## r1.py

```python
import sys; sys.path.insert(0,sys.argv[1]); sys.setrecursionlimit(5000)
from ev import *
for prof,f,kn in (('open',.003,{}),('scoped',.003,{}),('team',1.0,{'issue_mult':0.01})):
    w=gen.make_world('jira',f,profile=prof,**kn); D,n=load(w); ix=w.index; e=J(D,ix.users)
    R={f'T{t}':e.ticket(f'T{t}') for t in range(ix.n_issues)}
    G={f'T{t}':(ix.t_project[t],(ix.t_level or {}).get(t,-1)) for t in range(ix.n_issues)}
    print(prof,n,'view',summ({k:v[0] for k,v in R.items()},G)); print(prof,'edit',summ({k:v[1] for k,v in R.items()},G))
w=gen.make_world('confluence',.01); D,n=load(w); ix=w.index; e=J(D,ix.users)
R={f'PG{t}':e.page(f'PG{t}') for t in range(ix.n_pages)}
key={}
for p in range(ix.n_pages):
    q=ix.p_parent[p]; key[p]=p if p in ix.p_list else (key[q] if q>=0 else -(ix.p_space[p]+1))
print('conf',n,'view',summ({k:v[0] for k,v in R.items()},{f'PG{p}':key[p] for p in key})); print('conf edit',summ({k:v[1] for k,v in R.items()}))
# the restrict write, replicated
r=random.Random(7); allg=sorted(ix.group_users); by=sorted(allg,key=lambda g:len(ix.group_users[g]))
for g in (by[0],by[len(by)//2],by[-1]): next(x for x in r.sample(ix.users,len(ix.users)) if x not in set(ix.group_users[g]))
kids=Counter(ix.p_parent); cand=[p for p in r.sample(range(ix.n_pages),min(300,ix.n_pages)) if p not in ix.p_list]
p=max(cand,key=lambda q:kids.get(q,0)); u=r.choice(ix.users)
ch=[];q=p
while q>=0: ch.append((q,q in ix.p_list,len(e.page(f'PG{q}')[0]),ix.p_list.get(q))); q=ix.p_parent[q]
print('chosen',p,'user',u,'audience',len(e.page(f'PG{p}')[0]),'chain',ch,'space viewers',len(e.space(f'SP{ix.p_space[p]}')['v']))
print('of 300-cand unrestricted pages, empty audience',sum(1 for c in cand if not e.page(f'PG{c}')[0]),len(cand))
print('restricted pages empty', sum(1 for c in ix.p_list if not e.page(f'PG{c}')[0]),len(ix.p_list))
```

## r2.py

```python
import sys; sys.path.insert(0,sys.argv[1])
from ev import *
import resource
w=gen.make_world('jira',1.0,profile='team'); D,n=load(w); ix=w.index; e=J(D,ix.users)
cv=Counter();ce=Counter();pv=pe=0;kind=Counter();ex=0;exh=Counter();be=0
direct=0; exk=Counter()
base={}
for p in range(ix.n_projects):
    q=e.proj(f'P{p}'); base[p]=(q['viewer'], q['viewer']&q['en']&q['lic'])
for t in range(ix.n_issues):
    v,ed=e.ticket(f'T{t}'); p=ix.t_project[t]
    cv[v]+=1; ce[ed]+=1; pv+=len(v); pe+=len(ed); kind[ix.proj_kind[p]]+=len(v)
    d=len(v^base[p][0]); exh[min(d,17)]+=1; ex+=d; exk[ix.proj_kind[p]]+=d; be+=len(ed^base[p][1])
    e.m={k:x for k,x in e.m.items() if k[0]=='P'} if t%2000==0 else e.m
print('issues',ix.n_issues,'tuples',n,'view pairs',pv,'edit pairs',pe,'by kind',dict(kind))
print('distinct view',len(cv),'once',sum(map(len,cv)),'fall',pv/sum(map(len,cv)),'distinct edit',len(ce),'once',sum(map(len,ce)))
print('derivation base: view members',sum(len(b[0]) for b in base.values()),'exceptions view',ex,dict(exk),'hist',sorted(exh.items()),'edit exceptions',be)
print('ticket rows: 2*(view+edit) per issue',2*(pv+pe)/ix.n_issues,'total',2*(pv+pe))
print('rss MB',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)
```

## r3.py

```python
import sys; sys.path.insert(0,sys.argv[1]); sys.setrecursionlimit(5000)
from ev import *
def run(prof,f=.003,mod=None,label='',**kn):
    w=gen.make_world('jira',f,profile=prof,**kn); D,n=load(w); ix=w.index
    if mod: mod(D,ix,random.Random(5))
    e=J(D,ix.users); V={};E={};G={};dx=0;ex=0;bk={}
    for t in range(ix.n_issues):
        T=f'T{t}'; V[T],E[T]=e.ticket(T); p=ix.t_project[t]; q=e.proj(f'P{p}')
        lv=tuple(e.par('security_level','ticket',T)); G[T]=(p,lv)
        if G[T] not in bk:   # base by derivation: rule without reporter/assignee
            b=q['viewer']
            if e.st('has_level','ticket',T): b=b&(e.frm('member','security_level','ticket',T,'security_level')|(q['dev']&e.frm('to_developers','security_level','ticket',T,'security_level')))
            bk[G[T]]=(b,b&q['en']&q['lic'])
        dx+=len(V[T]^bk[G[T]][0]); ex+=len(E[T]^bk[G[T]][1])
    a=summ(V,G); b=summ(E,G)
    print(f"{prof:7}{label:42} view distinct {a['distinct']:5} once {a['once']:8} pairs {a['pairs']:8} keys {len(bk):5} basemem {sum(len(x[0]) for x in bk.values()):7} exc {dx:6} | edit distinct {b['distinct']:5} exc {ex}",flush=True)
def flags(rel):
    def m(D,ix,r):
        for s in range(25): D[(rel,'permission_scheme')][f'S{s}']=[('...','user','*')]
    return m
def both(D,ix,r): flags('browse_to_reporter')(D,ix,r); flags('browse_to_assignee')(D,ix,r)
def nobrowse(D,ix,r):
    both(D,ix,r)
def lev(share,own):
    def m(D,ix,r):
        for t in range(ix.n_issues):
            T=f'T{t}'
            if r.random()<share:
                if own:
                    L=f'X{t}'; D[('member','security_level')][L]=[('...','user',r.choice(ix.users)) if r.random()<.5 else ('member','group',r.choice(ix.groups)) for _ in range(r.randint(1,4))]
                    D[('to_reporter','security_level')][L]=[('...','user','*')]
                else: L=f'L{r.randrange(8)}'
                D[('security_level','ticket')][T]=[('...','security_level',L)]; D[('has_level','ticket')][T]=[('...','user','*')]
    return m
for prof in ('open','scoped'):
    run(prof,label='as generated')
    run(prof,mod=both,label='reporter+assignee flag on every scheme')
    for s in (.1,.3,1.0): run(prof,mod=lev(s,False),label=f'+{s} issues on one of 8 levels')
    for s in (.03,.3,1.0): run(prof,mod=lev(s,True),label=f'+{s} issues with an own level')
def conf(label,**kn):
    w=gen.make_world('confluence',.01,**kn); D,n=load(w); ix=w.index; e=J(D,ix.users)
    a=summ({f'PG{t}':e.page(f'PG{t}')[0] for t in range(ix.n_pages)}); 
    key={}; bm=0
    for p in range(ix.n_pages):
        q=ix.p_parent[p]; key[p]=p if p in ix.p_list else (key[q] if q>=0 else -(ix.p_space[p]+1))
    reps={}
    for p,k in key.items(): reps.setdefault(k,p)
    bm=sum(len(e.page(f'PG{p}')[0]) for p in reps.values())
    print('conf',f'{label:22}',{k:a[k] for k in('objects','distinct','pairs','once','empty_objects')},'restricted',len(ix.p_list),'keys',len(reps),'members by key',bm,flush=True)
conf('as generated')
conf('restricted 0.05',restricted_share=.05); conf('restricted 0.2',restricted_share=.2); conf('restricted 0.8',restricted_share=.8); conf('overlap 1.0',overlap=1.0); conf('overlap 0',overlap=0.0)
```

## selfrel.py

```python
import sys; sys.path.insert(0,sys.argv[1]); sys.path.insert(0,'tests'); sys.setrecursionlimit(5000)
from ev import *
from sqlalchemy import create_engine; from sqlalchemy.pool import StaticPool; from sqlmodel import Session
from benchmarks.atlassian_scale_bench import seed
from zanzibar.setengine import SetEngine
import warnings; warnings.simplefilter('ignore')
real=SetEngine._self_relation_corrected
for world,prof,f,ot,pre in (('jira','open',.0002,'ticket','T'),('jira','scoped',.0002,'ticket','T'),('confluence','open',.0003,'page','PG')):
    w=gen.make_world(world,f,profile=prof); raw=list(gen.generate(w)); 
    eng=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); seed(eng,'s',gen.schema_text(world),iter(raw),record=False)
    be=SetEngine(Session(eng),'s',gen.schema_text(world),object_wildcard_shapes=frozenset()); w2=gen.make_world(world,f,profile=prof); D,_=load(w2); ix=w2.index; e=J(D,ix.users)
    N=ix.n_issues if world=='jira' else ix.n_pages; N=min(N,150); key=be.interner.key_of; res={}
    for mode in (True,False):
        SetEngine._self_relation_corrected=real if mode else (lambda s,m,*a,**k:m); memo={}; out=[]
        for i in range(N):
            m=be.expand('can_view',ot,f'{pre}{i}',memo); out.append((frozenset(key[x][1] for x in m.pos if key[x][0]=='user' and key[x][2]=='...'),frozenset(m.stars),len(m.neg)))
        res[mode]=out
    mine=[(e.ticket(f'T{i}')[0] if world=='jira' else e.page(f'PG{i}')[0]) for i in range(N)]
    SetEngine._self_relation_corrected=real
    r=random.Random(3); bad=n=0
    for _ in range(1500):
        i=r.randrange(N);u=r.choice(ix.users); n+=1; bad+= be.check('...','user',u,'can_view',ot,f'{pre}{i}')!=(u in mine[i])
    print(world,prof,N,'on==off',res[True]==res[False],'distinct on/off',len(set(res[True])),len(set(res[False])),'mine==engine (people)',[a[0] for a in res[True]]==mine,'stars',sum(bool(a[1]) for a in res[True]),'neg',sum(bool(a[2]) for a in res[True]),'check mismatches',bad,'of',n,flush=True)
```
