import csv, glob, os, collections
exec(open('fails.py').read().split('for m in sys.argv')[0])
rows=list(csv.reader(open('results.tsv'),delimiter='\t',quoting=csv.QUOTE_NONE))[1:]
on={r[0]:r for r in rows if r[1]=='on'}; off={r[0]:r for r in rows if r[1]=='off'}
def tot(d,i): return sum(int(r[i]) for r in d.values() if r[i].isdigit())
print('modules',len(on),'tests',tot(on,4),'failed',tot(on,5),'errors',tot(on,6),'skipped',tot(on,7))
print('rc', collections.Counter(r[2] for r in on.values()))
print('offrerun',len(off),'off failed',tot(off,5),'errors',tot(off,6))
new=[];also=[];offonly=[]
for m,r in on.items():
    if r[2] not in ('0','5'):
        n=m.replace('/','__')[:-3]
        a=get(f'logs/{n}.on.xml'); b=get(f'logs/{n}.off.xml')
        new+= [(n,k) for k in a if k not in b]; also+=[(n,k) for k in a if k in b]; offonly+=[(n,k) for k in b if k not in a]
        if not a: print('NO FAILURES PARSED',m,r)
print('caused by form',len(new),'in modules',len({n for n,_ in new}),'also off',len(also),'off only',offonly)
print('ALSO', also)
# forcing
tbl=[]; kinds=collections.Counter()
for m in on:
    n=m.replace('/','__')[:-3]
    for mode in ('on',):
        p=f'counts/{n}.{mode}'
        ev=[l.rstrip('\n').split('\t') for l in open(p)] if os.path.exists(p) else []
        forced={(t,s) for k,t,s in ev if k.startswith('forced')}
        rowst={(t,s) for k,t,s in ev if k=='lock_rows'}
        edge={t for k,t,s in ev if k=='ins_zanzibar_edge'}
        ref={t for k,t,s in ev if k=='ins_zanzibar_residue_ref'}
        unm={(t,s) for k,t,s in ev if k=='unmarked'}
        sets={(t,s) for k,t,s in ev if k=='lock_sets'}
        patched={s for k,t,s in ev if k=='patched'}
        tbl.append((m,len(forced),len(sets),len(rowst),len(edge),len(ref),len(unm),len(patched)))
with open('forcing.tsv','w') as f:
    f.write('module\tforced\tstores_written_as_sets\tstores_written_as_rows\ttests_inserting_edge_rows\ttests_inserting_residue_ref\tunmarks\tpatched_modules\n')
    for t in tbl: f.write('\t'.join(map(str,t))+'\n')
print('forced total',sum(t[1] for t in tbl),'sets',sum(t[2] for t in tbl),'modules with forced',sum(1 for t in tbl if t[1]))
print('modules with rows locks:')
for t in tbl:
    if t[3] or t[4] or t[5]: print('  ',t)
offm=[]
for m in off:
    n=m.replace('/','__')[:-3]; p=f'counts/{n}.off'
    ev=[l.split('\t')[0] for l in open(p)] if os.path.exists(p) else []
    offm.append(sum(k.startswith('forced') for k in ev))
print('off runs forced total',sum(offm),len(offm))
