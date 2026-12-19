"""Regression tests for the raw-event evaluation harness."""
import numpy as np
import pytest

from eval.harness.prequential import (
    build_synthetic_sessions,
    evaluate_config_on_fold,
    ranking_metrics,
)
from eval.harness.ablation import standard_ablation_configs
from eval.harness.splitter import make_splits


def test_constant_scores_average_precision_is_prevalence_not_trapezoid_artifact():
    labels = np.array([0] * 18 + [1] * 2)
    scores = np.full(20, 0.5)
    result = ranking_metrics(labels, {"priority": scores})
    assert result["priority"]["average_precision"] == pytest.approx(0.1)
    assert result["priority"]["average_precision"] != pytest.approx(0.545)


def test_synthetic_sessions_are_reproducible_and_keep_labels_out_of_events():
    a = build_synthetic_sessions(20, seed=42)
    b = build_synthetic_sessions(20, seed=42)
    assert a == b
    assert len(a) == 20
    for session in a:
        assert session["events"]
        assert session["final_features"]
        assert session["prefixes"]
        for event in session["events"]:
            assert "label" not in event["row"]
            assert "generator_family" not in event["row"]
        assert session["first_seen"] < session["last_seen"]


def test_rolling_splits_have_disjoint_tests_and_causal_training():
    sessions = build_synthetic_sessions(120, seed=42)
    splits = make_splits(sessions, n_folds=3)
    assert len(splits) == 3
    test_ranges = []
    for split in splits:
        train = [s for s in sessions if split.train_start <= s["first_seen"] <= split.train_end]
        test = [s for s in sessions if split.test_start <= s["first_seen"] <= split.test_end]
        assert train and test
        assert max(s["first_seen"] for s in train) < min(s["first_seen"] for s in test)
        assert not {s["id"] for s in train} & {s["id"] for s in test}
        test_ranges.append({s["id"] for s in test})
    assert not test_ranges[0] & test_ranges[1]
    assert not test_ranges[0] & test_ranges[2]
    assert not test_ranges[1] & test_ranges[2]


def test_real_replay_produces_detector_curves_and_varied_priorities():
    sessions = build_synthetic_sessions(120, seed=42)
    split = make_splits(sessions, n_folds=2)[0]
    config = standard_ablation_configs()[0]
    result = evaluate_config_on_fold(sessions, split, config, seed=42)
    assert result["evidence_level"] == "SYNTHETIC GENERATOR SANITY CHECK"
    assert result["n_train"] > 0
    assert result["n_test"] > 0
    assert result["train_ids"].isdisjoint(result["test_ids"])
    curves = result["curves"]
    assert "priority" in curves
    assert "D1" in curves
    # Frozen test scoring needs a pre-existing reference from training.
    assert result["ensemble_reference_count"] >= 32
    assert len({s["detectors"]["D6"] for s in result["scored_sessions"]}) > 1
    assert curves["priority"]["roc"]["fpr"]
    assert len(set(result["test_priorities"])) > 1
    assert result["metrics"]["priority"]["average_precision"] >= 0
    assert "label_permutation_control" in result
    assert result["label_permutation_control"]["average_precision"] >= 0


def test_ablation_has_no_constant_mock_engine():
    sessions = build_synthetic_sessions(120, seed=42)
    split = make_splits(sessions, n_folds=2)[0]
    for config in standard_ablation_configs():
        result = evaluate_config_on_fold(sessions, split, config, seed=42)
        assert result["config"]["name"] == config.name
        assert result["test_scores"]
        assert "mock" not in result["evidence_level"].lower()
