import subprocess,shutil,os,sys
B='/tmp/claude-0/s/625499367457/scratchpad/'; T=B+'chkE4time'; F=B+'chkE4fix'
M={
'm1 rebuild without view lock':("        view.lock()\n        load_schema(session, store_id) ","        load_schema(session, store_id) "),
'm2 head read before the locks':("        lock_source(session, store_id)\n        view = BitmapView(session, store_id, ops)","        early = log_watermark(session, store_id)\n        lock_source(session, store_id)\n        view = BitmapView(session, store_id, ops)"),
'm4 catch_up unmarked':("    @own_autoflush(lambda self: self.session, owns=True)\n    def catch_up","    @own_autoflush(lambda self: self.session, stages=False)\n    def catch_up"),
'm5 stalled view served':("if header.watermark >= wanted:","if header.watermark >= wanted or header.stalled:"),
'm7 stall noted without comparing':("if now is not None and now.watermark == header.watermark:","if now is not None:"),
'm8 write does not follow the log first':("at = self._apply_log(view, header.watermark)[0]","at = header.watermark"),
'm9 watermark of a batch one short':("            at, done = head, done + len(rows)","            at, done = head, done + len(rows); break"),
'm11 write takes view lock only':("            lock_source(session, self.store_id)\n            self._refuse","            self._refuse"),
}
only=sys.argv[2:] 
for name,(a,b) in M.items():
    if only and name.split()[0] not in only: continue
    p=F+'/src/zanzibar/store/bitmap.py'; s=open(T+'/src/zanzibar/store/bitmap.py').read(); assert s.count(a)==1,(name,s.count(a))
    s=s.replace(a,b)
    if name.startswith('m2'): s=s.replace("view.rebuild(log_watermark(session, store_id))","view.rebuild(early)")
    open(p,'w').write(s)
    env={**os.environ,'PYTHONPATH':F+':'+F+'/src'}
    if sys.argv[1]=='pg': env['ZANZIBAR_TEST_DSN']='postgresql+psycopg2://postgres@127.0.0.1:55617/suite'
    out=subprocess.run([B+'v313/bin/python','-m','pytest','-c','pytest.ini','tests/test_bitmap_store.py','-q','-p','no:cacheprovider','-k','not oracles','--tb=line'],cwd=F,env=env,capture_output=True,text=True).stdout
    print('##',name); print('\n'.join(x[:200] for x in out.splitlines() if x.startswith(('FAILED','E ')) or 'passed' in x)[:900],flush=True)
shutil.copy(T+'/src/zanzibar/store/bitmap.py',F+'/src/zanzibar/store/bitmap.py')
