"""Held-out admission with frozen detectors, event order and separate outcomes."""
from copy import deepcopy

import numpy as np

from ml.triage.budget import Policy
from ml.triage.engine import priority
from .prequential import _anomaly_score, _stage


def assess(test, bank, history, config):
    index = deepcopy(history)
    policy = Policy(target=20, expected=200)
    raw_policy = Policy(target=20, expected=200)
    warm = "D6" in bank.tails and len(bank.tails["D6"].values) >= 32
    decisions = []
    for session in test:
        row = {"id": session["id"], "event": None, "seconds": None,
               "uncapped_event": None, "swings": 0, "day": session["first_seen"][:10]}
        last = None
        for n, (at, features, tokens) in enumerate(session["trajectory"], 1):
            scores, tails, _ = bank.score(features, update=False)
            _, novelty = index.match(set(tokens), at, session["id"],
                                     session["source_index"], commit=False)
            score = priority((_anomaly_score(scores, tails, config, warm), novelty,
                              max(0., features["typed_fraction"]), _stage(features)),
                             config.weights)
            if last is not None and abs(last - score) >= .25:
                row["swings"] += 1
            last = score
            _, admitted = policy.consider(score, row["day"], row["event"] is None)
            if admitted:
                row.update(event=n, seconds=at - session["trajectory"][0][0])
            # Same threshold update, but no occupancy carried between decisions.
            raw_policy.used = 0
            _, uncapped = raw_policy.consider(score, row["day"], row["uncapped_event"] is None)
            if uncapped:
                row["uncapped_event"] = n
        decisions.append(row)
    return decisions


def summarize(decisions, final_ranking, uncapped=False):
    key = "uncapped_event" if uncapped else "event"
    top = sorted(final_ranking, key=lambda r: -r["priority"])[:20]
    top_ids = {r["id"] for r in top}
    positives = {r["id"] for r in final_ranking if r["label"] == 1}
    flags = [d for d in decisions if d[key] is not None]
    hits = sum(d["id"] in positives for d in flags)
    result = dict(day=decisions[0]["day"], sessions=len(decisions), positives=len(positives),
                  admitted=len(flags), misses=len(decisions)-len(flags),
                  true_admissions=hits, false_admissions=len(flags)-hits,
                  false_rate=(len(flags)-hits)/max(1, len(decisions)-len(positives)),
                  recall=hits/len(positives) if positives else None,
                  early_top20=sum(d["id"] in top_ids and d[key] < 4 for d in flags),
                  top_count=len(top_ids), swings=sum(d["swings"] > 0 for d in decisions),
                  median_event=float(np.median([d[key] for d in flags])) if flags else None)
    if not uncapped:
        result["median_seconds"] = float(np.median([d["seconds"] for d in flags])) if flags else None
    return result
