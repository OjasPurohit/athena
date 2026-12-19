"""Streaming synthetic training with disjoint time and source holdout."""
import argparse
import json
import math
from collections import deque
from pathlib import Path

import numpy as np
from sklearn import __version__
from sklearn.linear_model import SGDClassifier
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.preprocessing import StandardScaler

from ml.triage.adaptive import Adaptive, Prefix
from ml.triage.early import FEATURES, Frozen


def examples(seed, count, start, batch=4096):
    """Draw latent activity traits, never use identifiers as input variables."""
    rng=np.random.default_rng(seed)
    traits=rng.normal(size=2048)
    history=Adaptive()
    pending=deque()
    stamp=start
    for off in range(0,count,batch):
        n=min(count-off,batch)
        features=np.empty((n,len(FEATURES)))
        labels=np.empty(n,dtype=int)
        for i in range(n):
            stamp+=rng.exponential(2)
            while pending and pending[0][0]+60 < stamp:
                when,x,y=pending.popleft()
                history.learn(x,y,when+60)
            src=int(rng.integers(len(traits)))
            trait=traits[src]+rng.normal(scale=.6)
            delay=float(rng.lognormal(-.4*trait,1))
            success=int(rng.random()<.22)
            pos=int(rng.choice([2,3,4]))
            x=Prefix(stamp,src,delay,pos,success)
            _,features[i]=history.predict(x)
            # Stochastic outcomes share causes with the observable features.
            logit=-2.7+1.15*trait+.85*success+.35*math.sin(stamp*math.tau/86400)
            y=int(rng.random()<1/(1+math.exp(-logit)))
            labels[i]=y
            pending.append((stamp,x,y))
        yield features,labels,stamp


def train(seed,count,holdout,out):
    if min(count,holdout)<1000:
        raise ValueError("Use at least 1000 examples per partition")
    out=Path(out)
    out.mkdir(exist_ok=True,parents=True)
    scaler=StandardScaler()
    clf=SGDClassifier(loss="log_loss",random_state=seed,average=True,
                      learning_rate="invscaling",eta0=.03,power_t=.2)
    for X,_,_ in examples(seed,count,1704067200):
        scaler.partial_fit(X[:,:5])
    for X,y,last in examples(seed,count,1704067200):
        clf.partial_fit(scaler.transform(X[:,:5]),y,classes=[0,1])
    coef=clf.coef_[0]/scaler.scale_
    model=dict(features=FEATURES,weights=coef.tolist()+[0.]*(len(FEATURES)-5),
               intercept=float(clf.intercept_[0]-coef@scaler.mean_),
               training="synthetic only",seed=seed,examples=count,sklearn=__version__)
    # Intercept-only calibration on a separate synthetic seed. No test labels.
    logits,truth=[],[]
    for X,y,end in examples(seed+4,10000,last+86400):
        logits.extend(X[:,:5]@coef+model["intercept"])
        truth.extend(y)
    logits=np.asarray(logits)
    lo,hi=-30.,30.
    for _ in range(60):
        delta=(lo+hi)/2
        if np.mean(1/(1+np.exp(-logits-delta)))<np.mean(truth):
            lo=delta
        else:
            hi=delta
    model["intercept"]+=delta
    model.update(calibration_seed=seed+4,calibration_count=len(truth),offset=delta)
    path=out/"first_login.json"
    path.write_text(json.dumps(model,indent=2)+"\n")
    portable=Frozen(path)
    labels,scores=[],[]
    for X,y,_ in examples(seed+5,holdout,end+86400):
        expected=1/(1+np.exp(-clf.decision_function(scaler.transform(X[:,:5]))-delta))
        actual=[portable.predict(x) for x in X]
        np.testing.assert_allclose(actual,expected,atol=1e-10)
        scores.extend(actual)
        labels.extend(y)
    report=dict(seed=seed+5,synthetic_holdout=len(labels),positives=int(sum(labels)),
                prevalence=float(np.mean(labels)),average_precision=float(average_precision_score(labels,scores)),
                brier=float(brier_score_loss(labels,scores)),
                constant_brier=float(np.var(labels)))
    (out/"training.json").write_text(json.dumps(report,indent=2)+"\n")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--seed",type=int,default=19033)
    p.add_argument("--count",type=int,default=200000)
    p.add_argument("--holdout",type=int,default=25000)
    p.add_argument("--out",default="scratch/training")
    print(train(**vars(p.parse_args())))
