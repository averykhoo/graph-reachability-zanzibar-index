import fp, psycopg2
for w in ('300i','1000i','conf'):
    c=psycopg2.connect('host=127.0.0.1 port=56011 user=postgres dbname=postgres'); c.autocommit=True; k=c.cursor(); n='t'+w
    k.execute(f'create database {n}'); fp.probe.pg_copy(fp.base_of(w), fp.PGU+n); k.execute(f'create database x{w} template {n}'); c.close(); print(w)
