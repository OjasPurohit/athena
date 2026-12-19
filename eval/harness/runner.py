"""Reproducible evaluation runner using raw-event, forward-window replay."""
from __future__ import annotations

import csv
import hashlib
import platform
import os
from copy import deepcopy
from importlib.metadata import version
from .prefix import summarize
from .prequential import _fit, Bank, CampaignIndex
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .ablation import AblationConfig, standard_ablation_configs
from .metrics import alerts_per_day_stats, bootstrap_ci, budget_adherence
from .prequential import EVIDENCE_LEVEL, evaluate_config_on_fold
from .splitter import campaign_split_awareness, make_splits


def _json_default(value):
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f"Not JSON serializable: {type(value).__name__}")


def _aggregate(results: list[dict]) -> dict:
    """Aggregate fold metrics without hiding fold sparsity."""
    output = {"n_folds": len(results), "detectors": {}}
    names = sorted({name for result in results for name in result["metrics"]})
    for name in names:
        rows = [result["metrics"][name] for result in results if name in result["metrics"]]
        measured_ap = [row["average_precision"] for row in rows if row["average_precision"] is not None]
        measured_roc = [row["roc_auc"] for row in rows if row["roc_auc"] is not None]
        item = {
            "folds_with_two_classes": len(measured_ap),
            "average_precision_mean": float(np.mean(measured_ap)) if measured_ap else None,
            "average_precision_std": float(np.std(measured_ap, ddof=1)) if len(measured_ap) > 1 else None,
            "average_precision_ci95": list(bootstrap_ci(measured_ap)) if len(measured_ap) > 1 else None,
            "roc_auc_mean": float(np.mean(measured_roc)) if measured_roc else None,
            "roc_auc_std": float(np.std(measured_roc, ddof=1)) if len(measured_roc) > 1 else None,
            "precision_at_k": {},
            "recall_at_k": {},
        }
        for k in (1, 5, 10, 20, 50, 100):
            precision = [row["precision_at_k"][str(k)] for row in rows if str(k) in row["precision_at_k"]]
            recall = [row["recall_at_k"][str(k)] for row in rows if str(k) in row["recall_at_k"]]
            if precision:
                item["precision_at_k"][str(k)] = float(np.mean(precision))
                item["recall_at_k"][str(k)] = float(np.mean(recall))
        output["detectors"][name] = item
    output["interpretation"] = (
        "Descriptive rolling-fold results on generator-planted labels. "
        "Fold bootstrap intervals are not a substitute for multi-day real-data replication."
    )
    return output


