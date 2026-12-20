import time
class TokenBucket:
    def __init__(self, rate, capacity, clock=time.monotonic):
        self.rate=rate; self.cap=capacity; self.clock=clock; self.tokens=float(capacity); self.t=clock()
    def _fill(self):
        now=self.clock(); self.tokens=min(self.cap,self.tokens+(now-self.t)*self.rate); self.t=now
    def _chk(self,n):
        if n<=0 or n>self.cap: raise ValueError(n)
    def try_acquire(self, n=1):
        self._chk(n); self._fill()
        if self.tokens>=n: self.tokens-=n; return True
        return False
    def wait_time(self, n=1):
        self._chk(n); self._fill(); return max(0.0,(n-self.tokens)/self.rate)
