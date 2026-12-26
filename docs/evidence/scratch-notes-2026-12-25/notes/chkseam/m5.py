import subprocess,os,sys
p='src/zanzibar/graphindex/overlay.py'; s=open(p).read(); q='src/zanzibar/graphindex/overlay.py'
M={'m2':("mine = [p for p in self.by_s.get(source, {}).values() if (p.n > 0) != (p.n0 > 0)]","mine: list = []"),
'm15':("self.out_direct[i] + sum(p.d - p.d0 for p in mine)","self.out_direct[i]"),
'n1 again kept as row':("p.again = p.n0 > 0 ","p.again = False "),
'n2 again not cleared':("p.d0, p.n0, p.v0, p.again = p.d, p.n, p.v, False","p.d0, p.n0, p.v0 = p.d, p.n, p.v"),
'm7':("return self.sizes_o[o] + sum((p.n > 0) - (p.n0 > 0) for p in rows)","return self.sizes_o[o]"),
'm16':("            self.reborn.append(object_node_id)\n            old.stored = False","            pass"),
'm14':("return self.torn or self.partial or self._rows_wait","return self.torn or self._rows_wait")}
for k,(a,b) in M.items():
    assert s.count(a)==1,k
    open(p,'w').write(s.replace(a,b)); T=['tests/test_tk349_overlay.py']+(['tests/test_tk347_interrupted_write.py'] if k=='m14' else [])
    o=subprocess.run(['../v313/bin/python','-m','pytest','-c','pytest.ini',*T,'-q','-x','-p','no:cacheprovider','--tb=line','--no-header'],capture_output=True,text=True).stdout.splitlines()
    print(k,'|',o[-1],[x[:170] for x in o if x.startswith('FAILED')],flush=True); open(p,'w').write(s)
