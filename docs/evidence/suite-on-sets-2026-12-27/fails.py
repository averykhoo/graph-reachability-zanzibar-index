import sys, glob, os, re, xml.etree.ElementTree as ET
def get(path):
    out={}
    if not os.path.exists(path): return out
    for tc in ET.parse(path).getroot().iter('testcase'):
        for c in tc:
            if c.tag in ('failure','error'):
                text=c.text or ''
                es=[l[1:].strip() for l in text.splitlines() if l.startswith('E ')]
                loc=re.findall(r'^((?:tests|formal|src)\S+?:\d+)',text,re.M)
                out[tc.get('name')]=((es[0] if es else c.get('message','').splitlines()[0])[:170], loc[-1] if loc else '')
    return out
for m in sys.argv[1:]:
    on=get(f'logs/{m}.on.xml'); off=get(f'logs/{m}.off.xml')
    print(f'== {m}: on {len(on)} off {len(off)}')
    for k,v in on.items():
        print(('  [ALSO-OFF] ' if k in off else '  ')+k[:90], '|', v[0], '|', v[1])
    for k in off:
        if k not in on: print('  [OFF-ONLY]',k)
