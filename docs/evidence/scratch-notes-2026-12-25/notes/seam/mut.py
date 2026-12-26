"""mut.py [name...]: breaks one rule at a time in a COPY of the tree and runs the overlay tests on it."""
import os,shutil,subprocess,sys,re
S='/tmp/claude-0/s/625499367457/scratchpad'; W=S+'/wtseam'; M=S+'/notes/seam/mut'
def fresh():
    shutil.rmtree(M,ignore_errors=True); os.makedirs(M)
    for d in ('src','tests','scripts'): shutil.copytree(f'{W}/{d}',f'{M}/{d}',ignore=shutil.ignore_patterns('__pycache__'))
    for f in ('pytest.ini','conftest.py','pyproject.toml','CHANGELOG.md'): shutil.copy(f'{W}/{f}',M)
O='src/zanzibar/graphindex/overlay.py'; C='src/zanzibar/graphindex/core.py'
MUT={
 'NEW3 the names of the flips are read last':(O,"            self.know(i for s, o, _ in self.flips for i in (s, o))\n            self._send_edges()\n            self._send_records()\n            self._send_nodes()\n","            self._send_edges()\n            self._send_records()\n            self._send_nodes()\n            self.know(i for s, o, _ in self.flips for i in (s, o))\n",'every_world and 1-public'),
 'NEW2 the residues are read to see who is named':(O,"        if self.recorded_now.get(node_id):\n            return True\n        if node_id in self.made:","        return bool(self.recorders([node_id]))\n        if node_id in self.made:",'one_grant_less'),
 'NEW2 the people come in the order of their ids':(O,"_edge.c.object_id == o)\n            .order_by(_edge.c.id))]","_edge.c.object_id == o)\n            .order_by(_edge.c.subject_id).limit(500))]",'large_edge'),
 'NEW the region is read before the limit':(C,"            m.read_into((subject_id,), limit)\n            m.read_out((object_id,), limit)\n","            m.read_into((subject_id,))\n            m.read_out((object_id,))\n",'little_is_read'),
 'NEW a large side is kept':(O,"        if self.read_into((o,), self.bound):\n","        if self.read_into((o,)):\n",'little_is_read'),
 'NEW nothing read is let go':(O,"        if self.held + pairs > 4 * self.bound:\n            self.send()\n            self.forget()\n\n    def breathe","\n    def breathe",'little_is_read'),
 'a statement of the caller does not send':(O,"        if not m._ours:\n            m.foreign += 1\n","        if False:\n            m.foreign += 1\n",'caller_inside or reader_between'),
 'a write of the caller does not forget':(O,"            if not state.is_select:\n                m.forget()\n","",'caller_inside'),
 'the commit does not look at open calls':(O,"    for m in _open_ones(session):\n        if m.waiting:\n            raise","    for m in _open_ones(session):\n        if False:\n            raise",'commit_inside'),
 'a dropped write does not refuse the commit':(O,"        poison(self.session, f'a write to the graph index {self.store_id!r}')\n","",'cut_off'),
 'a refusal drops what was finished':(O,"            if not (m.torn or m.partial):\n                try:\n                    m.send()","            if not (m.torn or m.partial):\n                try:\n                    pass",'refused_edge_leaves'),
 'an overlay is good in any transaction':(O,"return m if m is not None and m.txn is session.get_transaction() else None","return m",'left_behind'),
 'one overlay for every store':(O,"    m = overlays.get(store_id) if overlays else None\n","    m = next(iter(overlays.values())) if overlays else None\n",'two_stores'),
 'a change of memory is not marked as torn':(O,None,None,'cut_off'),
 'a send is not marked as torn':(O,"        self.torn = True                                 # until all of it is there\n","",'cut_off or tried_again'),
 'the bound is not asked':(O,None,None,'bound'),
 'the region is read before the limit':(C,"            m.read_into((subject_id,), limit)\n            m.read_out((object_id,), limit)\n","            m.read_into((subject_id,))\n            m.read_out((object_id,))\n",'not_read_first'),
 'the sum of the ways is not asked':(C,"            if count > 0:\n                self._check_path_counts(m, [*blocks, (this, that)])\n","",'one_way_too_many'),
 'the lock is taken after the first read':(C,"        self._lock_store()                      # before the first read\n        with write_call(self.session, self.store_id) as m:\n            yield m\n","        with write_call(self.session, self.store_id) as m:\n            yield m\n            self._lock_store()\n",'locks_come'),
 'the end of a call does not send':(O,"            raise\n        m.send()\n    finally:","            raise\n    finally:",'reader_between or nested or savepoint'),
}
def body(name,text):
    if name=='a change of memory is not marked as torn':
        a=text.index('    def one_change(self)'); b=text.index('    def _done',a); t=text[a:b]; assert 'self.partial = True' in t; return (text[:a]+t.replace('self.partial = True','pass',1)+text[b:]).replace('        self.torn = True\n        p = self._get','        p = self._get').replace('        self.torn = True\n        for ','        for ')
    if name=='the bound is not asked':
        a=text.index('    def room(self'); b=text.index('        """',text.index('"""',a)+3) if False else text.index('\n    def breathe',a); t=text[a:b]; head=t[:t.index('\n')+1]; return text[:a]+head+'        return\n'+text[b:]
want=sys.argv[1:]
fresh(); subprocess.run('git init -q && git add -A . && git -c user.name=x -c user.email=x@x commit -qm x',shell=True,cwd=M)
for name,(f,a,b,k) in MUT.items():
    if want and not any(w in name for w in want): continue
    text=open(f'{W}/{f}').read()
    if a is None: new=body(name,text)
    else: assert text.count(a)==1,(name,text.count(a)); new=text.replace(a,b)
    open(f'{M}/{f}','w').write(new)
    r=subprocess.run([S+'/v313/bin/python','-B','-W','ignore','-m','pytest','-c','pytest.ini','tests/test_tk349_overlay.py','-q','-p','no:cacheprovider','--tb=short','-k',k],cwd=M,env={**os.environ,'PYTHONPATH':f'{M}:{M}/src'},capture_output=True,text=True)
    out=r.stdout.splitlines(); red=[l[:200] for l in out if l.startswith('E  ')][:3]
    print('##',name,'|',out[-1] if out else r.stderr[-300:]); [print('    ',x) for x in red]; print('    ',*[l.split('::')[1][:110] for l in out if l.startswith('FAILED')][:4],sep='\n      ',flush=True)
    open(f'{M}/{f}','w').write(text)
