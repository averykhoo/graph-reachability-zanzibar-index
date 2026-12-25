import json
X=('jo','js','jt','cf'); R={x:json.load(open(x+'-1.0.json')) for x in X}; B={x:json.load(open(x+'-1.0b.json'))['bytes'] for x in X}
n=lambda v:f'{v:,}'
def row(l,f): print('| '+l+' | '+' | '.join(str(f(R[x])) for x in X)+' |')
row('tuples',lambda r:n(r['tuples'])); row('node rows',lambda r:n(r['node_rows'])); row('node rows leaf',lambda r:n(r['node_rows_leaves']))
row('pairs',lambda r:n(r['total']['pairs']))
cats=[]
for x in X:
    for c in R[x]['categories']:
        if c not in cats: cats.append(c)
for c in cats: row(c,lambda r:n(r['categories'].get(c,{}).get('pairs',0)))
for c in cats: row('NODES '+c,lambda r:n(r['categories'].get(c,{}).get('nodes',0)))
row('leaf direct', lambda r:n(sum(v['direct'] for k,v in r['categories'].items() if k.startswith('leaf')))); row('leaf direct people', lambda r:n(sum(v['direct_people'] for k,v in r['categories'].items() if k.startswith('leaf'))))
row('no leaf people',lambda r:n(r['without_people_on_leaves'])); row('asked+groups',lambda r:n(r['asked_plus_groups']))
for k in ('people','stars','usersets','direct','direct_people','gt1'): row(k,lambda r:n(r['total'][k]))
row('counts',lambda r:r['path_counts']); 
for k in ('rows','user_star','anon_star','with_neg','neg','upos'): row('res '+k,lambda r:n(r['residue_total'][k]))
for k in ('shared_all_nodes','shared_no_leaves','shared_asked'):
    for q in ('nodes','sets','pairs','members','once','sets_for_50','sets_for_90','sets_for_99','median'): row(k+' '+q,lambda r:n(r[k][q]))
row('full states',lambda r:n(r['full_state_sets_used'])); row('roar bytes asked',lambda r:n(r['shared_bytes_asked'] or 0)); row('cpu/peak stage1',lambda r:(r['stage1_cpu'],))
for x in X:
    print(x,{k:v for k,v in R[x]['design_b'].items() if k in('ticket#can_view','ticket#can_edit')}, 'gt1 where',{k:v['gt1'] for k,v in R[x]['relations'].items() if v['gt1']>1000}, {k:(v['neg'],v['upos'],v['rows']) for k,v in R[x]['residues'].items() if v['rows']>20000})
    print('  shape',json.dumps(R[x]['shape']))
    print('  sets', {k:(v['repeat']['nodes'],v['repeat']['sets'],v['repeat']['pairs'],v['repeat']['members'],v['repeat']['once']) for k,v in R[x]['relations'].items() if v.get('repeat') and k in('ticket#can_view','ticket#can_edit','page#can_view','page#can_edit','page#can_manage_restrictions')})
for v in ('all','no people on leaves','asked only'):
    for o in ('load','bulk','random','project','similar'): print('|',v,'|',o,'|',' | '.join(f"{B[x][v+' | '+o]['by_subject']:.3f} + {B[x][v+' | '+o]['by_object']:.3f} = {B[x][v+' | '+o]['gb']:.3f} GB" for x in X),'|')
print({k:v['pairs'] for k,v in sorted(R['cf']['relations'].items(),key=lambda t:-t[1]['pairs'])[:14]})
