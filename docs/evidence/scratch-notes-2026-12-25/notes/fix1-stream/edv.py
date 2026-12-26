p='formal/verify.sh'; s=open(p).read()
for a,b in (("now 40 modules","now 41 modules"),("collect WITH a DSN (1492)","collect WITH a DSN (1518)"),
("(919 + 132, by the green `postgres` CI job\n#                     on a9ecb46). The rest","(1254, by this phase run whole). The rest"),
("""#   all, measured), of which 132 held a PostgreSQL connection (this file alone, PostgreSQL 16.16).
""","""#   all, measured), of which 132 held a PostgreSQL connection (this file alone, PostgreSQL 16.16).
# RAISED again the same day by 26 more tests there, and to the measured count of one whole run of this
#   phase on PostgreSQL 16.16: 1514 passed, 4 skipped, 1254 held a connection (the old 1051 was a sum).
"""),("MIN_PG_ALL=1492","MIN_PG_ALL=1518"),("MIN_PG_ON_SERVER=1051","MIN_PG_ON_SERVER=1254")):
    assert s.count(a)==1,a; s=s.replace(a,b)
open(p,'w').write(s)
