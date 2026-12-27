"""Bytes and rows of the reverse index over the residues (TK-382): ``python sizes.py DB``."""
import sqlite3
import sys

c = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro', uri=True)
for table in ('zanzibar_residue_ref', 'zanzibar_residue_by_subject', 'zanzibar_residue_star',
              'zanzibar_residue'):
    names = [n for n, in c.execute("select name from sqlite_master where tbl_name = ?", (table,))]
    if not names:
        print(table, 'absent')
        continue
    rows = c.execute(f'select count(*) from {table}').fetchone()[0]
    size = sum(c.execute('select coalesce(sum(pgsize), 0) from dbstat where name = ?', (n,))
               .fetchone()[0] for n in names)
    print(f'{table}: {rows} rows, {size / 1e6:.3f} MB ({len(names)} b-trees)')
