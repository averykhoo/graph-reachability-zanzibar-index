import os; from sqlmodel import Session
from tests.dbengine import shared_engine
from tests.test_bitmap_ha import race,OK,SCHEMA,U_VIEWS_D,BitmapStore,Store,build_index
db=shared_engine(None,'x')
with Session(db) as s: BitmapStore(s,'s',schema=SCHEMA).add_tuple(*U_VIEWS_D)
print(race(db,lambda s:build_index(s,'s') and 'built','INSERT INTO zanzibar_store ',lambda s:BitmapStore(s,'s').remove_tuple(*U_VIEWS_D)))
with Session(db) as s: g=Store(s,'s'); print('graph check',g.check(*OK),'lag',g.lag(),'bitmap',BitmapStore(s,'s').check(*OK))
