"""Phase 3 engineering checks on generated telemetry only, no network or labels in models."""
import json
import platform
import time
import tracemalloc
from datetime import datetime, timezone
from importlib.metadata import version

import numpy as np
import psutil
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score

from .budget import Policy, alternative_cutoffs
from .campaigns import CampaignIndex, tokens
from .detectors import Bank
from .engine import Engine, priority
from .features import Context, Prefix

SEED = 712
KEY = b"public-test-fixtures"
rng = np.random.default_rng(SEED)


def series(i, at, family, variation):
    # Abstract test identifiers, no authentication or executable scenario.
    for j in range(7):
        at += variation*(1+(j%3)*.17)
        row = {"eventid":"cowrie.login.failed", "username":f"label-{family}-{j%4}",
               "password":f"opaque-{family}-{j}", "version":f"client-{family}",
               "hassh":f"fixture-{family}", "src_ip":f"fixture-{i}"}
        if j==4 and family%2:
            row["eventid"] = "cowrie.login.success"
        if j==5 and family%2:
            row = {"eventid":"cowrie.command.input","input":("date","pwd","ls")[i%3]}
        if j==6:
            row = {"eventid":"cowrie.session.closed"}
        yield at,row


def measure(fn):
    tracemalloc.start()
    before = time.perf_counter()
    labels = fn()
    elapsed = time.perf_counter()-before
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return labels,dict(seconds=elapsed,peak_python_bytes=peak)


def clustering():
    ctx = Context(KEY)
    points,user_sets = [],[]
    for i in range(180):
        state = Prefix(0)
        for at,row in series(i,0,i%12, .5+(i%5)*.15):
            if "username" in row:
                row["username"]=f"shared-{i%3}-{row['username'][-1]}"
            if i%7==0:
                row.pop("version",None)
            state.update(row,at,ctx)
        points.append(tokens(state,KEY))
        user_sets.append(state.users)

    def exact(data):
        distances = np.array([[1-len(a&b)/len(a|b) for a in data] for b in data])
        return AgglomerativeClustering(n_clusters=None,distance_threshold=.45,linkage="average",
                                       metric="precomputed").fit_predict(distances)
    def approximate():
        index = CampaignIndex()
        return [index.match(point,i,str(i),i)[0] for i,point in enumerate(points)]
    ref,full = measure(lambda:exact(points))
    approx,sketch = measure(approximate)
    users,base = measure(lambda:exact(user_sets))
    def compare(pred,stats):
        return dict(stats,clusters=len(set(pred)),ari=adjusted_rand_score(ref,pred),
                    nmi=normalized_mutual_info_score(ref,pred))
    return dict(n=len(points),exact=dict(full,clusters=len(set(ref))),
                lsh=compare(approx,sketch),username_jaccard=compare(users,base))


def drift():
    policy = Policy(target=10,expected=200)
    previous = []
    result = []
    for day in range(8):
        values = rng.beta(2,8,200) if day<4 else rng.beta(5,5,200)
        percentile,evt = alternative_cutoffs(previous[-400:],.05)
        used = demand = 0
        for v in values:
            alpha = policy.alpha
            warm = len(policy.tail.values)>=32
            p,flag = policy.consider(float(v),day)
            demand += int(p<=alpha if warm else v>=.65)
            used += int(flag)
        counts = {name:int((values>=threshold).sum()) for name,threshold in
                  (("fixed",.5),("percentile",percentile),("evt",evt))}
        result.append(dict(day=day,adaptive=used,adaptive_uncapped=demand,**counts,
                           **{k+"_capped":min(10,v) for k,v in counts.items()}))
        previous.extend(values)
    return dict(target=10,per_day=200,shift_day=4,daily=result,
                mean_absolute_error={k:float(np.mean([abs(r[k]-10) for r in result]))
                                     for k in result[0] if k!="day"})


