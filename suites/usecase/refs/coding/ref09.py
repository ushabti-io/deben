import time, functools
def retry(attempts=3, base_delay=0.1, factor=2.0, exceptions=(Exception,), sleep=time.sleep):
    def deco(f):
        @functools.wraps(f)
        def w(*a, **k):
            for i in range(attempts):
                try: return f(*a, **k)
                except exceptions:
                    if i==attempts-1: raise
                    sleep(base_delay*factor**i)
        return w
    return deco
