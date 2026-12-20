import time
from collections import OrderedDict
class TTLCache:
    def __init__(self, maxsize, ttl, clock=time.monotonic):
        self.maxsize=maxsize; self.ttl=ttl; self.clock=clock; self.d=OrderedDict()
    def _purge(self):
        now=self.clock()
        for k in [k for k,(v,e) in self.d.items() if e<=now]: del self.d[k]
    def get(self, key, default=None):
        self._purge()
        if key in self.d: self.d.move_to_end(key); return self.d[key][0]
        return default
    def set(self, key, value):
        self._purge()
        if key in self.d: del self.d[key]
        while len(self.d)>=self.maxsize: self.d.popitem(last=False)
        self.d[key]=(value,self.clock()+self.ttl)
    def __len__(self): self._purge(); return len(self.d)
    def __contains__(self, k): self._purge(); return k in self.d
