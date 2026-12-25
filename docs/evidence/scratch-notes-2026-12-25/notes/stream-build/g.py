import tests.test_tk28_streaming_build as T, warnings
warnings.simplefilter('ignore')
from zanzibar.schema import parse_openfga_schema
try: parse_openfga_schema(T._MIXED)
except Exception as e: print(type(e),e)
