import sys; sys.path[:0] = ['/tmp/claude-0/s/625499367457/scratchpad/notes/fast-profile']
import mem; mem.install('rsj')
def pytest_unconfigure(config): print('MEM', dict(mem.STAT))
