import os,sys; sys.path[:0]=[os.environ['F'],os.getcwd()]; sys.argv=['x','0','0']; import fuzz2,random,collections
K=collections.Counter()
for seed in range(300):
    r=random.Random(seed*7919+5); g,s=fuzz2.schema(r)
    for shp in ('page','space'):
        try: fuzz2.W.parse_openfga_schema(s,object_wildcard_shapes=frozenset([(shp,'a')])); K['ok '+shp]+=1
        except Exception as e: K[type(e).__name__+' '+str(e)[:110]]+=1
for k,c in K.most_common(12): print(c,k)
