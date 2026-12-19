"""Reproduce the post hoc queue analysis and the fixed five-seed follow-up.
Run from the Athena repository root with python research/pacing.py.
Only synthetic sessions are processed. No services or network access are used.
"""
import csv
import json
import sys
import tempfile
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from eval.harness.prequential import build_synthetic_sessions
from eval.harness.runner import EvaluationRunner

ORIGINAL = 19026
REPEATS = (19027, 19028, 19029, 19030, 19031)
CAP = 20


def analyse_fold(seed, fold, sessions):
    scores = fold["scored_sessions"]
    decisions = fold["prefix_report"]
    assert len(scores) == len(decisions) == 96
    assert [r["id"] for r in scores] == [r["id"] for r in decisions]
    assert [int(s["id"].split("-")[-1]) % 96 for s in scores] == list(range(96))
    positive = {i for i, s in enumerate(scores) if s["label"]}
    final = set(sorted(range(96), key=lambda i: -scores[i]["priority"])[:CAP])
    candidates = [i for i, d in enumerate(decisions) if d["uncapped_event"] is not None]
    immediate = [i for i, d in enumerate(decisions) if d["event"] is not None]
    assert immediate == candidates[:CAP]
    assert all(decisions[i]["uncapped_event"] == decisions[i]["event"] for i in immediate)
    paced = []
    # With 15-minute arrivals and sub-minute sessions, 24 sessions span 6 h.
    # Unused slots carry forward. Discard blocked nominations without retries.
    for i in candidates:
        if len(paced) < 5 * (1 + i // 24):
            paced.append(i)
    assert len(paced) <= CAP
    out = dict(seed=seed, day=decisions[0]["day"], novel=len(positive),
               first20_hits=len(positive & set(range(CAP))), final20_hits=len(positive & final),
               priority_ap=fold["metrics"]["priority"]["average_precision"],
               ensemble_ap=fold["metrics"]["D6"]["average_precision"])
    for name, selected in (("all", candidates), ("immediate", immediate), ("paced", paced)):
        early = {i for i in selected if decisions[i]["uncapped_event"] < 4}
        full = selected[-1] + 1 if len(selected) == CAP else None
        out.update({name+"_slots":len(selected), name+"_hits":len(positive.intersection(selected)),
                    name+"_early_top":len(final & early), name+"_early_hits":len(positive & early),
                    name+"_full_at":full,
                    name+"_novel_after":sum(i >= full for i in positive) if full else 0})
    overlap = set(immediate) & set(paced)
    out.update(shared_slots=len(overlap), shared_hits=len(overlap & positive))
    # Audit how directly the generator encodes the label in a single field.
    version = {s["id"]:s["events"][0]["row"]["version"] for s in sessions}
    known = {version[sid] for sid in fold["train_ids"]}
    unseen = [i for i,r in enumerate(scores) if version[r["id"]] not in known]
    out.update(client_nominations=len(unseen), client_hits=len(positive.intersection(unseen[:CAP])),
               client_slots=min(CAP,len(unseen)))
    return out


def run(seed):
    with tempfile.TemporaryDirectory() as tmp:
        sessions = build_synthetic_sessions(960, seed)
        runner = EvaluationRunner(Path(tmp), sessions, seed=seed)
        folds = runner.run_cross_validation()["folds"]
        assert len(folds) == 5
        return [analyse_fold(seed, f, sessions) for f in folds]


def summary(rows):
    result = {"days":len(rows)}
    for key in rows[0]:
        if key in ("seed","day"):
            continue
        values = [r[key] for r in rows if r[key] is not None]
        if key.endswith("_at"):
            result[key] = [min(values),max(values)] if values else None
        elif key.endswith("_ap"):
            result[key] = mean(values)
        else:
            result[key] = sum(values)
    diff = [r["paced_hits"]-r["immediate_hits"] for r in rows]
    result.update(wins=sum(d>0 for d in diff),ties=diff.count(0),losses=sum(d<0 for d in diff))
    return result


if __name__ == "__main__":
    rows = []
    for seed in (ORIGINAL, *REPEATS):
        daily = run(seed)
        print(seed, summary(daily), flush=True)
        rows.extend(daily)
    with (HERE/"pacing.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys(),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = {"original": summary(rows[:5]), "follow_up":summary(rows[5:])}
    (HERE/"pacing.json").write_text(json.dumps(report, indent=2)+"\n")
    print(report["follow_up"])
