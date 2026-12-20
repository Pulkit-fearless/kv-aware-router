"""Routing policies. Each one answers a single question: which replica gets this request?

Policies only see `Replica` state (in-flight count + prefix index), so the same code drives
both the live HTTP router and the discrete-event simulator.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from .prefix_index import PrefixIndex


@dataclass
class Replica:
    name: str
    index: PrefixIndex
    url: str = ""
    in_flight: int = 0
    routed: int = 0


class Policy:
    name = "base"

    def choose(self, replicas: list[Replica], hashes: list[bytes]) -> Replica:
        raise NotImplementedError


class RandomPolicy(Policy):
    name = "random"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def choose(self, replicas, hashes):
        return self.rng.choice(replicas)


class RoundRobinPolicy(Policy):
    name = "round_robin"

    def __init__(self):
        self.i = 0

    def choose(self, replicas, hashes):
        r = replicas[self.i % len(replicas)]
        self.i += 1
        return r


class LeastLoadP2CPolicy(Policy):
    """Power of two choices: sample 2 replicas, take the less loaded.

    Picking the global minimum makes every router instance herd onto the same cold replica;
    sampling two keeps almost all of the balancing benefit without the herd.
    """

    name = "least_load_p2c"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def choose(self, replicas, hashes):
        a, b = self.rng.sample(replicas, 2) if len(replicas) > 1 else (replicas[0], replicas[0])
        return a if a.in_flight <= b.in_flight else b


class CacheAwarePolicy(Policy):
    """Route to the replica holding the longest cached prefix -- "sticky until saturated".

    overload_threshold=None  -> pure sticky: always follow the cache, however hot that replica gets.
    overload_threshold=k     -> spill to the least-loaded replica once the cache-preferred one has
                                k more requests in flight than the least-loaded one.
    min_match_blocks         -> below this, the "hit" is not worth giving up load balance for.
    """

    def __init__(self, overload_threshold: int | None = 4, min_match_blocks: int = 1):
        self.overload_threshold = overload_threshold
        self.min_match_blocks = min_match_blocks
        self.name = "sticky" if overload_threshold is None else "cache_aware"
        self.spills = 0

    def choose(self, replicas, hashes):
        match = {r.name: r.index.match_blocks(hashes) for r in replicas}
        least_loaded = min(replicas, key=lambda r: (r.in_flight, -match[r.name]))
        best = max(replicas, key=lambda r: (match[r.name], -r.in_flight))
        if match[best.name] < self.min_match_blocks:
            return least_loaded
        if self.overload_threshold is not None and best.in_flight - least_loaded.in_flight >= self.overload_threshold:
            self.spills += 1
            return least_loaded
        return best


def make_policy(name: str, overload_threshold: int = 4, seed: int = 0) -> Policy:
    if name == "random":
        return RandomPolicy(seed)
    if name == "round_robin":
        return RoundRobinPolicy()
    if name == "least_load_p2c":
        return LeastLoadP2CPolicy(seed)
    if name == "sticky":
        return CacheAwarePolicy(overload_threshold=None)
    if name == "cache_aware":
        return CacheAwarePolicy(overload_threshold=overload_threshold)
    raise ValueError(f"unknown policy {name!r}")


POLICIES = ["random", "round_robin", "least_load_p2c", "sticky", "cache_aware"]