def perturb(bank,vectors):
    top,random = [],[]
    for x in vectors:
        a=bank.array(x)
        score,importance = bank.d1.score(a)
        valid = np.flatnonzero(a!=bank.mid)
        if not len(valid):
            continue
        ranked=bank.explain(x,importance)
        if not ranked:
            continue
        idx=bank.names.index(ranked[0][0])
        for dest,i in ((top,idx),(random,rng.choice(valid))):
            b=a.copy()
            b[i]=bank.mid[i]
            dest.append(abs(score-bank.d1.score(b)[0]))
    return dict(n=len(top),mean_top_change=float(np.mean(top)),
                mean_random_change=float(np.mean(random)),
                top_wins=float(np.mean(np.array(top)>random)))


def stream():
    # Select the D1 tree count on an earlier time block by rank stability against a larger forest.
    from scipy.stats import spearmanr
    ctx=Context(KEY)
    data=[]
    for i in range(50):
        p=Prefix(i*90)
        for at,row in series(i,i*90,i%8,float(rng.uniform(.1,5))):
            p.update(row,at,ctx)
            data.append(p.vector(ctx))
    from .detectors import Paths
    X=np.array([list(x.values()) for x in data])
    correlations={}
    def predictions(n):
        f=Paths(X[:128],n,SEED)
        return [f.score(x)[0] for x in X[128:]]
    ref=predictions(96)
    for n in (24,48):
        correlations[n]=float(spearmanr(ref,predictions(n)).statistic)
    chosen=max(correlations,key=correlations.get)
    bank=Bank(seed=SEED,trees=chosen)
    e=Engine(key=KEY,capacity=64,ttl=86400,bank=bank)
    e.index=CampaignIndex(capacity=32)
    proc=psutil.Process()
    rss,latency,final,vectors=[],[],[],[]
    for i in range(3100):
        family=i%10 if i%11 else 10+i
        for at,row in series(i,5000+i*45,family,float(rng.uniform(.1,4))):
            begin=time.perf_counter()
            r=e.ingest(str(i),row,at,day=i//100)
            if i>=100:
                latency.append(1e3*(time.perf_counter()-begin))
        if i>=100:
            final.append(r)
            if i%10==0:
                vectors.append(r.features)
        if (i+1)%150==0:
            rss.append(proc.memory_info().rss)
    assert len(e.active)<=64 and len(e.index.groups)<=32 and len(e.seen)<=8192
    admitted=[r for r in final if r.latency is not None]
    top=sorted(final,key=lambda r:r.priority,reverse=True)[:100]
    weights={}
    for w in ((.5,.25,.1,.15),(.7,.1,.1,.1),(.3,.5,.1,.1)):
        ordered=sorted(final,key=lambda r:priority(r.parts,w),reverse=True)[:100]
        weights[str(w)]=len({id(r) for r in ordered}&{id(r) for r in top})/100
    hit=[r for r in top if r.commands_at_flag is not None and r.commands_at_flag<1]
    return dict(validation=dict(seed=SEED,rank_agreement=correlations,trees=chosen),
                input_events=21700,observed_sessions=len(final),warmup_sessions=100,
                sessions_per_simulated_day=100,daily_cap=20,
                final_five_rss_range=max(rss[-5:])-min(rss[-5:]),
                median_ms=float(np.median(latency)),p95_ms=float(np.quantile(latency,.95)),
                rss_every_150_sessions=rss,active=len(e.active),campaigns=len(e.index.groups),
                seen=len(e.seen),evictions=e.evicted,bucket_count=len(e.index.buckets),
                admitted=len(admitted),admitted_before_first_command_in_top100=len(hit),
                median_events=float(np.median([r.latency for r in admitted])) if admitted else None,
                median_seconds=float(np.median([r.seconds for r in admitted])) if admitted else None,
                sessions_with_quarter_point_swing=sum(bool(r.swings) for r in final),
                top100_overlap=weights,perturbation=perturb(bank,vectors))


if __name__=="__main__":
    started=time.perf_counter()
    result=dict(source="SYNTHETIC ONLY",seed=SEED,utc=datetime.now(timezone.utc).isoformat(),
                platform=platform.platform(),python=platform.python_version(),
                dependencies={k:version(k) for k in ("numpy","scikit-learn","scipy","psutil")},
                clusters=clustering(),budgets=drift(),prefixes=stream())
    result["elapsed_seconds"]=time.perf_counter()-started
    print(json.dumps(result,indent=2,allow_nan=False))
