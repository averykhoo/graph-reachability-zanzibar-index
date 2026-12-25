"""Does the comparison see a broken builder? One weakening at a time, 60 random schemas of each family."""
import subprocess,sys,os
src=open('/tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/sb.py').read()
S={'fix: no round at all':('while True:\n                ch = False; self','while False:\n                ch = False; self'),'carry dropped in path counts':("carry = (a & b) | (ab & carry)","carry = EMPTY"),
 'multiplicity ignored':("mul_planes(q, m) if m > 1 else q","q"),
 'parent itself not a member':("me.append(b + o); m = self.M","m = self.M"),
 'exceptions to a star lost':("neg = U(neg, D(u, M))","pass"),
 'fixpoint stops after one round':("if not ch: break","break"),
 'recorded usersets not explicit':("self.exists |= q; self.explicit |= q","self.exists |= q"),
 'star not spread over names':("for w in E & self.WANY: out = U(out, self.uni[w])","pass")}
for n,(a,b) in S.items():
    if n[:3] not in ('fix',): continue
    assert src.count(a)==1,(n,src.count(a)); d='/tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/sabdir'; os.makedirs(d,exist_ok=True); open(d+'/sb.py','w').write(src.replace(a,b))
    out=[]
    for m in ('ring',):
        code=f"import sys; sys.path.insert(0,{d!r}); sys.argv=['t1','{m}','0','60']; exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/t1.py').read())"
        r=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True).stdout.splitlines()
        out.append((m,sum(int(l.split()[0]) for l in r if l.endswith(' DIFF') and l.split()[0].isdigit()),sum(int(l.split()[0]) for l in r if l.split() and l.split()[0].isdigit() and 'ok' in l)))
    print(n,out,flush=True)