class EvaluationRunner:
    """Run causal replay, ablations, engineering checks and artifact export."""

    def __init__(
        self,
        output_dir: Path,
        sessions: list[dict],
        labels: list[int] | None = None,
        splits: list | None = None,
        n_folds: int = 5,
        seed: int = 42,
    ):
        if not all("generator_family" in s and "trajectory" in s for s in sessions):
            raise ValueError("Use the synthetic runner only for generator fixtures")
        self.output_dir = Path(output_dir)
        self.tables_dir = self.output_dir / "tables"
        self.figures_dir = self.output_dir / "figures"
        self.tables_dir.mkdir(parents=True, exist_ok=True)
        self.figures_dir.mkdir(parents=True, exist_ok=True)
        self.sessions = sessions
        # Labels are read from each record; this optional argument is checked,
        # never used to overwrite or inject ground truth into events.
        if labels is not None and len(labels) != len(sessions):
            raise ValueError("labels length must match sessions")
        self.splits = splits if splits is not None else make_splits(sessions, n_folds=n_folds)
        self.seed = seed
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.results: dict[str, Any] = {
            "run_id": self.run_id,
            "environment": dict(cpu=platform.processor(), logical_cores=os.cpu_count(),
                                platform=platform.platform(), python=platform.python_version(),
                                versions={k:version(k) for k in ("numpy","scipy","scikit-learn","psutil")}),
            "bootstrap_seed": 42,
            "fixture_sha256": hashlib.sha256(json.dumps(
                [(s["id"],s["events"],s["label"]) for s in sessions],
                sort_keys=True).encode()).hexdigest(),
            "protocol": dict(trees=48, batch_prefixes=128, rank_limit=512, daily_cap=20,
                             gap_hours=1, day_block_resamples=1000, frozen_test=True),

            "timestamp": datetime.now(timezone.utc).isoformat(),
            "seed": seed,
            "evidence_level": EVIDENCE_LEVEL,
            "n_sessions": len(sessions),
            "n_splits": len(self.splits),
            "positive_labels": sum(int(s["label"]) for s in sessions),
            "campaign_awareness": campaign_split_awareness(sessions, self.splits),
            "retracted_previous_results": {
                "mock_ablation_pr_auc_0_545": (
                    "Invalid: MockEngine returned constant 0.5 priority and the old "
                    "trapezoid calculation mapped class prevalence to a misleading area."
                ),
                "cross_validation_pr_auc_0_033": (
                    "Invalid comparison: reconstructed generic events discarded the "
                    "original behaviour and did not train a causal model."
                ),
            },
        }

    def _evaluate(self, config: AblationConfig) -> dict:
        # Incremental expanding train windows. Never carry test state forward.
        bank = Bank(seed=self.seed, trees=48, external=False)
        index = CampaignIndex(capacity=512, ttl=86400)
        fitted = []
        folds = []
        print("   ", config.name, flush=True)
        for split in self.splits:
            train = [s for s in self.sessions if split.train_start <= s["first_seen"] <= split.train_end]
            ids = [s["id"] for s in train]
            if ids[:len(fitted)] != fitted:
                raise ValueError("Training windows must expand chronologically")
            _fit(bank, index, train[len(fitted):], config)
            fitted = ids
            folds.append(evaluate_config_on_fold(self.sessions, split, config, self.seed,
                                                 history=(bank, deepcopy(index))))
        return {"config": asdict(config), "folds": folds, "aggregate": _aggregate(folds)}

    def run_cross_validation(self) -> dict:
        return self._evaluate(standard_ablation_configs()[0])

    def run_ablations(self) -> dict:
        return {config.name: self._evaluate(config) for config in standard_ablation_configs()[1:]
                if config.budget_control}

    def run_budget_analysis(self) -> dict:
        from ml.triage import checks
        previous = checks.rng
        try:
            checks.rng = np.random.default_rng(checks.SEED)
            result = checks.drift()
            result["seed"] = checks.SEED
        finally:
            checks.rng = previous
        counts = [row["adaptive"] for row in result["daily"]]
        result["budget_adherence_20_percent"] = budget_adherence(counts, result["target"], 0.2)
        result["adaptive_daily_stats"] = alerts_per_day_stats(counts)
        result["evidence_level"] = "SYNTHETIC BETA-DISTRIBUTION SHIFT ONLY"
        return result

    def run_clustering_evaluation(self) -> dict:
        from ml.triage.checks import clustering
        result = clustering()
        result["evidence_level"] = "SYNTHETIC BEHAVIOURAL FAMILIES ONLY"
        result["scope"] = "Agreement with exact clustering of the same generated tokens, not attacker identity"
        return result

    def run_flag_latency_analysis(self) -> dict:
        full = self.results["cross_validation"]["folds"]
        final = self.results["ablations"]["no_prefix_training"]["folds"]
        return {name:[summarize(f["prefix_report"], ref["scored_sessions"], name=="no_budget_control")
                       for f, ref in zip(folds, full)]
                for name, folds in (("full", full), ("no_prefix_training", final),
                                    ("no_budget_control", full))}

    def save_results(self):
        for name, payload in (
            ("evaluation", self.results),
            ("cross_validation", self.results["cross_validation"]),
            ("ablations", self.results["ablations"]),
            ("engineering_checks", {
                "clustering": self.results["clustering"],
                "budget_drift": self.results["budget"],
                "prefix": self.results["flag_latency"],
            }),
        ):
            path = self.output_dir / f"{name}_{self.run_id}.json" if name == "evaluation" else self.output_dir / f"{name}.json"
            meta = {k:self.results[k] for k in ("run_id","seed","bootstrap_seed","environment",
                                                "fixture_sha256","evidence_level","protocol")}
            path.write_text(json.dumps({**meta, **payload}, indent=2, default=_json_default, allow_nan=False), encoding="utf-8")

        with (self.tables_dir / "cross_validation.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["detector", "folds", "ap_mean", "ap_std", "ap_ci_low", "ap_ci_high", "roc_mean"])
            aggregate = self.results["cross_validation"]["aggregate"]
            for name, row in aggregate["detectors"].items():
                ci = row["average_precision_ci95"] or [None, None]
                writer.writerow([name, row["folds_with_two_classes"], row["average_precision_mean"],
                                 row["average_precision_std"], ci[0], ci[1], row["roc_auc_mean"]])

        with (self.tables_dir / "ablations.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["config", "detector", "ap_mean", "roc_mean", "precision_at_20", "recall_at_20", "evidence"])
            for config_name, result in self.results["ablations"].items():
                for detector, row in result["aggregate"]["detectors"].items():
                    writer.writerow([config_name, detector, row["average_precision_mean"], row["roc_auc_mean"],
                                     row["precision_at_k"].get("20"), row["recall_at_k"].get("20"), EVIDENCE_LEVEL])

    def run_full_evaluation(self) -> dict:
        print(f"Starting causal replay {self.run_id}; evidence={EVIDENCE_LEVEL}")
        print("  Full configuration rolling folds...")
        self.results["cross_validation"] = self.run_cross_validation()
        print("  Replaying feature and model comparisons...")
        self.results["ablations"] = self.run_ablations()
        print("  Synthetic clustering and budget checks...")
        self.results["clustering"] = self.run_clustering_evaluation()
        self.results["budget"] = self.run_budget_analysis()
        self.results["flag_latency"] = self.run_flag_latency_analysis()
        self.save_results()
        print(f"Artifacts: {self.output_dir}")
        return self.results


def run_evaluation(sessions: list[dict], output_dir: Path, n_folds: int = 5, seed: int = 42) -> dict:
    runner = EvaluationRunner(output_dir, sessions, n_folds=n_folds, seed=seed)
    return runner.run_full_evaluation()
