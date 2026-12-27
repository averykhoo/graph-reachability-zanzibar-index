"""Instrument controls: python sab.py NAME ... each must go red."""
import sys
name=sys.argv[1]; sys.argv=['st.py','40','1000','mine']
import vlib
from zanzibar.graphindex.processor import DeltaProcessor as D
import zanzibar.graphindex.processor as PM
if name=='norule-oracle': vlib.ON=vlib.OFF
if name=='no-from-chain-subject':
    D._from_chain_keys=lambda *a,**k: set()
if name=='drop-upos':
    from zanzibar.graphindex.wildcard import WildcardIndex as W
    f=W._residue_state; W._residue_state=lambda s,*a:(lambda r:(r[0],r[1],set()))(f(s,*a))
if name=='ignore-neg':
    from zanzibar.graphindex.wildcard import WildcardIndex as W
    f=W._residue_state; W._residue_state=lambda s,*a:(lambda r:(r[0],set(),r[2]))(f(s,*a))
if name=='no-bump':
    D._fan_out_bumped=lambda self,keys: None
src=open('st.py').read().replace("len(fails)<12","len(fails)<2")
exec(compile(src,'st.py','exec'),{'__name__':'__main__'})
