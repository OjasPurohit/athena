"""Run python -m eval.field --download for the full pinned, offline-after-fetch replay."""
import argparse
from collections import deque
from pathlib import Path
import csv
import json
import math

import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ml.triage.adaptive import Adaptive, Prefix, ReviewBudget
from ml.triage.early import FEATURES
from .datasets import datasets

SEED=19032
CAP=20


def stream(rows, target=5):
    model=Adaptive()
    waiting=deque()
    x=np.empty((len(rows),len(FEATURES)))
    score=np.empty(len(rows))
    for i,row in enumerate(rows):
        prefix=Prefix(*row[:5])
        # Every scheduled signal has the same delay, so FIFO is chronological.
        while waiting and waiting[0][0] < prefix.at:
            when,previous,y=waiting.popleft()
            model.learn(previous,y,when)
        score[i],x[i]=model.predict(prefix)
        waiting.append((prefix.at+60,prefix,row[target]))
    return x,score


def score_models(X,y,train,adaptive):
    predictions={"Adaptive":adaptive,"SourceRate":X[:,6]}
    models = {
        "Logistic": make_pipeline(StandardScaler(),LogisticRegression(max_iter=400)),
        "Forest": RandomForestClassifier(n_estimators=64, min_samples_leaf=10,max_depth=12,
                                          n_jobs=2,random_state=SEED),
        "Isolation": IsolationForest(n_estimators=64,random_state=SEED,n_jobs=2),
    }
    for key,model in models.items():
        if key=="Isolation":
            model.fit(X[train])
            pred=-model.score_samples(X)
        elif len(np.unique(y[train]))<2:
            # No positive examples in the training period. Do not report a fitted model.
            continue
        else:
            model.fit(X[train],y[train])
            pred=model.predict_proba(X)[:,1]
        predictions[key]=pred
    return predictions


def evaluate(name,rows,target,task):
    times=np.array([r[0] for r in rows])
    y=np.array([r[target] for r in rows],dtype=int)
    days=(times//86400).astype(int)
    calendar=np.unique(days)
    cut=max(2,math.ceil(.30*len(calendar)))
    # Exclude the final minute from fitting, even if the next day begins with a gap.
    train=times+60 < calendar[cut]*86400
    X,adaptive=stream(rows,target)
    scores=score_models(X,y,train,adaptive)
    if task=="engagement":
        from ml.triage.early import Frozen
        frozen=Frozen()
        scores["SyntheticML"]=np.fromiter((frozen.predict(x) for x in X),dtype=float)
    daily=[]
    rng=np.random.default_rng(SEED)
    for i in range(cut,len(calendar)):
        day=calendar[i]
        a,b=np.searchsorted(days,[day,day+1])
        start=np.searchsorted(days,calendar[max(0,i-5)])
        expected=(a-start)/min(i,5)
        labels=y[a:b]
        tie=rng.random(b-a)
        for key,all_scores in {**scores,"FIFO":None,"Random":None}.items():
            if key=="FIFO":
                flags=np.arange(b-a)<CAP
                order=np.arange(b-a)
                ap=None
            else:
                if key=="Random":
                    flags=np.array([False]*(b-a))
                    # Uniform random order is a retrospective reference only.
                    order=np.argsort(tie)
                    ap=None
                else:
                    values=all_scores[a:b]
                    gate=ReviewBudget(CAP,all_scores[start:a],expected)
                    flags=np.fromiter((gate.admit(float(s),(t%86400)/86400,u)
                                       for s,t,u in zip(values,times[a:b],tie)),dtype=bool)
                    order=np.lexsort((tie,-values))
                    ap=float(average_precision_score(labels,values)) if labels.sum() else None
            daily.append(dict(dataset=name,task=task,day_index=i+1,model=key,n=int(b-a),
                              positives=int(labels.sum()),reviews=int(flags.sum()),
                              hits=int(labels[flags].sum()),top_hits=int(labels[order[:CAP]].sum()),
                              top_slots=min(CAP,int(b-a)),ap=ap))
    return daily,dict(active_days=len(calendar),warmup_days=cut,fit=int(train.sum()),
                      fit_positives=int(y[train].sum()),eligible=len(rows))


def summarize(daily):
    result={}
    for name in sorted(set(r["model"] for r in daily)):
        block=[r for r in daily if r["model"]==name]
        s={k:sum(r[k] for r in block) for k in ("n","positives","reviews","hits","top_hits","top_slots")}
        aps=[r["ap"] for r in block if r["ap"] is not None]
        s.update(mean_day_ap=float(np.mean(aps)) if aps else None,ap_days=len(aps),
                 precision=s["hits"]/s["reviews"] if s["reviews"] else None,
                 recall=s["hits"]/s["positives"] if s["positives"] and s["reviews"] else None)
        if name=="Random":
            for k in ("reviews","hits"):s[k]=None
        else:
            ours=[r for r in daily if r["model"]=="Adaptive"]
            delta=np.array([a["hits"]-b["hits"] for a,b in zip(ours,block)])
            s["adaptive_day_wins_ties_losses"]=[int((delta>0).sum()),int((delta==0).sum()),int((delta<0).sum())]
        result[name]=s
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download",action="store_true")
    parser.add_argument("--out",type=Path,default=Path("research/field"))
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    summary={}
    records=[]
    for name,total,rows in datasets(args.download):
        for idx,task in [(5,"engagement"),(6,"downstream")]:
            if idx==6 and not any(r[6] for r in rows):
                continue
            key=name+"_"+task
            daily,info=evaluate(name,rows,idx,task)
            records.extend(daily)
            summary[key]=dict(sessions=total,**info,models=summarize(daily))
            print(key,info,[(m,r["hits"],r["reviews"],r["top_hits"]) for m,r in
                             summary[key]["models"].items()],flush=True)
    with (args.out/"daily.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=records[0],lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    (args.out/"results.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    main()
