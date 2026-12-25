from g import *
sd=int(sys.argv[1]); w=world(sd); txt,owc,facts,pool,rs=w
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
def d(facts):
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        got=seed(s,'src',txt,owc,facts); build_index(s,'src',index_store_id='i',bulk=False); build_index(s,'src',index_store_id='b')
        return got,diff(rows(s,'i'),rows(s,'b'))
f,x=d(facts)
i=0
while i<len(f):
    g=f[:i]+f[i+1:]
    if d(g)[1]: f=g
    else: i+=1
print(txt,sorted(owc)); print(*f,sep='\n'); print(*d(f)[1],sep='\n')
from tests.oracle import Oracle,OracleTuple
o=Oracle(txt,[OracleTuple(*t) for t in f])
for k,key,a,b in d(f)[1]:
    if k=='res':
        for u in ((a or [0,0,0,()])[3]): print(u,'in',key,'oracle:',o.check(u[0],u[1],u[2],key[0],key[1],key[2]))
