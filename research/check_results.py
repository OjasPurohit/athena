"""Audit the paper's main numbers with the Python standard library."""
from pathlib import Path
import csv
import itertools
import json
from statistics import mean

root = Path(__file__).resolve().parent
with (root / "pacing.csv").open() as f:
    days = list(csv.DictReader(f))
report = json.loads((root / "pacing.json").read_text())
evidence = json.loads((root.parent / "research/baseline/tables/phase4.json").read_text())

assert len(days) == 30
for row in days:
    assert int(row["novel"]) == int(row["client_nominations"]) == int(row["client_hits"])
    assert int(row["immediate_slots"]) == int(row["paced_slots"]) == 20
for key, block in [("original", days[:5]), ("follow_up", days[5:])]:
    summary = report[key]
    assert len(block) == summary["days"]
    for field in block[0]:
        if field in ("seed", "day"):
            continue
        if field.endswith("_ap"):
            assert abs(mean(float(r[field]) for r in block)-summary[field]) < 1e-10
        elif field.endswith("_at"):
            values = [int(r[field]) for r in block if r[field]]
            assert ([min(values),max(values)] if values else None) == summary[field]
        else:
            assert sum(int(r[field]) for r in block) == summary[field]

with (root.parent/"research/baseline/tables/admissions.csv").open() as f:
    original = [r for r in csv.DictReader(f) if r["policy"]=="full"]
assert len(original)==5
for a,b in zip(days, original):
    assert a["day"]==b["day"]
    assert a["immediate_hits"]==b["true_admissions"]
    assert a["immediate_early_top"]==b["early_top20"]
    assert int(a["novel"]) == int(a["immediate_hits"]) + int(a["immediate_novel_after"])
for field, detector in [("ensemble_ap","D6"),("priority_ap","priority")]:
    assert abs(report["original"][field]-evidence["ranking"][detector]["average_precision_mean"])<1e-10
for detector, ap in [("B1",.148),("D1",.705),("D6",.908),("priority",.840)]:
    assert round(evidence["ranking"][detector]["average_precision_mean"],3)==ap
deltas = []
for seed in range(19027,19032):
    block = [r for r in days if int(r["seed"])==seed]
    assert len(block)==5
    deltas.append(sum(int(r["paced_hits"])-int(r["immediate_hits"]) for r in block))
assert deltas==[-2,6,-1,1,-3]
means = sorted(mean(s) for s in itertools.product(deltas,repeat=5))
assert len(means)==3125
assert (means[78],means[-79])==(-2.2,3.2)
r=report["follow_up"]
assert (r["novel"],r["immediate_hits"],r["paced_hits"])==(247,91,92)
assert (r["shared_slots"],r["shared_hits"])==(250,55)
assert (r["immediate_early_top"],r["paced_early_top"])==(77,66)
print("All checks passed for the original run and five follow-up seeds.")
print("Paired difference per 100 reviews", mean(deltas), "percentile limits", means[78],means[-79])
