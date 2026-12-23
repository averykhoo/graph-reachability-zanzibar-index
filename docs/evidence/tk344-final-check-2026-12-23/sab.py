import subprocess,pathlib,re,sys,shutil
W=pathlib.Path("/tmp/claude-0/s/625499367457/scratchpad/o3")/sys.argv[1]; Z=W/"src/zanzibar"; PY=W.parent/"new/bin/python"
def run():
    p=subprocess.run([PY,"-m","pytest","-q","--maxfail=2","-p","no:cacheprovider","tests/test_tk347_interrupted_write.py"],cwd=W,capture_output=True,text=True); return p.stdout.strip().split("\n")[-1],sorted(set(re.findall(r"FAILED \S+::(\w+)",p.stdout)))
M=[("control",None,None,None),
("abandon does nothing on interrupt","_interrupt.py","        mark.broken = True              # first: nothing can come between\n        abandon_quietly(session, interrupt)\n","        mark.broken = True\n"),
("before_commit never refuses","_interrupt.py","    if mark is not None and not mark.complete:","    if False:"),
("complete marks also when owned not staged","_interrupt.py","        self.complete = False\n","        self.complete = owned\n"),
("no _reread in recovery","store/_store.py","            self._reread()\n            session.rollback()","            session.rollback()"),
("other object's mark not settled","store/_store.py","        if other is not None and (other.broken or writing):","        if False:"),
("_check_whole off","setengine/engine.py","        if self._changing:\n            self._discard_state()","        if False:\n            self._discard_state()"),
("missed_the_end off","setengine/engine.py","            self._journal.clear()\n            self._changing = True\n        if self._changing:","            pass\n        if self._changing:"),
("hidden interrupt ignored","_interrupt.py","        if not isinstance(exc, Exception):\n            return exc","        if False:\n            return exc"),
("own pending rows dropped silently","store/_store.py","            if len(ours(pending)) != len(pending):","            if False:"),
("abandon without close fallback","_interrupt.py","        session.close()\n    session.info.pop(MARK_KEY, None)","        raise\n    session.info.pop(MARK_KEY, None)"),
("gc.collect removed","_interrupt.py","        gc.collect()","        pass"),
("source tail interrupt not flagged","store/source.py","                    self.engine._changing = True\n","                    pass\n"),
("fix of the stuck mark (not a sabotage)","_interrupt.py","    _put(session, mark)\n    handling = sys.exc_info()[1]\n    try:\n        result = fn(*args, **kwargs)\n    except Exception as exc:            # ``fn``","    handling = sys.exc_info()[1]\n    try:\n        _put(session, mark)\n        result = fn(*args, **kwargs)\n    except Exception as exc:            # ``fn``")]
M=[m for m in M if m[0].split()[0] in ("abandon","before_commit","no","_check_whole","missed_the_end","hidden","own","other","gc.collect","source","complete")]
for n,f,a,b in M[int(sys.argv[2])::2]:
    if f:
        p=Z/f; o=p.read_bytes(); t=o.decode(); 
        if t.count(a)!=1: print(n,"PATTERN",t.count(a)); continue
        p.write_bytes(t.replace(a,b).encode())
    try: r=run()
    finally:
        if f: p.write_bytes(o)
    print(n,"|",r[0],"|",r[1][:4],flush=True)
