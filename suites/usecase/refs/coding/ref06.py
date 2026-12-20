class CycleError(ValueError):
    def __init__(self, cycle): super().__init__(cycle); self.cycle=cycle
def topo_order(deps):
    nodes=set(deps)|{d for v in deps.values() for d in v}; g={n:list(deps.get(n,[])) for n in nodes}
    color={}; 
    def dfs(n,stack):
        color[n]=1; stack.append(n)
        for d in g[n]:
            if color.get(d)==1: i=stack.index(d); raise CycleError(stack[i:]+[d])
            if not color.get(d): dfs(d,stack)
        stack.pop(); color[n]=2
    for n in sorted(nodes):
        if not color.get(n): dfs(n,[])
    indeg={n:len(set(g[n])) for n in nodes}; rev={n:[] for n in nodes}
    for n in nodes:
        for d in set(g[n]): rev[d].append(n)
    ready=sorted(n for n in nodes if indeg[n]==0); out=[]
    import bisect
    while ready:
        n=ready.pop(0); out.append(n)
        for m in rev[n]:
            indeg[m]-=1
            if indeg[m]==0: bisect.insort(ready,m)
    return out
