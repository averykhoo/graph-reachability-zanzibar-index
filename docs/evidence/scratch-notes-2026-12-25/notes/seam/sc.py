import pathlib,tempfile,os
from tests.test_tk349_scope_counts import *
from tests.test_tk349_scope_counts import _joins
d=pathlib.Path(tempfile.mkdtemp(dir=os.environ['TMPD']))
for i,(kw) in enumerate((dict(),dict(everyone=True,processor=OneAtATime),dict(processor=OneAtATime),dict(everyone=True))):
    (d/str(i)).mkdir(); print(kw,_joins(engine_for(d/str(i)),**kw))
