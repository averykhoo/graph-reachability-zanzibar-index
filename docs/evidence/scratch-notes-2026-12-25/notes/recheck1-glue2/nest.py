"""nested groups on many docs: usersets whose node dies in the round; two/three open parents with their own exceptions"""
import sys, tri, h1, h2
OBJ=dict(group=['g','h','i','j'],team=['t','u'],folder=['f','k','m'],doc=['w','x','y','z'])
def gen(r):
    ds=lambda *x:[a for a in x if r.random()<.75] or ['user']
    d={('group','member'):['user','group#member']}
    s='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]'
    op=lambda:r.choice(['but not','but not','and'])
    d['team','raw']=ds('user','group#member'); d['team','ban']=ds('user','group#member')
    s+=f"\ntype team\n  relations\n    define raw: [{', '.join(d['team','raw'])}]\n    define ban: [{', '.join(d['team','ban'])}]\n    define m: raw {op()} ban"
    d['folder','open']=[*ds('user:*','group#member'),*(['group:*#member'] if r.random()<.35 else [])]; d['folder','ban']=ds('user','group#member','team#m')
    s+=f"\ntype folder\n  relations\n    define open: [{', '.join(d['folder','open'])}]\n    define ban: [{', '.join(d['folder','ban'])}]\n    define r0: open but not ban"
    par=['folder']+(['team'] if r.random()<.3 else [])
    d['doc','parent']=par; d['doc','b0']=ds('user','group#member','team#m'); d['doc','b1']=ds('user','group#member')
    tgt='r0 from parent'
    if 'team' in par: s=s.replace('define m: raw','define m: raw').replace('\ntype folder',"\n    define r0: m or ban\ntype folder")
    s+=f"\ntype doc\n  relations\n    define parent: [{', '.join(par)}]\n    define b0: [{', '.join(d['doc','b0'])}]\n    define b1: [{', '.join(d['doc','b1'])}]\n    define r0: b0 {op()} b1\n    define r1: {r.choice(['r0 or '+tgt,'('+tgt+') '+op()+' b0','b0 but not '+tgt,'('+tgt+') but not r0'])}\n    define r2: {r.choice(['b1 but not r1','r1 and b0','r1 but not b1'])}"
    return s+'\n',dict(group=['member'],team=['m'],folder=['r0'],doc=['r0','r1','r2']),d
h1.gen=h2.gen=tri.gen_rec=gen; h1.OBJ=h2.OBJ=tri.OBJ=OBJ
real_range=None
h1.gen_rec=gen
# seeds %5==4 would shrink docs; keep them too
exec(open(tri.__file__.replace('tri.py','tri_c.py')).read())
