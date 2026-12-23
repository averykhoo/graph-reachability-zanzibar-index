"""The schemas, tuple pool and query grid census.py uses.

Liveness: FROZEN as of 2026-12-23. Written by the TK-344 verifier."""
H="model\n  schema 1.1\ntype user\n"
G="type group\n  relations\n    define member: [user, group#member]\n"
SC={
"nest":H+G+"type doc\n  relations\n    define owner: [user, group#member]\n    define viewer: [user, group#member, user:*] or owner\n",
"ban":H+G+"type doc\n  relations\n    define banned: [user, group#member]\n    define viewer: [user, group#member] but not banned\n    define comment: viewer or banned\n",
"tree":H+G+"type folder\n  relations\n    define parent: [folder]\n    define viewer: [user, group#member] or viewer from parent\ntype doc\n  relations\n    define parent: [folder]\n    define banned: [user, group#member]\n    define viewer: ([user] or viewer from parent) but not banned\n",
"and":H+G+"type doc\n  relations\n    define a: [user, group#member]\n    define b: [user, user:*]\n    define x: [user, group#member]\n    define v: a and b\n    define w: v but not x\n",
}
def pool(k):
    U=[f"user:u{i}" for i in range(4)];GR=[f"group:g{i}" for i in range(3)];D=[f"doc:d{i}" for i in range(2)];F=[f"folder:f{i}" for i in range(3)]
    p=[(u,"member",g) for u in U for g in GR]+[(a+"#member","member",b) for a in GR for b in GR if a<b]
    us=U+[g+"#member" for g in GR]
    if k=="nest": p+=[(u,r,d) for u in us for r in("owner","viewer") for d in D]+[("user:*","viewer",d) for d in D]
    if k=="ban": p+=[(u,r,d) for u in us for r in("banned","viewer") for d in D]
    if k=="tree": p+=[(u,"viewer",f) for u in us for f in F]+[(F[i],"parent",F[j]) for i in range(3) for j in range(3) if i<j]+[(f,"parent",d) for f in F for d in D]+[(u,"banned",d) for u in us for d in D]+[(u,"viewer",d) for u in U for d in D]
    if k=="and": p+=[(u,r,d) for u in us for r in "ax" for d in D]+[(u,"b",d) for u in U+["user:*"] for d in D]
    return p
def grid(k):
    U=[f"user:u{i}" for i in range(5)]+[f"group:g{i}#member" for i in range(3)]
    rel={"nest":["owner","viewer"],"ban":["banned","viewer","comment"],"tree":["banned","viewer"],"and":["a","b","x","v","w"]}[k]
    q=[(u,r,f"doc:d{i}") for u in U for r in rel for i in range(2)]+[(u,"member",f"group:g{i}") for u in U for i in range(3)]
    if k=="tree": q+=[(u,"viewer",f"folder:f{i}") for u in U for i in range(3)]
    return q
