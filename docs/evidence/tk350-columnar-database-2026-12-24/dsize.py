import duckdb,sys
from pathlib import Path
for w in ('300i','1000i','team'):
    src=f'/var/tmp/duckw/{w}/set.duckdb'; out=[]
    import shutil; shutil.copyfile(src,'/var/tmp/duckw/x.duckdb')
    c=duckdb.connect('/var/tmp/duckw/x.duckdb',config=dict(threads=1,memory_limit='1GB'))
    n=c.execute('select count(*) from node').fetchone()[0],c.execute('select count(*) from ent').fetchone()[0]
    for lab,q in (('pair only','select * from pair order by way,a,b'),):
        p=Path('/var/tmp/duckw/y.duckdb'); p.unlink(missing_ok=True); c.execute(f"attach '{p}' as y"); c.execute(f'create table y.pair as {q}'); c.execute('checkpoint y'); out.append((lab,p.stat().st_size))
        c.execute('create table y.ent as select * from ent'); c.execute('create table y.node as select * from node'); c.execute('checkpoint y'); out.append(('+names',p.stat().st_size))
        c.execute('detach y')
    c.close()
    print(w,'nodes,ents',n,out,'file',Path(src).stat().st_size)
