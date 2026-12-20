def dict_diff(old, new):
    out=[]
    def rec(a,b,p):
        if isinstance(a,dict) and isinstance(b,dict):
            for k in set(a)|set(b):
                q=f"{p}.{k}" if p else str(k)
                if k not in b: out.append((q,"removed",a[k],None))
                elif k not in a: out.append((q,"added",None,b[k]))
                else: rec(a[k],b[k],q)
        elif isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
            for i,(x,y) in enumerate(zip(a,b)): rec(x,y,f"{p}[{i}]")
        elif a!=b: out.append((p,"changed",a,b))
    rec(old,new,""); return sorted(out,key=lambda x:x[0])
