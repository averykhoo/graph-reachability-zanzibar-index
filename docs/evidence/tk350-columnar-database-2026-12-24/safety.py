"""DuckDB: two processes, kill -9. RUN evidence, not part of the repo."""
import subprocess, sys, time, os, signal, random, json
from pathlib import Path
import shutil
from benchmarks import columnar_db_probe as c
W=Path('/var/tmp/duckw/safe'); 
def child(code): return subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,timeout=60)
if sys.argv[1]=='lock':
    shutil.rmtree(W,ignore_errors=True); W.mkdir()
    import duckdb
    f=W/'x.duckdb'; con=duckdb.connect(str(f)); con.execute('create table t as select 1 a'); 
    for ro in (True,False):
        r=child(f"import duckdb; print(duckdb.connect({str(f)!r},read_only={ro}).execute('select * from t').fetchall())")
        print('second process, writer open, read_only',ro,':',r.stdout.strip() or r.stderr.strip().splitlines()[-1][:220])
    con.close()
    con=duckdb.connect(str(f),read_only=True)
    for ro in (True,False):
        r=child(f"import duckdb; print(duckdb.connect({str(f)!r},read_only={ro}).execute('select * from t').fetchall())")
        print('second process, reader open, read_only',ro,':',r.stdout.strip() or r.stderr.strip().splitlines()[-1][:220])
    con.close()
    con=duckdb.connect()
    try: print('quack', con.execute('install quack').fetchall(), con.execute('load quack').fetchall())
    except Exception as e: print('quack', str(e)[:300])
