"""Long-running bounded-state soak with durable periodic measurements."""
from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil

from ml.triage.campaigns import CampaignIndex
from ml.triage.checks import KEY, series
from ml.triage.engine import Engine


def run_soak(
    duration_seconds: float = 7200,
    sample_interval: float = 300,
    output_path: str | Path = "eval/results/soak-2h.json",
) -> dict:
    if duration_seconds <= 0 or sample_interval <= 0:
        raise ValueError("duration_seconds and sample_interval must be positive")
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    engine = Engine(KEY, capacity=64, ttl=86400)
    engine.index = CampaignIndex(capacity=32)
    process = psutil.Process()
    rng = np.random.default_rng(712)
    started = time.perf_counter()
    next_sample = started + sample_interval
    samples = []
    events = 0
    session = 0
    output = {
        "source": "SYNTHETIC isolated engine; no network or external services",
        "status": "running",
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "requested_duration_seconds": duration_seconds,
        "sample_interval_seconds": sample_interval,
        "events": 0,
        "samples": [],
    }

    def sample(now: float):
        bounds = {
            "active_sessions": len(engine.active),
            "campaigns": len(engine.index.groups),
            "event_ids": len(engine.seen),
            "lsh_buckets": len(engine.index.buckets),
        }
        assert bounds["active_sessions"] <= 64
        assert bounds["campaigns"] <= 32
        assert bounds["event_ids"] <= 8192
        assert bounds["lsh_buckets"] <= 32 * 16
        samples.append({
            "elapsed_seconds": round(now - started, 3),
            "rss_bytes": process.memory_info().rss,
            "events": events,
            "sessions_started": session,
            **bounds,
        })
        output["events"] = events
        output["samples"] = samples
        output["bounds"] = bounds
        output["last_write_utc"] = datetime.now(timezone.utc).isoformat()
        temporary = output_path.with_suffix(output_path.suffix + ".tmp")
        temporary.write_text(json.dumps(output, indent=2), encoding="utf-8")
        temporary.replace(output_path)

    while (now := time.perf_counter()) - started < duration_seconds:
        for at, row in series(session, session * 45, session % 100, float(rng.uniform(0.1, 4))):
            engine.ingest(str(session), row, at, day=session // 100)
            events += 1
        session += 1
        if now >= next_sample:
            sample(now)
            next_sample = now + sample_interval

    sample(time.perf_counter())
    output["status"] = "completed"
    output["finished_utc"] = datetime.now(timezone.utc).isoformat()
    output["elapsed_seconds"] = time.perf_counter() - started
    output["bounds"] = {
        key: samples[-1][key] for key in ("active_sessions", "campaigns", "event_ids", "lsh_buckets")
    } if samples else {}
    recent = samples[-5:] if len(samples) >= 5 else samples
    output["recent_rss_range_bytes"] = max(s["rss_bytes"] for s in recent) - min(s["rss_bytes"] for s in recent)
    output["interpretation"] = (
        "Bounded data-structure sizes are asserted throughout. RSS is reported as an operating-system "
        "measurement; a two-hour flat or declining trend is evidence against unbounded growth, not a proof "
        "that Python's allocator never retains arenas."
    )
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_text(json.dumps(output, indent=2), encoding="utf-8")
    temporary.replace(output_path)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Athena bounded-state soak")
    parser.add_argument("--seconds", type=float, default=7200)
    parser.add_argument("--interval", type=float, default=300)
    parser.add_argument("--output", default="eval/results/soak-2h.json")
    args = parser.parse_args()
    result = run_soak(args.seconds, args.interval, args.output)
    print(json.dumps({key: result[key] for key in (
        "status", "events", "elapsed_seconds", "bounds", "recent_rss_range_bytes"
    )}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
