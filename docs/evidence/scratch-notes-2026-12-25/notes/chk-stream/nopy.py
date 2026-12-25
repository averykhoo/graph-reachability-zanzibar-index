import sys; sys.modules['pyroaring']=None
from g import *; from zanzibar.setengine.setops import DEFAULT_SETOPS
c=0
for sd in range(40000,40025):
    txt,owc,facts,_,_=world(sd); e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        seed(s,'src',txt,owc,facts); build_index(s,'src',index_store_id='a'); build_index(s,'src',index_store_id='b',bulk=False); d=diff(rows(s,'b'),rows(s,'a')); assert not d,(sd,d[:2]); c+=1
print(DEFAULT_SETOPS.name,c,'equal')
