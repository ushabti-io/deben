def merge_sorted(*iterables, key=None):
    key=key or (lambda x:x); its=[iter(i) for i in iterables]; heads=[]
    for idx,it in enumerate(its):
        for x in it: heads.append([key(x),idx,x]); break
    while heads:
        best=min(heads,key=lambda h:(h[0],h[1])); yield best[2]
        for x in its[best[1]]: best[0]=key(x); best[2]=x; break
        else: heads.remove(best)
