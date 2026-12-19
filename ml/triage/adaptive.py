"""Experimental first-login triage. No raw identifiers, contents or future events."""
import math
from collections import OrderedDict
from dataclasses import dataclass


@dataclass
class Evidence:
    last: float = 0.
    count: float = 0.
    hits: float = 0.

    def read(self, now, half_life):
        weight = math.exp2(-max(0., now-self.last)/half_life)
        return self.count*weight, self.hits*weight

    def update(self, now, outcome, half_life):
        n,h = self.read(now, half_life)
        self.last, self.count, self.hits = now, n+1, h+outcome


@dataclass(frozen=True)
class Prefix:
    at: float
    source: int   # local opaque key, never a numeric model feature
    delay: float
    position: int
    success: int

    def context(self):
        return self.success, self.position, math.floor(math.log2(1+10*self.delay))


class Adaptive:
    """Shrink sparse source/context evidence and discount stale history on disagreement.

    Predict before observing any outcome. Call learn only once, after the 60 s
    outcome window has fully elapsed, including for sessions never admitted.
    """
    def __init__(self, capacity=32768):
        self.capacity = capacity
        self.cells = OrderedDict()
        self.clock = -math.inf

    @staticmethod
    def groups(x):
        return (("prior",604800), (x.context(),86400),
                (x.source,604800), ((x.source,x.context()),21600),
                (("recent",x.source),1800))

    def advance(self, now):
        if now < self.clock:
            raise ValueError("Replay must follow event time")
        self.clock = now

    def predict(self, x):
        self.advance(x.at)
        vals = [self.cells[k].read(x.at,half) if k in self.cells else (0.,0.)
                for k,half in self.groups(x)]
        (n,h),(nc,hc),(ns,hs),(nj,hj),(nr,hr) = vals
        prior=(h+1)/(n+2)
        context=(hc+12*prior)/(nc+12)
        source=(hs+4*context)/(ns+4)
        joint=(hj+3*source)/(nj+3)
        recent=(hr+2*context)/(nr+2)
        # Weight recent evidence only when it has support. A disagreement
        # with long-term history increases its influence during behaviour shifts.
        weight=nr/(nr+5)*min(1.,.25+1.5*abs(recent-source))
        value=(1-weight)*joint+weight*recent
        phase=2*math.pi*(x.at%86400)/86400
        features=(math.log1p(x.delay),x.position,x.success,math.sin(phase),
                  math.cos(phase),math.log1p(ns),source,context,joint,recent,math.log1p(nr))
        return value,features

    def learn(self, x, outcome, now):
        if now < x.at+60 or outcome not in (0,1):
            raise ValueError("Need a mature binary outcome")
        self.advance(now)
        for key,half in self.groups(x):
            cell=self.cells.setdefault(key,Evidence())
            cell.update(now,outcome,half)
            self.cells.move_to_end(key)
            if len(self.cells)>self.capacity:
                self.cells.popitem(last=False)


class ReviewBudget:
    """Allocate limited places using historical score ranks and expected arrivals."""
    def __init__(self, limit, reference, expected):
        from bisect import bisect_left, bisect_right
        if limit < 1 or not len(reference) or expected <= 0:
            raise ValueError("Invalid budget, history or volume")
        self.ref=sorted(reference)
        self.bounds=(bisect_left,bisect_right)
        self.limit,self.expected=limit,expected
        self.seen=self.used=0

    def admit(self, score, fraction, tie):
        if not 0 <= fraction < 1 or not 0 <= tie < 1:
            raise ValueError("Invalid day fraction or tie break")
        self.seen+=1
        if self.used>=self.limit:
            return False
        left,right=self.bounds
        lo=left(self.ref,score)
        hi=right(self.ref,score)
        tail=(len(self.ref)-hi+(hi-lo)*tie)/len(self.ref)
        # A quarter-day prior limits the effect of the first few arrivals.
        rate=(.25*self.expected+self.seen)/(.25+fraction)
        remaining=1+rate*(1-fraction)
        accepted=tail <= (self.limit-self.used)/remaining
        self.used+=int(accepted)
        return accepted
