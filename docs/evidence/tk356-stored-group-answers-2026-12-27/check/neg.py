"""Star-covered usersets with exclusions, through st.world. python neg.py SECONDS [sab]"""
import sys,time; secs=float(sys.argv[1]); sab=len(sys.argv)>2; sys.argv=['st.py']
import st
from vlib import *
if sab:
    f=st.WildcardIndex._residue_state; st.WildcardIndex._residue_state=lambda s,*a:(lambda r:(r[0],set(),r[2]))(f(s,*a))
def text(r):
    base=r.choice(['[g:*#m]','[g:*#m, g:*#a]','[g:*#a, g#m, user]','(b or [g:*#m])','v from par','v2'])
    return f"""model
  schema 1.1
type user
type g
  relations
    define m: {r.choice(['[user, g#m]','[user, g#a]','[user]','a'])}
    define a: {r.choice(['[user]','[user, g#m]'])}
type d
  relations
    define par: [d]
    define b: [{r.choice(['g:*#a','g:*#m','user'])}]
    define x: [{r.choice(['g#m','g#a','g#m, g#a'])}]
    define v2: [g:*#m, g#a] but not x
    define v: {base} but not x
    define w: {r.choice(['v from par','v and b','v but not b','v2 or v from par'])}
"""
T=collections.Counter(); n=0; t0=time.time(); seed=0; F=[]
while time.time()-t0<secs and len(F)<3:
    seed+=1; r=random.Random(seed); tx=text(r); ast=ok(tx)
    if ast is None: continue
    try: b,h=st.world(tx,ast,seed,T,r.choice([15,30]),2,set())
    except st.UnsupportedByGraphIndex as e: T['refused '+str(e)[:60]]+=1; continue
    if b: F.append((tx,h,b[:2]))
print(dict(T)); print('failing',len(F)); [print(x[2]) for x in F]; F and print(F[0][0],F[0][1]) if not sab else None
