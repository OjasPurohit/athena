"""Ablation configurations for causal raw-event replay.

Metric computation lives in prequential.py. No mock or constant-score engine is
permitted in this module.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AblationConfig:
    name: str
    exclude: tuple[str, ...] = ()
    feature_mask: dict[str, bool] | None = None
    detector_subset: tuple[str, ...] | None = None
    prefix_training: bool = True
    campaign_novelty: bool = True
    budget_control: bool = True
    weights: tuple[float, float, float, float] = (0.5, 0.25, 0.1, 0.15)


def standard_ablation_configs() -> list[AblationConfig]:
    from ml.triage.features import BASE, STAGES
    detectors = ("D1", "D2", "D3", "D3b", "D4", "D6")
    timing = ("gap_", "cmd_gap_")
    credentials = ("attempts", "failed_login_count", "unique_usernames", "unique_pairs",
                   "password_entropy", "common_fraction", "first_success",
                   "failures_before_success", "login_attempts_per_min")
    families = {
        "no_timing": timing, "no_credential": credentials,
        "no_timing_or_credential": timing + credentials,
        "no_client": ("hassh_rarity", "version_rarity"),
        "no_command": ("command_count", "first_command", "distinct_commands", "surprisal"),
        "no_stage": (*STAGES, "download_execute", "downloads", "uploads", "forward"),
        "no_typing": ("typed_fraction",),
    }
    return [
        AblationConfig("full", detector_subset=detectors),
        *(AblationConfig(name, exclude=group, detector_subset=detectors)
          for name, group in families.items()),
        AblationConfig("no_prefix_training", detector_subset=detectors, prefix_training=False),
        AblationConfig("no_campaign_novelty", detector_subset=detectors,
                       campaign_novelty=False, weights=(0.5, 0.0, 0.1, 0.15)),
        AblationConfig("no_budget_control", detector_subset=detectors, budget_control=False),
        AblationConfig("4_feature_baseline", feature_mask=dict.fromkeys(BASE, True),
                       detector_subset=("B1",), campaign_novelty=False,
                       weights=(1.0, 0.0, 0.0, 0.0)),
    ]
