p='benchmarks/closure_sets.py'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("self.wall = (self.first >> OUT)","self.wall = self.start = (self.first >> OUT)")
R("if self.first is not None and i >= self.first and i >> OUT < self.wall: raise","if self.first is not None and self.start <= i >> OUT < self.wall: raise")
open(p,'w').write(s)
p='benchmarks/closure_sets_check.py'; s=open(p).read()
R("st['dense'] += sk.next > sk.first","st['dense'] += sk.first is not None; st['split'] += sk.st['small_run_split']")
open(p,'w').write(s)
