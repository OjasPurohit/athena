"""Leakage, scope, admission and replay checks for the Phase 4 protocol."""
from datetime import datetime
import numpy as np
import pytest
from sklearn.metrics import precision_recall_curve

from eval.harness.ablation import standard_ablation_configs
from eval.harness.metrics import pr_auc
from eval.harness.observations import join_outcomes, scenario_check
from eval.harness.prequential import (_masked, build_synthetic_sessions,
    evaluate_config_on_fold, prepare_sessions_from_events)
from eval.harness.prefix import summarize
from eval.harness.runner import EvaluationRunner
from eval.harness.splitter import make_splits


def test_temporal_embargo_and_overlaps():
    sessions = build_synthetic_sessions(120)
    sessions[70]["last_seen"] = sessions[97]["first_seen"]
    for fold in make_splits(sessions, n_folds=2):
        for start, end, next_start in ((fold.train_start, fold.train_end, fold.val_start),
                                        (fold.val_start, fold.val_end, fold.test_start)):
            previous = max(r["last_seen"] for r in sessions if start <= r["first_seen"] <= end)
            assert (datetime.fromisoformat(next_start)-datetime.fromisoformat(previous)).total_seconds() >= 3600
    with pytest.raises(ValueError):
        make_splits(sessions + sessions[:1])


def test_no_mask_spillover():
    data = dict(gap_std=1, cmd_gap_mean=2, typed_fraction=3, execution=4, command_count=5,
                attempts=6, version_rarity=7)
    configs = {c.name:c for c in standard_ablation_configs()}
    assert _masked(data, configs["no_timing"]) == dict(data, gap_std=0, cmd_gap_mean=0)
    assert _masked(data, configs["no_stage"]) == dict(data, execution=0)
    assert _masked(data, configs["no_credential"]) == dict(data, attempts=0)
    assert _masked(data, configs["no_client"]) == dict(data, version_rarity=0)


def test_unknown_and_ambiguous_are_not_negatives():
    with pytest.raises(ValueError, match="unknown"):
        prepare_sessions_from_events([{"events":[]}])
    meta = dict(source="fixture", port=12, start=2, end=5)
    a = dict(id="a", **meta)
    b = dict(id="b", **meta)
    r = dict(run_id="r", **meta)
    assert join_outcomes([a, b], [r])[1]["ambiguous"] == 2
    assert join_outcomes([a], [r, dict(r,run_id="other")])[1]["ambiguous"] == 1
    assert join_outcomes([a], [dict(r,port=13)])[1]["unknown"] == 1
    assert join_outcomes([a], [dict(r,start=6,end=7)])[1]["unknown"] == 1
    assert join_outcomes([a], [r])[0] == {"a":r}


def test_noninterpolated_ap_for_ties():
    precision, recall, _ = precision_recall_curve([0,0,0,1], np.ones(4))
    assert pr_auc(precision, recall) == pytest.approx(.25)


def test_cold_start_and_held_out_labels():
    sessions = build_synthetic_sessions(120)
    fold = make_splits(sessions, n_folds=2)[0]
    config = standard_ablation_configs()[0]
    result = evaluate_config_on_fold(sessions,fold,config)
    for s in sessions:
        s["label"] = 1 - s["label"]
    flipped = evaluate_config_on_fold(sessions,fold,config)
    assert result["test_priorities"] == flipped["test_priorities"]
    assert result["prefix_report"] == flipped["prefix_report"]
    rows = summarize(result["prefix_report"],result["scored_sessions"])
    assert rows["admitted"] <= 20
    assert rows["misses"] + rows["admitted"] == rows["sessions"]


def test_cached_training_matches_fresh_fit(tmp_path):
    sessions = build_synthetic_sessions(120)
    runner = EvaluationRunner(tmp_path, sessions, n_folds=2)
    config = standard_ablation_configs()[0]
    cached = runner.run_cross_validation()["folds"][-1]
    fresh = evaluate_config_on_fold(sessions,runner.splits[-1],config)
    assert cached["test_priorities"] == fresh["test_priorities"]
    assert cached["prefix_report"] == fresh["prefix_report"]


def test_simulated_scenarios_reproducible():
    first = scenario_check(19026)
    assert first == scenario_check(19026)
    assert first["coverage"]["matched"] == 5
    assert all(x["missed"] == (x["seconds"] is None) for x in first["scenarios"].values())


def test_external_check_is_aggregate_only():
    from eval.harness.passive import replay
    import json
    row = dict(timestamp="2026-02-01T00:00:00Z", session="private-session",
               eventid="cowrie.login.failed", username="private-name", password="private-value",
               src_ip="private-source")
    encoded = json.dumps(row)
    output = replay(["{}", encoded, encoded])
    assert output["counts"]["invalid"] == 1
    assert output["counts"]["scored"] == 1
    assert output["counts"]["duplicate_or_late"] == 1
    assert "private" not in json.dumps(output)
    with pytest.raises(ValueError, match="chronological"):
        replay([encoded, json.dumps(dict(row,timestamp="2026-01-01T00:00:00Z"))])
