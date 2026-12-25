p='benchmarks/closure_sets_scale.py'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("""    if orc:
        from oracle""","""    # every relation of the type, asked for alone: the cost has to follow the answers, not the site
    people = r.sample(sorted(set(users)), 15); q0 = C.dec_out; seen = [0]
    def dec(b): seen[0] += 1; return q0(b)
    C.dec_out = dec; far = []; cells = []
    for p in rel:
        L = []
        for u in people:
            s2.expunge_all(); n[0] = seen[0] = 0; c, v = time.process_time(), srv(); got, ev = idx._forward_names('...', 'user', u, ot, p); L.append((len(got), (time.process_time() - c) * 1e3, (srv() - v) * 1e3, n[0], seen[0]))
            if len(far) < 400 and u in people[:4]: far.append((u, p, got))
        L.sort(); m = L[7]; cells.append([p, m[0], round(st_median(x[1] for x in L), 2), round(sum(x[2] for x in L) / 15, 2), m[3], m[4], L[0][0], L[-1][0]])
    C.dec_out = q0
    say('what can X see, one relation at a time', people=15, columns='relation, answers (median), client ms (median), server ms (mean), statements and bodies decoded for the median person, fewest and most answers', rows=cells)
    bad = sum(got != {nm for _, nm, _ in bs.result_keys(bs.lookup('...', 'user', u, object_type=ot, relation=p))} for u, p, got in far); say('the same against the roaring engine', lookups=len(far), empty=sum(not g for _, _, g in far), different=bad)
    # a group's members as the subject: this goes through the shipped code that reads everything the group reaches
    grp = s2.execute(text("select name from zanzibar_node where store_id='s' and type='group' and predicate='member' and wildcard='' order by id limit 200")).scalars().all(); L = []
    for g in r.sample(grp, min(15, len(grp))): c = time.process_time(); got = idx._forward_names('member', 'group', g, ot, rel[0]); L.append((round((time.process_time() - c) * 1e3, 1), len(idx.idx.reach().out(idx.idx.resolve_node_ids([('member', 'group', g, '')]).popitem()[1])), len(got[0])))
    say('what can a group see, one relation', relation=rel[0], median=sorted(L)[len(L) // 2], most=max(L), columns='client ms, nodes the group reaches, answers')
    if orc:
        from oracle""")
R("import itertools, json,","from statistics import median as st_median\nimport itertools, json,")
open(p,'w').write(s)
