import sys, os; sys.path.insert(0, os.path.dirname(__file__)); os.environ['STARRY']='1'
import gen
def schema(rng):
    pos = ['[user, user:*, group:*#member, group#member]', '[user:*, group#member, folder#view]', '[user, group:*#member, folder:*#ed]' if False else '[user:*, group:*#member]']
    neg = ['[user, group#member]', '[user, group#adm, folder#rd]', '[user, user:*, group#member]']
    mem = rng.choice(['[user, group#member]', '[user, user:*, group#member] but not ban', '[user, group#member] and adm'])
    L = ['type user', 'type group', '  relations', '    define ban: [user]', '    define adm: [user, user:*, group#member]', f'    define member: {mem}']
    for t in ('folder', 'doc'):
        L += [f'type {t}', '  relations', '    define parent: [folder]' if t == 'folder' or rng.random() < .5 else '    define parent: [folder, folder:*]',
              f'    define rd: {rng.choice(pos)}', f'    define bl: {rng.choice(neg)}',
              f"    define ed: {rng.choice(['rd but not bl', '(rd or ed from parent) but not bl', 'rd and bl'])}",
              f"    define view: {rng.choice(['(ed or view from parent) but not bl', 'ed or (rd but not bl)', '(rd or view from parent) and rd', 'rd but not (bl but not ed)'])}",
              f"    define top: {rng.choice(['view but not (bl from parent)', 'rd from parent but not bl', 'view and (ed or rd from parent)'])}"]
    return '\n'.join(L) + '\n'
gen.schema = schema
if __name__ == '__main__': gen.main()
