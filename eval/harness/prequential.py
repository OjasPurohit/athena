"""Deterministic raw-event replay for synthetic evaluation.

This module deliberately separates three things:
* feature extraction (causal, shared context),
* detector/campaign fitting (training window only),
* scoring and ranking (held-out future window only).

Generated labels answer only whether the implementation can recover structure
planted by the generator. They are not human-operated-vs-bot ground truth.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Iterable

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    precision_recall_curve,
    roc_auc_score,
    roc_curve,
)

from ml.triage.campaigns import CampaignIndex, tokens
from ml.triage.checks import KEY, series
from ml.triage.detectors import Bank
from ml.triage.engine import priority
from ml.triage.features import Context, Prefix

from .ablation import AblationConfig
from .splitter import Split, _parse_time

EVIDENCE_LEVEL = "SYNTHETIC GENERATOR SANITY CHECK"
ENSEMBLE_MEMBERS = ("D1", "D2", "D3", "D3b", "D4")


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def build_synthetic_sessions(count: int = 1000, seed: int = 42) -> list[dict]:
    """Build replayable sessions and causal prefix features.

    A novel session receives a fresh generator family, so these labels measure
    recovery of generator-planted novelty only. The label and family are never
    inserted into raw events or feature dictionaries.
    """
    if count < 1:
        raise ValueError("count must be positive")
    rng = np.random.default_rng(seed)
    ctx = Context(KEY)
    base = datetime(2026, 6, 1, tzinfo=timezone.utc)
    records: list[dict] = []

    for i in range(count):
        is_novel = bool(rng.random() < 0.10)
        family = 1000 + i if is_novel else i % 12
        variation = 0.5 + (i % 5) * 0.15
        start = base + timedelta(minutes=15 * i)
        state = Prefix(start.timestamp())
        events = []
        prefixes = []
        trajectory = []

        for offset, original in series(i, 0, family, variation):
            at = start + timedelta(seconds=offset)
            row = dict(original)
            row["timestamp"] = _iso(at)
            state.update(row, at.timestamp(), ctx)
            events.append({"at": at.timestamp(), "row": row})
            trajectory.append((at.timestamp(), state.vector(ctx), sorted(tokens(state, KEY))))
            if state.n in (1, 2, 4, 8, 16, 32, 64) or state.closed:
                prefixes.append({"n": state.n, "features": state.vector(ctx)})

        last = datetime.fromtimestamp(events[-1]["at"], timezone.utc)
        records.append({
            "id": f"syn-{i:06d}",
            "label": int(is_novel),
            "generator_family": family,
            "trajectory": trajectory,
            "first_seen": _iso(start),
            "last_seen": _iso(last),
            "events": events,
            "prefixes": prefixes,
            "final_features": state.vector(ctx),
            "campaign_tokens": sorted(tokens(state, KEY)),
            "source_index": i,
        })
    return records


def prepare_sessions_from_events(records: Iterable[dict], key: bytes = KEY) -> list[dict]:
    """Prepare externally supplied raw sessions without deriving labels.

    Required input per record: id, first_seen, last_seen, label, and events.
    Each event is {at: epoch_seconds, row: cowrie_event}. Existing labels are
    retained only in the output record, never in the raw event rows.
    """
    ctx = Context(key)
    prepared = []
    for i, record in enumerate(records):
        if record.get("label") not in (0, 1):
            raise ValueError("An unknown outcome cannot be counted as a negative")
        events = sorted(record["events"], key=lambda item: item["at"])
        if not events:
            raise ValueError(f"Session {record.get('id', i)} has no events")
        state = Prefix(events[0]["at"])
        prefixes = []
        for event in events:
            state.update(event["row"], event["at"], ctx)
            if state.n in (1, 2, 4, 8, 16, 32, 64) or state.closed:
                prefixes.append({"n": state.n, "features": state.vector(ctx)})
        prepared.append({
            **record,
            "id": str(record.get("id", f"session-{i:06d}")),
            "label": int(record["label"]),
            "events": events,
            "prefixes": prefixes,
            "final_features": state.vector(ctx),
            "campaign_tokens": sorted(tokens(state, key)),
            "source_index": i,
        })
    return prepared


def _masked(features: dict, config: AblationConfig) -> dict:
    # Preserve all unrelated families, including stage flags. Disabled flags
    # use zero because bool(-1) would activate the stage contribution.
    return {name: (value if (config.feature_mask is None or name in config.feature_mask)
                   and name not in config.exclude
                   and not any(name.startswith(x) for x in config.exclude if x.endswith("_"))
                   else 0.0) for name, value in features.items()}


def _fit(bank: Bank, index: CampaignIndex, sessions: list[dict], config: AblationConfig) -> None:
    for session in sessions:
        samples = session["prefixes"] if config.prefix_training else [
            {"n": len(session["events"]), "features": session["final_features"]}
        ]
        for sample in samples:
            features = _masked(sample["features"], config)
            # Mirror Engine.ingest: rank against past scores, then learn.
            # fit_partial alone never fills the empirical tail references.
            bank.score(features, update=True)
            bank.fit_partial(features)
        if config.campaign_novelty:
            index.match(
                set(session["campaign_tokens"]),
                _parse_time(session["last_seen"]).timestamp(),
                session["id"],
                session["source_index"],
                commit=True,
            )


def _anomaly_score(scores: dict, tails: dict, config: AblationConfig, ready: bool) -> float:
    if config.detector_subset == ("B1",) and "B1" in scores:
        return float(scores["B1"])
    if not ready:
        return float(scores["B0"])
    subset = set(config.detector_subset or ())
    members = [name for name in ENSEMBLE_MEMBERS if name in subset and name in tails]
    if "D6" in subset:
        if members:
            return float(np.mean([1.0 - tails[name] for name in members]))
        if "B1" in subset and "B1" in scores:
            return float(scores["B1"])
    for name in ("D1", "B1", "B0"):
        if name in subset and name in scores:
            return float(scores[name])
    return float(scores["B0"])


def _stage(features: dict) -> float:
    return min(1.0,
        0.20 * bool(features["discovery"])
        + 0.35 * bool(features["execution"])
        + 0.45 * bool(features["persistence"] or features["evasion"])
        + 0.50 * bool(features["download_execute"]))


def ranking_metrics(labels: np.ndarray, score_sets: dict[str, np.ndarray]) -> dict:
    """Average precision and ROC-AUC with explicit degenerate-class handling."""
    labels = np.asarray(labels, dtype=int)
    output = {}
    for name, values in score_sets.items():
        values = np.asarray(values, dtype=float)
        item = {
            "n": int(len(labels)),
            "positives": int(labels.sum()),
            "prevalence": float(labels.mean()) if len(labels) else 0.0,
            "average_precision": None,
            "roc_auc": None,
            "precision_at_k": {},
            "recall_at_k": {},
            "status": "NOT YET MEASURED",
        }
        if len(labels) and 0 < labels.sum() < len(labels):
            item["average_precision"] = float(average_precision_score(labels, values))
            item["roc_auc"] = float(roc_auc_score(labels, values))
            item["status"] = "SYNTHETIC GENERATOR SANITY CHECK"
        order = np.argsort(-values, kind="stable")
        for k in (1, 5, 10, 20, 50, 100):
            if k > len(labels):
                continue
            selected = order[:k]
            item["precision_at_k"][str(k)] = float(labels[selected].mean())
            item["recall_at_k"][str(k)] = float(labels[selected].sum() / max(1, labels.sum()))
        output[name] = item
    return output


def ranking_curves(labels: np.ndarray, score_sets: dict[str, np.ndarray]) -> dict:
    labels = np.asarray(labels, dtype=int)
    curves = {}
    if not len(labels) or labels.sum() in (0, len(labels)):
        return curves
    for name, values in score_sets.items():
        precision, recall, _ = precision_recall_curve(labels, values)
        fpr, tpr, _ = roc_curve(labels, values)
        curves[name] = {
            "pr": {"precision": precision.tolist(), "recall": recall.tolist()},
            "roc": {"fpr": fpr.tolist(), "tpr": tpr.tolist()},
        }
    return curves


def evaluate_config_on_fold(
    sessions: list[dict], split: Split, config: AblationConfig, seed: int = 42, history=None,
) -> dict:
    train = [s for s in sessions if split.train_start <= s["first_seen"] <= split.train_end]
    validation = [s for s in sessions if split.val_start <= s["first_seen"] <= split.val_end]
    test = [s for s in sessions if split.test_start <= s["first_seen"] <= split.test_end]
    train_ids = {s["id"] for s in train}
    test_ids = {s["id"] for s in test}
    if train_ids & test_ids:
        raise AssertionError("Train/test session overlap")
    if not train or not test:
        raise ValueError(f"Insufficient sessions in {split.name}")

    if history is None:
        bank = Bank(seed=seed, trees=48, external=False)
        index = CampaignIndex(capacity=512, ttl=86400)
        _fit(bank, index, train, config)
    else:
        bank, index = history

    labels = []
    priorities = []
    detector_scores: dict[str, list[float]] = {}
    scored_sessions = []
    if config.name in ("full", "no_prefix_training") and all("trajectory" in s for s in test):
        from .prefix import assess
        prefix_report = assess(test, bank, index, config)
    else:
        prefix_report = None
    for session in test:
        features = _masked(session["final_features"], config)
        scores, tails, _ = bank.score(features, update=False)
        if config.campaign_novelty:
            campaign_id, novelty = index.match(
                set(session["campaign_tokens"]),
                _parse_time(session["last_seen"]).timestamp(),
                session["id"],
                session["source_index"],
                commit=False,
            )
        else:
            campaign_id, novelty = None, 0.0
        warm = "D6" in scores and len(bank.tails["D6"].values) >= 32
        anomaly = _anomaly_score(scores, tails, config, warm)
        interactive = max(0.0, features["typed_fraction"])
        stage = _stage(features)
        parts = (anomaly, novelty, interactive, stage)
        rank = float(priority(parts, config.weights))
        labels.append(session["label"])
        priorities.append(rank)
        for name, value in scores.items():
            detector_scores.setdefault(name, []).append(float(value))
        detector_scores.setdefault("priority", []).append(rank)
        scored_sessions.append({
            "id": session["id"],
            "label": session["label"],
            "priority": rank,
            "parts": list(parts),
            "campaign_id": campaign_id,
            "detectors": scores,
            "tail_ranks": tails,
        })

    y = np.asarray(labels, dtype=int)
    score_arrays = {name: np.asarray(values, dtype=float) for name, values in detector_scores.items()}
    fold_number = int(split.name.rsplit("_", 1)[-1])
    shuffled = np.random.default_rng(seed + fold_number).permutation(y)
    null_control = ranking_metrics(shuffled, {"priority": score_arrays["priority"]})["priority"]
    return {
        "fold": split.name,
        "split": asdict(split),
        "config": asdict(config),
        "evidence_level": EVIDENCE_LEVEL,
        "label_scope": "Generator-planted novelty only; not human-operated ground truth",
        "n_train": len(train),
        "prefix_report": prefix_report,
        "n_validation_reserved": len(validation),
        "n_test": len(test),
        "train_ids": train_ids,
        "test_ids": test_ids,
        "test_priorities": priorities,
        "test_scores": priorities,
        "metrics": ranking_metrics(y, score_arrays),
        "label_permutation_control": null_control,
        "control_note": "Labels permuted deterministically after scoring; this is a null diagnostic, never a reported model result",
        "curves": ranking_curves(y, score_arrays),
        "scored_sessions": scored_sessions,
        "fit_policy": "Training prefixes scored before learning. Detectors, tail references and campaigns frozen at test time.",
        "ensemble_reference_count": len(bank.tails["D6"].values) if "D6" in bank.tails else 0,
        "budget_note": "Budget-control ablation is evaluated by ml.triage.checks.drift, not by ranking metrics",
    }
