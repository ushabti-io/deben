import re
def _sub(v, env):
    out=""; i=0
    while i<len(v):
        if v.startswith("$$",i): out+="$"; i+=2
        elif v.startswith("${",i):
            j=v.index("}",i); body=v[i+2:j]
            if ":-" in body: n,d=body.split(":-",1); out+=env.get(n,d)
            else:
                if body not in env: raise KeyError(body)
                out+=env[body]
            i=j+1
        else: out+=v[i]; i+=1
    return out
def load_config(text, env):
    res={}; sec=""
    for line in text.splitlines():
        s=line.strip()
        if not s or s[0] in "#;": continue
        m=re.fullmatch(r"\[(.+)\]",s)
        if m: sec=m.group(1).strip(); res.setdefault(sec,{}); continue
        if "=" not in s: raise ValueError(line)
        k,v=s.split("=",1); res.setdefault(sec,{})[k.strip()]=_sub(v.strip(),env)
    return res
