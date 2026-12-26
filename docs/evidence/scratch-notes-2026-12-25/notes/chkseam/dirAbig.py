import re
s=open('../notes/chkseam/dirA.py').read()
s=s.replace("s=Session(e); st=Store(s,'x',schema=T,sync=False)\n","""
from zanzibar.store.build import rebuild_index
s=Session(e); st=Store(s,'x',schema=T,sync=False); src=st.source
for i in range(N): src.add('...','user',f'u{i}','member','group','g')
src.add('...','user','u1','member','group','other'); s.commit()
rebuild_index(s,'x'); s.commit()
st=Store(s,'x',sync=False)
""")
s=re.sub(r"\nfor i in range\(N\): st.*?\n","\n",s); s=re.sub(r"\nst.add_tuple\('...','user','u1','member','group','other'\); st.catch_up\(\)","\nst.catch_up()",s)
exec(s)
