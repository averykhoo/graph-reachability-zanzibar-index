import re
p='/tmp/claude-0/s/625499367457/scratchpad/notes/fast-schema/confw.py'; s=open(p).read()
s=s.replace("if code != 'now': import step3; step3.install(code)","if code != 'now': import step3; step3.install(code)\nif os.environ.get('FUSE'): import fuse; fuse.install()\nSCH=os.environ.get('SCHEMA','tests/fga_schemas/confluence.fga')")
s=s.replace("S = open('tests/fga_schemas/confluence.fga').read()","S = open(SCH).read()")
a=s.index("def digest():"); b=s.index("for name, ops in")
s=s[:a]+"import bench; q0=lambda s: [tuple(x) for x in sess.connection().exec_driver_sql(s).fetchall()]\ndef digest():\n    x=bench.answers(q0); sess.commit(); return x\nq=lambda x: sess.connection().exec_driver_sql(x).scalar(); print('  size', dict(edges=q('select count(*) from zanzibar_edge'), nodes=q('select count(*) from zanzibar_node'), derived=q('select count(*) from zanzibar_edge where derived'), residues=q('select count(*) from zanzibar_residue'), refs=q('select count(*) from zanzibar_residue_ref')), digest(), flush=True)\n"+s[b:]
open(p,'w').write(s)
