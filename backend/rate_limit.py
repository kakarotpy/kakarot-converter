import math
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    reset: int


class IPRateLimiter:
    def __init__(self, window=60, max_clients=10000, clock=time.monotonic):
        self.window = window
        self.max_clients = max_clients
        self.clock = clock
        self.clients = OrderedDict()
        self.lock = threading.Lock()

    def check(self, address, limit=10):
        with self.lock:
            now = self.clock()
            cutoff = now - self.window
            while self.clients:
                oldest = next(iter(self.clients))
                if self.clients[oldest][-1] > cutoff:
                    break
                self.clients.popitem(last=False)
            stamps = self.clients.get(address)
            if stamps is None:
                if len(self.clients) >= self.max_clients:
                    oldest = next(iter(self.clients.values()))
                    return RateDecision(False, limit, 0, max(1, math.ceil(oldest[-1] + self.window - now)))
                stamps = deque()
                self.clients[address] = stamps
            while stamps and stamps[0] <= cutoff:
                stamps.popleft()
            if len(stamps) >= limit:
                return RateDecision(False, limit, 0, max(1, math.ceil(stamps[0] + self.window - now)))
            stamps.append(now)
            self.clients.move_to_end(address)
            return RateDecision(True, limit, limit - len(stamps), max(1, math.ceil(stamps[0] + self.window - now)))
