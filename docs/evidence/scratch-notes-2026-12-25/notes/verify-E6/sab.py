import sys,shutil,subprocess,os
R='/tmp/claude-0/s/625499367457/scratchpad'; D=R+'/notes/verify-E6'; B='src/zanzibar/store/bitmap.py'; A='src/zanzibar/store/apply.py'; I='src/zanzibar/store/build.py'; ST='src/zanzibar/store/_store.py'; G='src/zanzibar/bitmapengine/storage.py'
M={
'1 head read before the locks in rebuild':[(B,"        lock_source(session, store_id)\n        view = BitmapView(session, store_id, ops)\n        view.lock()\n        saved","        early = log_watermark(session, store_id)\n        lock_source(session, store_id)\n        view = BitmapView(session, store_id, ops)\n        view.lock()\n        saved"),(B,"view.rebuild(log_watermark(session, store_id))","view.rebuild(early)")],
'2 ensure_cursor takes no lock':[(A,"        lock_source(session, source_store_id)\n","        pass\n")],
'3 graph-index probe before the source lock':[(B,"            lock_source(session, self.store_id)\n            self._refuse_beside_a_graph_index()\n","            self._refuse_beside_a_graph_index()\n            lock_source(session, self.store_id)\n")],
'4 Store open: old order':[(ST,"            # Before the index's own row: LOCK ORDER in ``lock_source``.\n            self.cursor = ensure_cursor(session, store_id, store_id)\n",""),(ST,"if compiled is not None and compiled.plans else None)\n            # Blind","if compiled is not None and compiled.plans else None)\n            self.cursor = ensure_cursor(session, store_id, store_id)\n            # Blind")],
'5 verify audits a lagging view':[(B,"            if header.watermark < cast(int, header.log_head):\n                return None\n","")],
'6 verify gives up quietly':[(B,"        raise LookupNotFresh(\n            f'verify() found no","        return 1\n        raise LookupNotFresh(\n            f'verify() found no")],
'7 rebuild without the view lock':[(B,"        view = BitmapView(session, store_id, ops)\n        view.lock()\n        saved","        view = BitmapView(session, store_id, ops)\n        saved")],
}
only=sys.argv[1:]
for k,ed in M.items():
    if only and k[0] not in only: continue
    T=D+'/mut'; shutil.rmtree(T,ignore_errors=True); shutil.copytree(R+'/wtVE6',T,ignore=shutil.ignore_patterns('.git','__pycache__','.lake','.gate-runs')); subprocess.run(['git','init','-q',T])
    for f,a,b in ed:
        s=open(f'{T}/{f}').read(); assert s.count(a)==1,(k,s.count(a)); open(f'{T}/{f}','w').write(s.replace(a,b))
    o=subprocess.run([D+'/t.sh','pg','tests/test_bitmap_ha.py','-rf'],env={**os.environ,'W':T},capture_output=True,text=True).stdout
    print('==',k,'|',o.strip().splitlines()[-1]); [print('   ',l[:170]) for l in o.splitlines() if l.startswith('FAILED')]
    o=subprocess.run([D+'/run.sh',D+'/opens.py','40','7'],env={**os.environ,'W':T},capture_output=True,text=True).stdout
    print('   opens:',[l[:110] for l in o.splitlines() if 'Error ' in l or l.startswith(('bad','WRONG'))][:4])
    if k[0] in '1357':
        o=subprocess.run([D+'/run.sh',D+'/storm.py','2','10','7','nokill'],env={**os.environ,'W':T},capture_output=True,text=True).stdout
        print('   storm:',[l[:170] for l in o.splitlines() if l.startswith(('judged','WRONG','BAD'))][:5])
    sys.stdout.flush()
shutil.rmtree(T,ignore_errors=True)
