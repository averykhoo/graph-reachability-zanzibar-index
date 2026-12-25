import fp, statistics, time
x=[]
for i in range(400): x.append(fp.spin()*1e3); time.sleep(.005 if i%2 else 0)
x.sort(); print('min',x[0],'p1',x[4],'p10',x[40],'med',x[200],'p90',x[360],'max',x[-1])
a=[];
for i in range(2000):
    t=time.process_time(); a.append(t)
d=sorted({round((b-a_)*1e6,2) for a_,b in zip(a,a[1:])}); print('clock steps us',d[:4],d[-4:], time.get_clock_info('process_time'))
