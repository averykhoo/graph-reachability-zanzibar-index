"""Decode the blocks: every pair with counts and flags of one 4,096-object block, and the forward rows."""
import zlib, struct, json
from array import array
from pyroaring import BitMap
def rev_block(body):
    """object low id -> ({subject: direct}, S bitmap, {subject: count} for counts over 1)"""
    b=zlib.decompress(body); nb,ns,nx,ne=struct.unpack_from('<IIII',b); p=16; S={}
    for _ in range(nb):
        x,y=struct.unpack_from('<II',b,p); p+=8; a=BitMap.deserialize(b[p:p+x]); p+=x; o=BitMap.deserialize(b[p:p+y]); p+=y
        for i in o: S[i&4095]=a
    lo=array('H',b[p:p+2*ns]); p+=2*ns; ln=b[p:p+ns]; p+=ns; t=sum(ln); v=array('I',b[p:p+4*t]); p+=4*t; q=0
    for o,n in zip(lo,ln): S[o]=BitMap(v[q:q+n]); q+=n
    for _ in range(nx):
        o,n=struct.unpack_from('<HH',b,p); p+=4; S[o]=S[o]^BitMap(array('I',b[p:p+4*n])); p+=4*n
    cnt={}
    for _ in range(ne):
        o,n=struct.unpack_from('<HH',b,p); p+=4; c=cnt.setdefault(o,{}); hi=[]
        for i in range(n):
            z,=struct.unpack_from('<I',b,p); p+=4
            for s in BitMap.deserialize(b[p:p+z]): c[s]=c.get(s,0)+(1<<i)
            p+=z
    r=array('I',b[p:]); m=len(r)//2; d={}
    for o,s in zip(r[:m],r[m:]): d.setdefault(o&4095,{})[s]=max(1,o>>12)
    return S,cnt,d
def edges_into(b,k,body,only=None):
    """{(subject id, object id): (direct, paths, derived)}; b tells which families are derived."""
    S,cnt,d=rev_block(body); out={}
    for lo,a in S.items():
        o=(k<<12)|lo
        if only is not None and o not in only: continue
        der=b.is_derived(o); c=cnt.get(lo,{}); dd=d.get(lo,{})
        for s in a: out[(s,o)]=(1,1,True) if der else (dd.get(s,0),c.get(s,1),False)
    return out
