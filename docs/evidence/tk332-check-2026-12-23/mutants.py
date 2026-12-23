import os, re, subprocess, sys
A='/tmp/claude-0/s/625499367457/scratchpad/chk332'; C=A+'/mut'; PY='/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python'
B=C+'/src/zanzibar/bitmapengine/'; EN,ST,EV=B+'engine.py',B+'storage.py',B+'evaluator.py'
ORIG={p:open(p.replace(C,'/tmp/claude-0/s/625499367457/scratchpad/wt332')).read() for p in (EN,ST,EV)}
sys.path.insert(0,A)
old=open('/tmp/claude-0/s/625499367457/scratchpad/wt332/docs/evidence/tk332-attack-2026-12-23/state-mut.py').read()
ns={'EV':EV,'EN':EN,'ST':ST}; i=old.index('MUT = ['); exec(old[i:old.index('def pytest_run')],ns)
def nosid(name,a):    # drop the store filter from one statement
    return (name,ST,[(a,a.replace('t.c.store_id == self.store_id, ','').replace('_table(model).c.store_id == sid','True'))])
MUT=[
('F1a sync trusts memory once known',EN,[('        if now is not None and now == self._admitted:\n','        if now is not None and self._admitted is not None:\n')]),
('F1b sync does not reopen a rolled-back view',EN,[('        self._admitted = None\n        self.store.open()\n        self.set_engine','        self._admitted = None\n        self.set_engine')]),
('F1c _admitted not cleared before the view catches up (add)',EN,[('            return False\n        self._admitted = None           # until the view has caught up\n','            return False\n')]),
('F1d _admitted not cleared before the view catches up (remove)',EN,[('relation, object_type, object_name)\n        self._admitted = None           # until the view has caught up\n','relation, object_type, object_name)\n')]),
('F1e add does not flush the staged row',EN,[('        self.session.flush()            # a unique violation surfaces here, not at the commit\n','')]),
('F2 open() does not compare the fingerprint',ST,[('                or row.fingerprint != self._truth_fingerprint()):','                ):')]),
('F3a rebuild() does not flush',ST,[('        self.session.flush()            # the tuples of a Session(autoflush=False) too\n        sid','        sid')]),
('F3b constructor does not replay pending tuples',EN,[('            session.flush()\n            self.set_engine.rebuild()\n','            session.flush()\n')]),
('F3c open() does not flush',ST,[('        self.session.flush()            # the tuples of a Session(autoflush=False) too\n        t = ','        t = ')]),
('F4a anchors ignored',EN,[("if self.store.nonces(t, [ordinal]).get(ordinal) != nonce:",'if False:')]),
('F4b constant nonce on acquire',ST,[('nonce=secrets.randbits(63)))','nonce=7))')]),
('F4c constant nonce on rebuild',ST,[('nonce = secrets.randbits(63)\n','nonce = 7\n')]),
('F4d anchor on the lowest ordinal',EN,[('top[t] = max(top.get(t, 0), i & 0xFFFFFFFF)','top[t] = min(top.get(t, 1 << 40), i & 0xFFFFFFFF)')]),
('F4e anchors only from node_ids',EN,[('for i in result.node_ids | result.excluded_node_ids:','for i in result.node_ids:')]),
('F6a a Store-owned id is accepted',EN,[('if self.set_engine.log_governed:','if False:')]),
('F6b reads do not refuse a missing view',EN,[('if self.store.fingerprint() is None:','if False:')]),
('F9a top uint32 allocated',ST,[('MAX_ORDINAL = 0xFFFFFFFE','MAX_ORDINAL = 0xFFFFFFFF')]),
('F9b refused write left staged',EN,[('            self.set_engine.remove_tuple(subject_predicate, subject_type, subject_name,\n                                         relation, object_type, object_name)\n            raise','            raise')]),
('F9c room checked one name at a time',ST,[('+ len(names) - 1 > MAX','> MAX')]),
]+[m for m in ns['MUT'] if m[0][:2] in ('S1','S2','S3','S4','S5','7a','8a','8b','8c','8d')]+[
nosid('X1 next_ordinal across stores',"            select(func.max(t.c.ordinal)).where(t.c.store_id == self.store_id, "[:0] or "select(func.max(t.c.ordinal)).where(t.c.store_id == self.store_id,\n                                                t.c.type == entity_type)"),
nosid('X2 nonces across stores',"q = select(t.c.ordinal, t.c.nonce).where(\n                t.c.store_id == self.store_id, "),
nosid('X3 mentions across stores',"select(t.c.mentions).where(t.c.store_id == self.store_id, "),
nosid('X4 _release across stores',"update(t).where(t.c.store_id == self.store_id, t.c.type == entity_type,\n                            t.c.name"),
nosid('X5 _acquire finds a name of another store',"        found = self.session.execute(\n            select(t.c.ordinal).where(t.c.store_id == self.store_id, "),
('X6 _advance across stores',ST,[('self.session.execute(update(t).where(t.c.store_id == self.store_id)\n','self.session.execute(update(t)\n')]),
('X7 truth fingerprint across stores',ST,[('t.c.object_type, t.c.object_name).where(t.c.store_id == self.store_id))','t.c.object_type, t.c.object_name))')]),
('X8 rebuild reads every store',ST,[('            sm_select(RelationTuple).where(RelationTuple.store_id == sid)\n            .order','            sm_select(RelationTuple)\n            .order')]),
]
MUT=[(n,p,[(a,b if a!=b else b.replace('t.c.store_id == self.store_id,','')) for a,b in e]) for n,p,e in MUT]
def run(args):
    env=dict(os.environ,PYTHONPATH=f'{C}:{C}/src',PYTHONDONTWRITEBYTECODE='1')
    p=subprocess.run([PY,'-m','pytest','-c','pytest.ini','-p','no:cacheprovider','-q','-x',*args],cwd=C,env=env,capture_output=True,text=True)
    ls=[x for x in p.stdout.splitlines() if x.strip()]
    return p.returncode, ls[-1][:200] if ls else p.stderr[-300:], next((x for x in ls if x.startswith('FAILED')),'')[:160], next((x for x in ls if x.startswith('E  ')),'')[:200]
only=sys.argv[1:]
if os.environ.get('SKIP'): MUT=MUT[int(os.environ['SKIP']):]; ONCE=1
for n,p,e in ([('CONTROL',EN,[])] if not only and not os.environ.get('SKIP') else [])+MUT:
    if os.environ.get("DRY"):
        s=ORIG[p]
        for a,b in e: print(n,s.count(a),a==b)
        continue
    if only and not any(n.startswith(o) for o in only): continue
    s=ORIG[p]; ok=True
    for a,b in e:
        if s.count(a)!=1 or a==b: print('MALFORMED',n,s.count(a),a==b,flush=True); ok=False; break
        s=s.replace(a,b)
    if not ok: continue
    try: compile(s,p,'exec')
    except SyntaxError as x: print('MALFORMED',n,x,flush=True); continue
    open(p,'w').write(s)
    try:
        res=[]
        for a in (['tests/test_bitmap_storage.py'],['tests/test_bitmap_evaluator.py'],['tests/test_bitmap_engine_parity.py','-k','not seeded_walk and not hypothesis']):
            res.append((a[0][18:],)+run(a))
            if res[-1][1]: break
    finally: open(p,'w').write(ORIG[p])
    print('RED     ' if res[-1][1]==1 else 'SURVIVED' if res[-1][1]==0 else 'ODD',n,'|',*res[-1],flush=True)
print('DONE',flush=True)
