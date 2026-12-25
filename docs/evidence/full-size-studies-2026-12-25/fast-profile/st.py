import json,sys
for l in open(sys.argv[1]):
    r=json.loads(l)
    if len(sys.argv)>2 and f"{r['world']}/{r['kind']}/{r['step']}" not in sys.argv[2:]: continue
    print('\n##',r['world'],r['db'],r['code'],r['kind'],r['step'],'client',r['client'],'server',r['server'],'st',r['statements'])
    for x in r['st'][:18]: print('  ',x)
