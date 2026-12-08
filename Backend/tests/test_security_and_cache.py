from cache import TTLCache
from security import SlidingWindowRateLimiter


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_rate_limiter_blocks_then_recovers():
    clock = Clock()
    limiter = SlidingWindowRateLimiter(clock=clock)
    assert limiter.check("k", 2, 60) == 0
    assert limiter.check("k", 2, 60) == 0
    retry_after = limiter.check("k", 2, 60)
    assert 1 <= retry_after <= 60
    clock.now += 61
    assert limiter.check("k", 2, 60) == 0


def test_rate_limiter_keys_are_independent():
    limiter = SlidingWindowRateLimiter(clock=Clock())
    assert limiter.check("a", 1, 60) == 0
    assert limiter.check("b", 1, 60) == 0
    assert limiter.check("a", 1, 60) > 0


def test_rate_limiter_sweeps_idle_keys():
    clock = Clock()
    limiter = SlidingWindowRateLimiter(clock=clock)
    for index in range(10):
        limiter.check(f"key-{index}", 5, 10)
    clock.now += 1000
    for _ in range(limiter._SWEEP_EVERY):
        limiter.check("fresh", 10**9, 10)
    assert set(limiter._events) == {"fresh"}


def test_ttl_cache_expiry_and_lru_eviction():
    clock = Clock()
    cache: TTLCache[str] = TTLCache(clock=clock)
    cache.put("a", "1", ttl_seconds=10, max_size=2)
    cache.put("b", "2", ttl_seconds=10, max_size=2)
    assert cache.get("a") == "1"  # touching "a" makes "b" the eviction candidate
    cache.put("c", "3", ttl_seconds=10, max_size=2)
    assert cache.get("b") is None and cache.get("a") == "1" and cache.get("c") == "3"
    clock.now += 11
    assert cache.get("a") is None
    cache.put("d", "4", ttl_seconds=10, max_size=2)
    cache.invalidate("d")
    assert cache.get("d") is None
