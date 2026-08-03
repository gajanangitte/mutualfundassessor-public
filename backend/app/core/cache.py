import time
from collections import OrderedDict
from threading import Lock

class TTLCache:
    """Simple TTL-based in-memory cache."""
    def __init__(self, maxsize: int = 1000, ttl_seconds: int = 3600):
        self._cache: OrderedDict = OrderedDict()
        self._timestamps: dict = {}
        self._maxsize = maxsize
        self._ttl = ttl_seconds
        self._lock = Lock()
    
    def get(self, key: str):
        with self._lock:
            if key in self._cache:
                if time.time() - self._timestamps[key] < self._ttl:
                    self._cache.move_to_end(key)
                    return self._cache[key]
                else:
                    del self._cache[key]
                    del self._timestamps[key]
        return None
    
    def set(self, key: str, value):
        with self._lock:
            if key in self._cache:
                del self._cache[key]
            elif len(self._cache) >= self._maxsize:
                oldest = next(iter(self._cache))
                del self._cache[oldest]
                del self._timestamps[oldest]
            self._cache[key] = value
            self._timestamps[key] = time.time()
    
    def clear(self):
        with self._lock:
            self._cache.clear()
            self._timestamps.clear()

# Global caches
fund_cache = TTLCache(maxsize=2000, ttl_seconds=3600)      # 1 hour
score_cache = TTLCache(maxsize=500, ttl_seconds=7200)       # 2 hours
sentiment_cache = TTLCache(maxsize=100, ttl_seconds=86400)  # 24 hours
