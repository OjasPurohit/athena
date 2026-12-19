"""Forward-chaining, session-disjoint splits for streaming evaluation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Split:
    name: str
    train_start: str
    train_end: str
    val_start: str
    val_end: str
    test_start: str
    test_end: str


def make_splits(
    sessions: list[dict],
    n_folds: int = 5,
    val_frac: float = 0.05,
    test_frac: float = 0.10,
    gap_hours: float = 1.0,
) -> list[Split]:
    """Create expanding-window folds with disjoint future test windows.

    Training starts at the first session and expands on every fold. A validation
    window is reserved immediately before each test window; it is not silently
    scored as test data. Test windows never overlap each other. Sessions on gap
    boundaries are discarded rather than assigned to two windows.
    """
    if n_folds < 1:
        raise ValueError("n_folds must be positive")
    if not 0 < val_frac < 1 or not 0 < test_frac < 1:
        raise ValueError("val_frac and test_frac must be in (0, 1)")
    if gap_hours < 0 or len({s["id"] for s in sessions}) != len(sessions):
        raise ValueError("Use distinct session IDs and a nonnegative embargo")
    ordered = sorted(sessions, key=lambda s: _parse_time(s["first_seen"]))
    n = len(ordered)
    test_size = max(1, int(n * test_frac))
    val_size = max(1, int(n * val_frac))
    gap = gap_hours * 3600
    starts = [_parse_time(s["first_seen"]).timestamp() for s in ordered]
    ends = [_parse_time(s["last_seen"]).timestamp() for s in ordered]
    if any(b < a for a, b in zip(starts, ends)):
        raise ValueError("Invalid session duration")
    if len(set(starts)) != n:
        raise ValueError("Tied starts require grouped time windows")
    splits = []
    for fold in range(n_folds):
        test_start = n - (n_folds - fold) * test_size
        test_stop = test_start + test_size
        if test_start <= 0:
            raise ValueError("Insufficient history")
        boundary = starts[test_stop] if test_stop < n else float("inf")
        # Exclude entire boundary-crossing sessions, including nested overlaps.
        def safe_stop(stop, limit):
            return next((i for i in range(stop) if ends[i] >= limit), stop)
        val_stop = safe_stop(test_start, starts[test_start] - gap)
        val_start = val_stop - val_size
        if val_start <= 0:
            raise ValueError("Insufficient validation history")
        train_stop = safe_stop(val_start, starts[val_start] - gap)
        test_stop = next((i for i in range(test_start, test_stop)
                          if ends[i] >= boundary), test_stop)
        if train_stop < 1:
            raise ValueError("Insufficient training history")
        train = ordered[:train_stop]
        validation = ordered[val_start:val_stop]
        test = ordered[test_start:test_stop]
        if not train or not validation or not test:
            raise ValueError("Empty train, validation or test window")
        splits.append(Split(
            name=f"fold_{fold}",
            train_start=train[0]["first_seen"],
            train_end=train[-1]["first_seen"],
            val_start=validation[0]["first_seen"],
            val_end=validation[-1]["first_seen"],
            test_start=test[0]["first_seen"],
            test_end=test[-1]["first_seen"],
        ))
    return splits


def assign_split(session: dict, splits: list[Split]) -> str | None:
    """Compatibility helper for reporting; per-fold evaluation selects directly."""
    ts = session["first_seen"]
    for split in splits:
        if split.train_start <= ts <= split.train_end:
            return "train"
        if split.val_start <= ts <= split.val_end:
            return "val"
        if split.test_start <= ts <= split.test_end:
            return "test"
    return None


def campaign_split_awareness(sessions: list[dict], splits: list[Split]) -> dict:
    """Report campaigns observed in multiple fold windows."""
    windows = []
    for split in splits:
        def families(start, end):
            return {s["generator_family"] for s in sessions
                    if "generator_family" in s and start <= s["first_seen"] <= end}
        train = families(split.train_start, split.train_end)
        test = families(split.test_start, split.test_end)
        windows.append(dict(fold=split.name, recurring=len(train & test),
                            unseen=len(test - train), test_families=len(test)))
    return {"basis": "generator family, for audit only", "folds": windows}


def _parse_time(value) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    raise ValueError(f"Cannot parse time: {value}")
