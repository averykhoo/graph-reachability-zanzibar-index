import random, sys, drive, warnings
warnings.simplefilter('ignore')
def gen(r):
    k = {}
    def d(t, rel, *w): k[t, rel] = list(w); return f"[{', '.join(w)}]"
    objw = True; owc = {('hub','viewer')} if objw else set(); SU = 'hub:*' if not objw else 'user:*'; HU = ['hub#viewer'] if objw else ['hub:*#viewer']
    t = 'model\n  schema 1.1\ntype user\ntype team\n  relations\n    define member: ' + d('team','member','user','team#member') + '\n'
    t += 'type hub\n  relations\n    define viewer: ' + d('hub','viewer','user', *r.choice([[], ['user:*'], ['team#member']])) + '\n    define ban: ' + d('hub','ban','user', *r.choice([[], ['user:*']]))
    t += '\n    define own: ' + d('hub','own','user','team#member', *r.choice([[], ['user:*'], HU])) + '\n    define adm: own ' + r.choice(['but not','and','but not']) + ' ban\n'
    t += 'type space\n  relations\n    define up: ' + d('space','up','hub','hub:*') + '\n    define via: ' + d('space','via','hub') + '\n    define seen: viewer from up' + '\n    define r0: ' + d('space','r0','user',*HU, *r.choice([[],['user:*']]))
    t += '\n    define r1: r0 but not adm from via\n' if r.random() < .5 else '\n    define r1: adm from via or r0\n'
    t += 'type page\n  relations\n    define up: ' + d('page','up','space') + '\n    define r0: ' + d('page','r0','user',*HU) + '\n    define r1: r1 from up ' + r.choice(['or','and','but not']) + ' r0\n'
    names = {'team':['member'],'space':['r0','r1'],'page':['r0','r1'],'hub':['viewer','adm']}
    if 0: owc.add(('team','member'))
    return t, k, names, frozenset(owc)
drive.gen_schema = gen
old = drive.NAMES
drive.NAMES = lambda big: {**old(big), 'hub': ['h0','h1','H1']}
src = open(drive.__file__).read(); i = src.index("if __name__ == '__main__':")
exec(compile(src[i:].replace("if __name__ == '__main__':", 'if True:'), 'main', 'exec'), drive.__dict__)
