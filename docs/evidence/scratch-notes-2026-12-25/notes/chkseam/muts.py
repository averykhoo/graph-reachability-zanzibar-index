import sys,os,subprocess,time,re
S='/tmp/claude-0/s/625499367457/scratchpad'; R=S+'/wtchkseam'; F='src/zanzibar/graphindex/'
M={
 'm1 sent flips not reread':(F+'overlay.py',"self.unheard_rows = self.unheard_rows or len(self.flips) > self.heard","pass"),
 'm2 names_reached ignores waiting':(F+'overlay.py',"mine = [p for p in self.by_s.get(source, {}).values() if (p.n > 0) != (p.n0 > 0)]","mine: list = []"),
 'm3 overlap counts as read':(F+'overlay.py',"rest = rest.difference(asked)","rest = rest if rest.isdisjoint(asked) else frozenset()"),
 'm4 forget keeps epoch':(F+'overlay.py',"        self.held = 0\n        self.epoch += 1","        self.held = 0"),
 'm5 waiting node values lost':(F+'overlay.py',"if waits is not None:  ","if False:  "),
 'm6 stale recorder witness':(F+'overlay.py',"witness is None or witness[live] in self.records_changed","witness is None"),
 'm7 sizes ignore waiting':(F+'overlay.py',"return self.sizes_o[o] + sum((p.n > 0) - (p.n0 > 0) for p in rows)","return self.sizes_o[o]"),
 'm8 dead id by kill ignored':(F+'overlay.py',"if not ids.isdisjoint(self.killed):\n            return True","pass"),
 'm9 no forget after foreign write':(F+'overlay.py',"if not state.is_select:","if False:"),
 'm10 old watermark ignored':(F+'overlay.py',"self.unheard_rows = self.mark != start","self.unheard_rows = self.mark is not None and self.mark != start"),
 'm11 derived flag sticks':(F+'overlay.py',"d > 0 and (p.v or (derived and count > 0))","p.v or (derived and count > 0)"),
 'm12 lock after open':(F+'core.py',"        self._lock_store()                      # before the first read\n        with write_call(self.session, self.store_id) as m:\n            yield m","        with write_call(self.session, self.store_id) as m:\n            yield m\n            self._lock_store()"),
 'm13 undeclared is no':(F+'overlay.py',"        if self._closed:\n            raise UndeclaredRead","        if False:\n            raise UndeclaredRead"),
 'm14 partial not refused':(F+'overlay.py',"return self.torn or self.partial or self._rows_wait","return self.torn or self._rows_wait"),
 'm15 held_directly ignores waiting':(F+'overlay.py',"self.out_direct[i] + sum(p.d - p.d0 for p in mine)","self.out_direct[i]"),
 'm16 reborn residue updates':(F+'overlay.py',"            self.reborn.append(object_node_id)\n            old.stored = False","            pass"),
 'm17 made list not entity epoch':(F+'overlay.py',"self.epoch += 1                   # a stored","pass  # a stored"),
 'm18 old txn overlay used':(F+'overlay.py',"return m if m is not None and m.txn is session.get_transaction() else None","return m"),
}
T='tests/test_tk349_overlay.py tests/test_tk349_small_bound.py tests/test_tk349_edge_batches.py tests/test_tk349_edge_batch_guards.py tests/test_tk349_set_evaluation.py tests/test_matrix.py tests/test_tk158_cheap_refusal.py tests/test_reg14_residue_gc_elision.py'.split()
env=dict(os.environ,PYTHONPATH=f'{R}:{R}/src'); env.pop('PYTHONHASHSEED',None)
want=sys.argv[1:]
for k,(f,a,b) in M.items():
    if want and k.split()[0] not in want: continue
    p=R+'/'+f; s=open(p).read()
    if s.count(a)!=1: print(k,'PATTERN',s.count(a),flush=True); continue
    open(p,'w').write(s.replace(a,b)); t=time.time()
    try: 
        o=subprocess.run([S+'/v313/bin/python','-m','pytest','-c','pytest.ini',*T,'-q','-p','no:cacheprovider','-x','--no-header','--tb=line'],cwd=R,env=env,capture_output=True,text=True,timeout=600).stdout
        l=[x for x in o.splitlines() if x.startswith('FAILED') or x.startswith('ERROR')]
        print(k,'|',o.strip().splitlines()[-1],'|',*(x[:150] for x in l[:1]),f'{time.time()-t:.0f}s',flush=True)
    except subprocess.TimeoutExpired: print(k,'TIMEOUT',flush=True)
    finally: open(p,'w').write(s)
