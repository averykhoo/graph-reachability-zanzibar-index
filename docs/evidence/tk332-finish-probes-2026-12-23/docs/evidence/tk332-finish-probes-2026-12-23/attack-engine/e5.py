# E5 lookup_reverse-like: SQLite NULL semantic + own-lookup
from sqlalchemy import create_engine,text
a=create_engine('sqlite://').connect()
for ex in ('[]','[7]'): print(ex,a.execute(text("select NULL not in (select value from json_each(:x))"),{'x':ex}).scalar())
