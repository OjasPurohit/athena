"""One writer, event-time order, bounded state. No ground-truth input fields."""
import math
import os
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from .budget import Policy
from .campaigns import CampaignIndex, tokens
from .detectors import Bank
from .features import Context, Prefix, digest


def priority(parts, weights=(.5,.25,.1,.15)):
    if len(weights)!=4 or min(weights)<0 or sum(weights)<=0:
        raise ValueError("invalid priority weights")
    return sum(a*b for a,b in zip(parts,weights))/sum(weights)


@dataclass
class Result:
    features: dict
    scores: dict
    tails: dict
    reasons: list
    parts: tuple
    priority: float
    p_value: float
    campaign: str | None
    latency: int | None
    seconds: float | None
    commands_at_flag: int | None
    count: int
    closed: bool
    start: float
    last: float
    swings: int


class Engine:
    def __init__(self,key=None,capacity=256,ttl=3600,external=False,bank=None,weights=(.5,.25,.1,.15)):
        self.ctx = Context(key or os.urandom(32))
        self.capacity,self.ttl = capacity,ttl
        self.active = OrderedDict()
        self.seen = OrderedDict()
        self.index = CampaignIndex()
        self.policy = Policy()
        self.bank = bank or Bank(external=external)
        self.weights = weights
        self.late = self.evicted = 0

    def ingest(self,sid,raw,at,day=None):
        if not math.isfinite(at):
            raise ValueError("invalid timestamp")
        token = digest(self.ctx.key,sid,at,*(str(raw.get(k,"")) for k in
                      ("eventid","message","username","password")))
        if token in self.seen:
            return None
        self.seen[token] = None
        if len(self.seen)>max(8192,64*self.capacity):
            self.seen.popitem(last=False)
        while self.active and at-next(iter(self.active.values()))[0].last>self.ttl:
            self.active.popitem(last=False)
            self.evicted += 1
        if sid not in self.active and len(self.active)>=self.capacity:
            self.active.popitem(last=False)
            self.evicted += 1
        state,old = self.active.get(sid,(None,None))
        if state is None:
            state = Prefix(at)
        if state.closed or at<state.last:
            self.late += 1
            return None
        state.update(raw,at,self.ctx)
        x = state.vector(self.ctx)
        # Dense initial prefixes, then time and event milestones. Counters still update on every row.
        milestone = state.n in (1,2,4,8,16,32,64) or state.closed
        if old and not milestone and at-old.last < .05:
            # Keep event delivery independent of scoring cadence. The previous
            # decision remains in force until the next scheduled inference.
            return replace(old, features=x, count=state.n, last=at)
        scores,tails,weights = self.bank.score(x)
        source = digest(self.ctx.key,str(raw.get("src_ip","")))
        cid,novelty = self.index.match(tokens(state,self.ctx.key),at,sid,source,commit=state.closed)
        # Training and empirical rank warm-up are distinct. Avoid calling cold quantiles probabilities.
        warm = "D6" in scores and len(self.bank.tails["D6"].values)>=32
        anomaly = scores["D6"] if warm else scores["B0"]
        interactive = max(0.,x["typed_fraction"])
        stage = min(1., .2*bool(x["discovery"])+.35*bool(x["execution"])+
                    .45*bool(x["persistence"] or x["evasion"])+.5*bool(x["download_execute"]))
        parts = anomaly,novelty,interactive,stage
        score = priority(parts,self.weights)
        if day is None:
            day = datetime.fromtimestamp(at,timezone.utc).date().isoformat()
        latency = old.latency if old else None
        seconds = old.seconds if old else None
        commands = old.commands_at_flag if old else None
        p,flag = self.policy.consider(score,day,latency is None)
        if flag:
            latency,seconds,commands = state.n,at-state.start,state.commands
        reasons = self.bank.explain(x,weights) if warm else self.bank.explain(x,model="B0")
        if novelty:
            reasons.append(("campaign_novelty","high" if novelty>=.5 else "low",self.weights[1]*novelty))
        if interactive:
            reasons.append(("typed_fraction","high",self.weights[2]*interactive))
        if stage:
            reasons.append(("stage","high",self.weights[3]*stage))
        swings = old.swings + int(abs(score-old.priority)>=.25) if old else 0
        result = Result(x,scores,tails,reasons,parts,score,p,cid,latency,seconds,commands,
                        state.n,state.closed,state.start,at,swings)
        self.active[sid] = state,result
        self.active.move_to_end(sid)
        timed = old and any(old.last-state.start < t <= at-state.start for t in (1,5,15,60))
        self.bank.fit_partial(x,sample=bool(milestone or timed))
        return result
