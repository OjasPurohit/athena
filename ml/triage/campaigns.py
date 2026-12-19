"""Fixed-capacity behavioral LSH. No network addresses participate in matching."""
import math
from collections import OrderedDict, defaultdict
from dataclasses import dataclass

import numpy as np

from .features import digest

_rng = np.random.default_rng(2026)
_A = _rng.integers(1, 2**63, 48, dtype=np.uint64) | np.uint64(1)
_B = _rng.integers(1, 2**63, 48, dtype=np.uint64)


def tokens(state, key):
    result = set()
    for family, values in (("client", state.client.values()), ("pair", state.pairs),
                           ("order", state.shingles), ("script", state.scripts)):
        result.update(digest(key, family, v) for v in values)
    if result:
        result.update(digest(key, "timing", i, int(4*c/max(1,state.n-1)))
                      for i, c in enumerate(state.hist) if c)
    return result


def signature(items):
    values = np.asarray(list(items), dtype=np.uint64)
    return (values[:, None]*_A+_B).min(axis=0)


def bands(sig):
    return [(offset, sig[offset:offset+3].tobytes()) for offset in range(0, len(sig), 3)]


class Distinct:
    """64-register HyperLogLog for estimated distinct sources."""
    def __init__(self):
        self.reg = bytearray(64)

    def add(self, h):
        self.reg[h & 63] = max(self.reg[h & 63], 59-(h >> 6).bit_length())

    def estimate(self):
        raw = .709 * 64**2/sum(2.**-r for r in self.reg)
        zeros = self.reg.count(0)
        return 64*math.log(64/zeros) if zeros and raw <= 160 else raw


@dataclass
class Cluster:
    sig: np.ndarray
    first: float
    last: float
    size: int
    sources: Distinct


class CampaignIndex:
    def __init__(self, capacity=512, ttl=86400, threshold=.55):
        self.limit, self.ttl, self.threshold = capacity, ttl, threshold
        self.groups = OrderedDict()
        self.buckets = defaultdict(set)
        self.evicted = 0

    def _drop(self):
        cid, group = self.groups.popitem(last=False)
        for band in bands(group.sig):
            self.buckets[band].remove(cid)
            if not self.buckets[band]:
                del self.buckets[band]
        self.evicted += 1

    def match(self, items, at, sid, source, commit=True):
        while self.groups and at-next(iter(self.groups.values())).last > self.ttl:
            self._drop()
        if not items:
            return None, 0.
        sig = signature(items)
        keys = bands(sig)
        candidates = set().union(*(self.buckets.get(k, ()) for k in keys))
        similarity, cid = max(((float(np.mean(self.groups[k].sig == sig)), k)
                               for k in candidates), default=(0., None))
        if cid is None or similarity < self.threshold:
            cid = "cmp-" + sid
            if commit and cid not in self.groups:
                if len(self.groups) >= self.limit:
                    self._drop()
                self.groups[cid] = Cluster(sig, at, at, 0, Distinct())
                for k in keys:
                    self.buckets[k].add(cid)
            novelty = 1.
        else:
            g = self.groups[cid]
            novelty = .5*(1-similarity)+.25*math.exp(-max(0,at-g.first)/3600)+.25/(1+g.size)
        if commit:
            g = self.groups[cid]
            g.last = max(g.last, at)
            g.size += 1
            g.sources.add(source)
            self.groups.move_to_end(cid)
        return cid, novelty
