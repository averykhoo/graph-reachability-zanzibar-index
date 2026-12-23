import re,warnings; warnings.simplefilter('ignore')
src=open('objbound.py').read()
import tests.test_bitmap_evaluator as T
for nm in ('OW','CY'):
    s=eval(re.search(rf'^    {nm} = (".*")$',src,re.M).group(1))
    try: T._open(s, None, frozenset({('folder','parent'),('folder','viewer')}) if nm=='OW' else frozenset()); print(nm,'ok')
    except Exception as e: print(nm,type(e).__name__,str(e)[:400])
from tests.test_lookup_oracle import _STAR_PARENT_SCHEMA, OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool
print(OWC_STAR_TTU_SHAPES, len(_owc_star_ttu_pool()))
