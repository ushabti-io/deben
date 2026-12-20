import datetime as dt
def _field(s, lo, hi):
    vals=set()
    for part in s.split(","):
        step=1
        if "/" in part:
            part,st=part.split("/"); 
            if not st.isdigit() or int(st)==0: raise ValueError(s)
            step=int(st)
        if part=="*": a,b=lo,hi
        elif "-" in part:
            x,y=part.split("-")
            if not(x.isdigit() and y.isdigit()): raise ValueError(s)
            a,b=int(x),int(y)
        elif part.isdigit(): a=b=int(part); 
        else: raise ValueError(s)
        if a<lo or b>hi or a>b: raise ValueError(s)
        if "/" in s and part.isdigit(): b=hi
        vals|=set(range(a,b+1,step))
    return vals
def next_run(expr, after):
    f=expr.split()
    if len(f)!=5: raise ValueError(expr)
    mi=_field(f[0],0,59); hr=_field(f[1],0,23); dom=_field(f[2],1,31); mo=_field(f[3],1,12); dw=_field(f[4],0,7)
    if 7 in dw: dw.add(0)
    t=after.replace(second=0,microsecond=0)+dt.timedelta(minutes=1)
    for _ in range(366*24*60*5):
        cron_dw=(t.weekday()+1)%7
        if f[2]!="*" and f[4]!="*": dayok=t.day in dom or cron_dw in dw
        else: dayok=t.day in dom and cron_dw in dw
        if t.month in mo and dayok and t.hour in hr and t.minute in mi: return t
        t+=dt.timedelta(minutes=1)
    raise ValueError(expr)
