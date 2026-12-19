"""Compact, reproducible, aggregate-only Phase 4 outputs."""
import csv
import json
import shutil

import numpy as np

from .metrics import bootstrap_ci, paired_bootstrap_ci
from .observations import performance, scenario_check


def summary(results):
    keys = ("run_id", "seed", "bootstrap_seed", "environment", "evidence_level",
            "fixture_sha256", "protocol", "n_sessions", "positive_labels", "n_splits",
            "campaign_awareness", "clustering", "budget", "flag_latency")
    out = {k:results[k] for k in keys}
    full = results["cross_validation"]
    folds = full["folds"]
    out["ranking"] = full["aggregate"]["detectors"]
    out["days"] = [{
        "window":f["split"], "train":f["n_train"], "validation":f["n_validation_reserved"],
        "test":f["n_test"], "reference_scores":f["ensemble_reference_count"],
        "metrics":{name:dict(ap=row["average_precision"], precision_at_20=row["precision_at_k"].get("20"))
                   for name, row in f["metrics"].items()},
        "permuted_ap":f["label_permutation_control"]["average_precision"],
    } for f in folds]
    out["ablations"] = {
        name:{k:v["aggregate"]["detectors"].get(k, {}).get("average_precision_mean")
              for k in ("D1","D6","priority")}
        for name,v in results["ablations"].items()}
    out["paired"] = {}
    def compare(name, x, y):
        pairs = [(a,b) for a,b in zip(x,y) if a is not None and b is not None]
        if len(pairs) < 2:
            out["paired"][name] = None
            return
        left, right = zip(*pairs)
        out["paired"][name] = dict(days=len(pairs), mean=float(np.mean(np.subtract(left, right))),
                                    ci95=paired_bootstrap_ci(left, right))
    for metric, key in [("AP","ap"), ("P20","precision_at_20")]:
        compare("D1_minus_B1_"+metric, [d["metrics"].get("D1",{}).get(key) for d in out["days"]],
                [d["metrics"].get("B1",{}).get(key) for d in out["days"]])
    for name, model in results["ablations"].items():
        compare("D1_minus_"+name+"_AP", [d["metrics"].get("D1",{}).get("ap") for d in out["days"]],
                [f["metrics"].get("D1",{}).get("average_precision") for f in model["folds"]])
    out["admissions"] = {}
    for config, days in out["flag_latency"].items():
        total = lambda key: sum(d[key] for d in days)
        rows = [d for f in folds for d in f["prefix_report"]]
        if config == "no_prefix_training":
            rows = [d for f in results["ablations"][config]["folds"] for d in f["prefix_report"]]
        key = "uncapped_event" if config == "no_budget_control" else "event"
        flags = [d for d in rows if d[key] is not None]
        stats = dict(held_out=total("sessions"), admitted=total("admitted"),
                     unflagged=total("misses"), positives=total("positives"),
                     detected=total("true_admissions"), false_admissions=total("false_admissions"),
                     recall=total("true_admissions")/max(1,total("positives")),
                     false_rate=total("false_admissions")/max(1,total("sessions")-total("positives")),
                     early=total("early_top20"), top_count=total("top_count"),
                     early_share=total("early_top20")/total("top_count"),
                     swings=total("swings"), unused=sum(max(0,20-d["admitted"]) for d in days),
                     days_above_cap=sum(d["admitted"]>20 for d in days),
                     median_event=float(np.median([d[key] for d in flags])) if flags else None)
        if key=="event" and flags:
            stats["median_seconds"]=float(np.median([d["seconds"] for d in flags]))
        for metric in ("recall","false_rate","early_share"):
            values = [d["early_top20"]/d["top_count"] if metric=="early_share" else d[metric]
                      for d in days if metric=="early_share" or d[metric] is not None]
            if len(values)>1:
                stats[metric+"_day_mean"]=float(np.mean(values))
                stats[metric+"_day_ci95"]=bootstrap_ci(values)
        out["admissions"][config]=stats
    budget = out["budget"]
    target = budget["target"]
    for row in budget["daily"]:
        row["unused"]=max(0,target-row["adaptive"])
        row["violations"]=max(0,row["adaptive"]-target)
    for name in ("fixed_capped","percentile_capped","evt_capped"):
        compare("adaptive_minus_"+name+"_absolute_error",
                [abs(d["adaptive"]-target) for d in budget["daily"]],
                [abs(d[name]-target) for d in budget["daily"]])
    out["data_limits"] = "Synthetic generated family labels only. No human labels, public logs or live captures."
    return out


def export(results, sessions, source, paper):
    tables, figures = paper/"tables", paper/"figures"
    for d in (tables, figures):
        d.mkdir(exist_ok=True, parents=True)
    out = summary(results)
    out["offline_scenarios"] = scenario_check(results["seed"])
    out["engine"] = performance(sessions)
    for name in ("cross_validation.csv", "ablations.csv"):
        if (source/"tables"/name).resolve() != (tables/name).resolve():
            shutil.copyfile(source/"tables"/name,tables/name)
    def write(name, rows):
        with (tables/name).open("w", newline="", encoding="utf8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    write("admissions.csv", [dict(policy=name, **r)
          for name,days in out["flag_latency"].items() for r in days])
    write("budget_drift.csv", out["budget"]["daily"])
    write("day_scores.csv", [dict(day=d["window"]["test_start"][:10], detector=k, **v)
                              for d in out["days"] for k,v in d["metrics"].items()])
    (tables/"phase4.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n", encoding="utf8")
    from .figures import render
    render(out, figures)
    return out
