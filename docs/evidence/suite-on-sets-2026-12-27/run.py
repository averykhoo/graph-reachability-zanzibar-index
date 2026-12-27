import os, subprocess, sys, threading, time, glob, queue, xml.etree.ElementTree as ET
S = '/tmp/scratch/setcensus'
T = '/tmp/scratch/wt/setcensus'
P = '/root/.venvs/zanzibar/bin/python'
mods = sorted(glob.glob('tests/test_*.py', root_dir=T)) + sorted(glob.glob('formal/conformance/test_*.py', root_dir=T))
mods = [m for m in mods if not (m.endswith('test_tasktool.py') or any(x in m for x in ('test_tk334', 'test_tk363', 'test_tk362')))]
heavy = ['test_conformance_', 'test_hypothesis', 'test_matrix', 'test_wildcard_property', 'test_lookup_oracle', 'test_lookup_hypothesis',
         'test_tk349_', 'test_tk312', 'test_tk370', 'test_tk369', 'test_tk371', 'test_tk382', 'test_tk386', 'test_tk381', 'test_tk356',
         'test_tk367', 'test_tk368', 'test_tk365', 'test_tk366', 'test_processor', 'test_irrelevant', 'test_userdocs', 'test_tk28', 'test_residue']
def key(m):
    for i, h in enumerate(heavy):
        if h in m:
            return (i, -os.path.getsize(os.path.join(T, m)))
    return (len(heavy), -os.path.getsize(os.path.join(T, m)))
mods.sort(key=key)
RES = f'{S}/results.tsv'
done = set()
if os.path.exists(RES):
    done = {tuple(l.split('\t')[:2]) for l in open(RES)}
else:
    open(RES, 'w').write('module\tmode\trc\tseconds\ttests\tfailed\terrors\tskipped\tsummary\n')
q = queue.Queue()
for m in mods: q.put(m)
lock = threading.Lock()

def run(m, mode):
    name = m.replace('/', '__')[:-3] + '.' + mode
    env = dict(os.environ, PYTHONPATH=f'{S}/force:{T}:{T}/src', FS_MODE=mode, FS_OUT=f'{S}/counts/{name}')
    env.pop('ZANZIBAR_TEST_DSN', None)
    if os.path.exists(env['FS_OUT']): os.remove(env['FS_OUT'])
    xml = f'{S}/logs/{name}.xml'
    if os.path.exists(xml): os.remove(xml)
    t = time.time()
    with open(f'{S}/logs/{name}.log', 'w') as log:
        p = subprocess.Popen([P, '-m', 'pytest', m, '-q', '-rfEs', '-p', 'no:cacheprovider', f'--junitxml={xml}', '--durations=5'],
                             cwd=T, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rc = p.wait(timeout=2400)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, 9); p.wait(); rc = 'TIMEOUT'
    n = f = e = s = '?'
    try:
        su = ET.parse(xml).getroot()
        su = su if su.tag == 'testsuite' else su.find('testsuite')
        n, f, e, s = (su.get(k) for k in ('tests', 'failures', 'errors', 'skipped'))
    except Exception:
        pass
    last = (open(f'{S}/logs/{name}.log', errors='replace').read().strip().splitlines() or [''])[-1]
    with lock:
        open(RES, 'a').write(f'{m}\t{mode}\t{rc}\t{time.time()-t:.0f}\t{n}\t{f}\t{e}\t{s}\t{last[:200]}\n')
    return rc

def work():
    while True:
        try: m = q.get_nowait()
        except queue.Empty: return
        rc = None
        if (m, 'on') not in done:
            rc = run(m, 'on')
        else:
            rc = next(l.split('\t')[2] for l in open(RES) if l.startswith(f'{m}\ton\t'))
            rc = int(rc) if rc.lstrip('-').isdigit() else rc
        if rc not in (0, 5) and (m, 'off') not in done:
            run(m, 'off')

ws = [threading.Thread(target=work) for _ in range(2)]
for w in ws: w.start()
for w in ws: w.join()
open(f'{S}/DONE', 'w').write(f'{len(mods)}\n')
