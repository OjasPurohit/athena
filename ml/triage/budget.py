"""Empirical tail ranks under drift. These are not coverage guarantees."""
import math
from collections import deque

import numpy as np


class Tail:
    """Bounded exact weighted reference sample with an exponentially decaying kernel."""
    def __init__(self, size=512, half_life=128):
        self.values = deque(maxlen=size)
        self.weights = np.exp2(-np.arange(size)/half_life)

    def p(self, x):
        if not self.values:
            return 1.
        scores = np.fromiter(self.values, dtype=float)
        w = self.weights[:len(scores)]
        return float((1+w[scores >= x].sum())/(1+w.sum()))

    def update(self, x):
        self.values.appendleft(x)


class Policy:
    """Adaptive-conformal-style admission feedback plus a separate hard daily ceiling."""
    def __init__(self, target=20, expected=200, gain=.04):
        self.target, self.expected, self.gain = target, expected, gain
        self.alpha = min(.5, target/max(1, expected))
        self.day = None
        self.used = self.seen = 0
        self.tail = Tail()

    def consider(self, priority, day, eligible=True):
        if self.day is None or day > self.day:
            if self.seen:
                self.expected = max(1, .75*self.expected + .25*self.seen)
            self.day, self.used, self.seen = day, 0, 0
        p = self.tail.p(priority)
        if day != self.day or not eligible:
            return p, False
        self.seen += 1
        warm = len(self.tail.values) >= 32
        candidate = p <= self.alpha if warm else priority >= .65
        accepted = candidate and self.used < self.target
        self.used += int(accepted)
        rate = min(1., self.target/self.expected)
        self.alpha = max(0., min(1., self.alpha+self.gain*(rate-int(candidate))))
        self.tail.update(priority)
        return p, accepted


def alternative_cutoffs(scores, rate):
    """Historical quantile and exponential excess (GPD shape zero) approximation."""
    x = np.asarray(scores)
    if x.size < 32:
        return .5, .5
    q = float(np.quantile(x, 1-rate))
    u = float(np.quantile(x, .90))
    excess = x[x > u]-u
    evt = u + float(excess.mean())*math.log(.1/rate) if excess.size and rate < .1 else q
    return q, evt
