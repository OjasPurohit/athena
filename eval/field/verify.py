"""Audit the saved benchmark from aggregates, without downloading the data."""
import csv
import json
from pathlib import Path

from .__main__ import CAP, summarize


def main():
    folder=Path(__file__).resolve().parents[2]/"research"/"field"
    summary=json.loads((folder/"results.json").read_text())
    with (folder/"daily.csv").open() as f:
        reader=csv.DictReader(f)
        rows=list(reader)
    assert reader.fieldnames==["dataset","task","day_index","model","n","positives",
                               "reviews","hits","top_hits","top_slots","ap"]
    for row in rows:
        row["ap"]=float(row["ap"]) if row["ap"] else None
        for field in ("n","day_index","positives","reviews","hits","top_slots","top_hits"):
            row[field]=int(row[field])
        assert 0<=row["hits"]<=min(row["reviews"],row["positives"])
        assert row["reviews"]<=row["top_slots"]==min(row["n"],CAP)
        assert 0<=row["top_hits"]<=min(row["top_slots"],row["positives"])
    assert {r["dataset"]+"_"+r["task"] for r in rows}==summary.keys()
    for key,report in summary.items():
        daily=[r for r in rows if r["dataset"]+"_"+r["task"]==key]
        for model in report["models"]:
            indices=[r["day_index"] for r in daily if r["model"]==model]
            assert indices==list(range(report["warmup_days"]+1,report["active_days"]+1))
        assert summarize(daily)==report["models"]
    print(f"Verified {len(rows)} model-day rows across {len(summary)} comparisons.")


if __name__=="__main__":
    main()
