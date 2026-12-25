from cm import *
e=eng(sys.argv[1],fresh=True); x,y=Session(e),Session(e)
b=BitmapStore(x,'v',schema=S1); b.add_tuple('user:u','viewer','doc:d')
build_index(y,'v'); g=Store(y,'v'); g.add_tuple('user:w','viewer','doc:d')
print('quiet verify',b.verify()); g.add_tuple('user:w2','viewer','doc:d')
real=b._catch_up_aside
def f(s): real(s); g.add_tuple('user:w3','viewer','doc:d')     # one more write lands here
b._catch_up_aside=f
try: print('verify',b.verify())
except zanzibar.InvariantViolation as z: print('FALSE ALARM',str(z)[:400])
b._catch_up_aside=real; print('again',b.verify())
