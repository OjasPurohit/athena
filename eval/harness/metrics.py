"""Evaluation metrics for triage ranking under alert budget."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence
import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class RankingMetrics:
    pr_auc: float
    precision_at_k: dict[int, float]
    recall_at_k: dict[int, float]
    flag_latency_events: dict[str, float]  # median, p90, p95
    flag_latency_seconds: dict[str, float]
    alerts_per_day: dict[str, float]  # mean, std, min, max
    budget_adherence: float  # fraction of days within tolerance
    priority_swings: float  # fraction of sessions with >0.25 swing


def pr_auc(precision: NDArray[np.floating], recall: NDArray[np.floating]) -> float:
    """Non-interpolated AP from sklearn precision_recall_curve output."""
    if len(precision) != len(recall) or np.any(np.diff(recall) > 0):
        raise ValueError("Expected equal arrays and non-increasing recall")
    return float(-np.sum(np.diff(recall) * precision[:-1]))


def precision_at_k(y_true: NDArray[np.integer], scores: NDArray[np.floating], k: int) -> float:
    """Precision@k for top-k ranked by scores."""
    if len(scores) == 0:
        return 0.0
    top_k_idx = np.argsort(-scores, kind="stable")[:k]
    if len(top_k_idx) == 0:
        return 0.0
    return float(np.mean(y_true[top_k_idx]))


def recall_at_k(y_true: NDArray[np.integer], scores: NDArray[np.floating], k: int) -> float:
    """Recall@k for top-k ranked by scores."""
    if np.sum(y_true) == 0:
        return 0.0
    top_k_idx = np.argsort(-scores, kind="stable")[:k]
    return float(np.sum(y_true[top_k_idx]) / np.sum(y_true))


def flag_latency_stats(
    admitted: Sequence[dict],
    latency_field: str = 'flag_latency_events',
) -> dict[str, float]:
    """Median, p90, p95 of flag latency for admitted sessions."""
    latencies = [s[latency_field] for s in admitted if s.get(latency_field) is not None]
    if not latencies:
        return {'median': np.nan, 'p90': np.nan, 'p95': np.nan}
    return {
        'median': float(np.median(latencies)),
        'p90': float(np.percentile(latencies, 90)),
        'p95': float(np.percentile(latencies, 95)),
    }


def alerts_per_day_stats(daily_counts: Sequence[int]) -> dict[str, float]:
    """Mean, std, min, max of daily alert counts."""
    arr = np.array(daily_counts, dtype=float)
    if len(arr) == 0:
        return {'mean': 0.0, 'std': 0.0, 'min': 0.0, 'max': 0.0}
    return {
        'mean': float(np.mean(arr)),
        'std': float(np.std(arr, ddof=1)),
        'min': float(np.min(arr)),
        'max': float(np.max(arr)),
    }


def budget_adherence(
    daily_counts: Sequence[int],
    target: int,
    tolerance: float = 0.2,  # +/-20%
) -> float:
    """Fraction of days where alert count is within target +/- tolerance."""
    if not daily_counts:
        return 1.0
    arr = np.array(daily_counts)
    lower = target * (1 - tolerance)
    upper = target * (1 + tolerance)
    within = np.sum((arr >= lower) & (arr <= upper))
    return float(within / len(arr))


def priority_swings(sessions: Sequence[dict], threshold: float = 0.25) -> float:
    """Fraction of sessions with priority swing >= threshold."""
    swings = [s for s in sessions if s.get('swings', 0) > 0]
    if not sessions:
        return 0.0
    return float(len(swings) / len(sessions))


def bootstrap_ci(
    values: Sequence[float],
    n_bootstrap: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
) -> tuple[float, float]:
    """Bootstrap confidence interval for a metric."""
    rng = np.random.default_rng(seed)
    values_arr = np.asarray(values)
    if len(values_arr) < 2:
        return (float(values_arr[0]) if len(values_arr) else 0.0, float(values_arr[0]) if len(values_arr) else 0.0)

    bootstrapped = []
    for _ in range(n_bootstrap):
        sample = rng.choice(values_arr, size=len(values_arr), replace=True)
        bootstrapped.append(np.mean(sample))

    alpha = (1 - confidence) / 2
    lower = float(np.percentile(bootstrapped, 100 * alpha))
    upper = float(np.percentile(bootstrapped, 100 * (1 - alpha)))
    return (lower, upper)


def paired_bootstrap_ci(
    a: Sequence[float],
    b: Sequence[float],
    n_bootstrap: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
) -> tuple[float, float]:
    """Bootstrap CI for mean difference (a - b)."""
    rng = np.random.default_rng(seed)
    a_arr = np.asarray(a)
    b_arr = np.asarray(b)
    if len(a_arr) != len(b_arr) or len(a_arr) < 2:
        return (0.0, 0.0)

    diffs = a_arr - b_arr
    bootstrapped = []
    for _ in range(n_bootstrap):
        idx = rng.choice(len(diffs), size=len(diffs), replace=True)
        bootstrapped.append(np.mean(diffs[idx]))

    alpha = (1 - confidence) / 2
    lower = float(np.percentile(bootstrapped, 100 * alpha))
    upper = float(np.percentile(bootstrapped, 100 * (1 - alpha)))
    return (lower, upper)


def adjusted_rand_index(labels_true: NDArray[np.integer], labels_pred: NDArray[np.integer]) -> float:
    """Adjusted Rand Index for clustering agreement."""
    from sklearn.metrics import adjusted_rand_score
    return float(adjusted_rand_score(labels_true, labels_pred))


def normalized_mutual_info(labels_true: NDArray[np.integer], labels_pred: NDArray[np.integer]) -> float:
    """Normalized Mutual Information for clustering agreement."""
    from sklearn.metrics import normalized_mutual_info_score
    return float(normalized_mutual_info_score(labels_true, labels_pred))
