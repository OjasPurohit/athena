"""Named fields shared by the manuscript, its evidence map and both renderers."""
from pathlib import Path
import csv
import json

ROOT=Path(__file__).resolve().parent
TABLES=ROOT/"tables"


def read(root=ROOT):
    return json.loads((root/"tables"/"phase4.json").read_text(encoding="utf8"))


def check(r):
    with (TABLES/"cross_validation.csv").open() as stream:
        for row in csv.DictReader(stream):
            assert float(row["ap_mean"])==r["ranking"][row["detector"]]["average_precision_mean"]
    assert r["n_splits"]==5 and len(r["days"])==5
    assert r["protocol"]["daily_cap"]==20
    assert r["budget"]["target"]==10 and all(8<=d["adaptive"]<=10 for d in r["budget"]["daily"])
    assert r["clustering"]["lsh"]["ari"]==r["clustering"]["lsh"]["nmi"]==1
    assert r["clustering"]["lsh"]["peak_python_bytes"]<2*1024**2
    assert r["clustering"]["exact"]["clusters"]==r["clustering"]["lsh"]["clusters"]
    assert r["admissions"]["full"]["early_share"]<.5 and r["admissions"]["full"]["false_rate"]>.1
    with (TABLES/"admissions.csv").open() as stream:
        rows=list(csv.DictReader(stream))
    for mode,summary in r["admissions"].items():
        daily=[d for d in rows if d["policy"]==mode]
        assert len(daily)==5
        for key,target in (("admitted","admitted"),("early_top20","early"),("true_admissions","detected")):
            assert sum(int(day[key]) for day in daily)==summary[target]
    assert all(day["admitted"]==20 for day in r["flag_latency"]["full"])
    assert (ROOT/"figures"/"triage.png").is_file()


def metrics(r):
    rank=r["ranking"]
    a=r["admissions"]["full"]
    u=r["admissions"]["no_budget_control"]
    c=r["clustering"]
    p=r["paired"]["D1_minus_B1_AP"]
    e=r["engine"]
    ab=r["ablations"]
    err=r["budget"]["mean_absolute_error"]
    f=lambda x:f"{x:.3f}"
    ap=lambda k:f(rank[k]["average_precision_mean"])
    ci=lambda k,i:f(rank[k]["average_precision_ci95"][i])
    return dict(total=r["n_sessions"],ensemble=ap("D6"),priority=ap("priority"),cap=r["protocol"]["daily_cap"],
        hits=a["detected"],positives=a["positives"],early=a["early"],top=a["top_count"],
        trees=r["protocol"]["trees"],window=r["protocol"]["rank_limit"],seed=r["seed"],
        daily=r["days"][0]["test"],allpos=r["positive_labels"],firsttrain=r["days"][0]["train"],
        lasttrain=r["days"][-1]["train"],validation=r["days"][0]["validation"],boot=r["protocol"]["day_block_resamples"],
        d1=ap("D1"),b1=ap("B1"),delta=f(p["mean"]),dlow=f(p["ci95"][0]),dhigh=f(p["ci95"][1]),
        pbase=round(rank["B1"]["precision_at_k"]["20"],2),pfull=round(rank["D1"]["precision_at_k"]["20"],2),
        elow=ci("D6",0),ehigh=ci("D6",1),plow=ci("priority",0),phigh=ci("priority",1),false=a["false_admissions"],
        earlypct=round(100*a["early_share"]),earlylo=round(100*a["early_share_day_ci95"][0]),
        earlyhi=round(100*a["early_share_day_ci95"][1]),falsepct=round(100*a["false_rate"],1),
        medevent=int(a["median_event"]),medsec=round(a["median_seconds"],2),misses=a["unflagged"],missedpos=a["positives"]-a["detected"],
        clusterN=c["n"],groups=c["exact"]["clusters"],agreement=f(c["lsh"]["ari"]),
        bytes=f'{c["lsh"]["peak_python_bytes"]:,}',drifttarget=r["budget"]["target"],
        adaptive=err["adaptive"],fixed=err["fixed_capped"],notime=f(ab["no_timing"]["D1"]),
        nocred=f(ab["no_credential"]["D1"]),finalonly=f(ab["no_prefix_training"]["D1"]),
        finalhits=r["admissions"]["no_prefix_training"]["detected"],recall=round(100*a["recall"],1),
        norecall=round(100*u["recall"],1),extra=u["admitted"]-a["admitted"],noearly=u["early"],
        events=f'{e["events"]:,}',rate=round(e["throughput"]),p50=f'{e["median_ms"]:.2f}',
        p95=f'{e["p95_ms"]:.2f}',rss=round(e["peak_sampled_rss"]/2**20,1))


def table(r):
    rows=[["Policy","Alerts","New","Recurring","Early"]]
    for mode,name in (("full","Full"),("no_prefix_training","Final-only"),("no_budget_control","Uncapped")):
        a=r["admissions"][mode]
        rows.append([name,*[str(a[k]) for k in ("admitted","detected","false_admissions","early")]])
    return rows


def compare(folder):
    import hashlib
    a=read()
    b=read(folder)
    data={}
    for name in ["tables/"+p.name for p in sorted(TABLES.glob("*.csv"))]+["figures/triage.png"]:
        first=(ROOT/name).read_bytes()
        second=(folder/name).read_bytes()
        if name.endswith(".csv"):
            first=first.replace(b"\r\n",b"\n")
            second=second.replace(b"\r\n",b"\n")
        data[name]=dict(reference=hashlib.sha256(first).hexdigest(),match=first==second)
    stable=["seed","bootstrap_seed","fixture_sha256","protocol","n_sessions","positive_labels","days",
            "campaign_awareness","ranking","paired","admissions","ablations","budget","flag_latency"]
    matched={k:a[k]==b[k] for k in stable}
    for name in ("lsh","exact","username_jaccard"):
        for key in ("ari","nmi","clusters"):
            if key in a["clustering"][name]:
                matched[name+"."+key]=a["clustering"][name][key]==b["clustering"][name][key]
    report=dict(reference=a["run_id"],repeat=b["run_id"],files=data,matched=matched,
                seed=a["seed"],input_sha256=a["fixture_sha256"],environment=b["environment"],
                variable_fields="Dates, resource measurements and run identifiers excluded from numeric equality.")
    if not all(matched.values()) or not all(v["match"] for k,v in data.items() if k.endswith(".csv")):
        raise ValueError("Results differ from the paper snapshot")
    return report
