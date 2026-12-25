import os,sys; w,form=sys.argv[1],sys.argv[2]; sys.argv=['b']; sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25')
import bench,psycopg2
c=psycopg2.connect('host=127.0.0.1 port=56131 user=postgres dbname=postgres'); c.autocommit=True; k=c.cursor(); n='t'+w.replace('-','')+form.replace('-','')
k.execute(f'create database {n}'); bench.probe.pg_copy(bench.base_of(w,form),bench.PGU+n)
k.execute(f'create database x{n[1:]} template {n}'); d=psycopg2.connect(f'host=127.0.0.1 port=56131 user=postgres dbname=x{n[1:]}'); d.autocommit=True; q=d.cursor()
for s in (bench.HERE/'composite_fk.sql').read_text().split(';'):
    s='\n'.join(l for l in s.splitlines() if not l.startswith('--'))
    if s.strip(): q.execute(s)
q.execute('vacuum analyze'); q.execute('checkpoint'); print(n)
