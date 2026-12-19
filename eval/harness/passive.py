"""Passive, aggregate-only external check for locally approved Cowrie JSONL."""
import argparse
import gzip
import json
import math
from pathlib import Path

from ml.triage.engine import Engine
from .splitter import _parse_time


def replay(rows):
    """Accept one chronological stream. Never emit raw records, labels or source identifiers."""
    engine = Engine()
    last = -math.inf
    counts = {"rows": 0, "invalid": 0, "duplicate_or_late": 0, "scored": 0,
              "closed": 0, "admissions": 0, "ensemble_scores": 0}
    for line in rows:
        counts["rows"] += 1
        try:
            data = json.loads(line)
            if not isinstance(data, dict) or not isinstance(data.get("session"), str) or not data["session"]:
                raise ValueError
            if not isinstance(data.get("eventid"), str) or not data["eventid"].startswith("cowrie."):
                raise ValueError
            value = data["timestamp"]
            if isinstance(value, str):
                from datetime import datetime
                if datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is None:
                    raise ValueError
            stamp = _parse_time(value).timestamp()
            if not math.isfinite(stamp):
                raise ValueError
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            counts["invalid"] += 1
            continue
        if stamp < last:
            raise ValueError("External stream must be globally chronological")
        last = stamp
        row = {k:data[k] for k in ("eventid", "input", "username", "password", "version",
                                 "src_ip", "hassh", "tty_gaps_ms") if k in data}
        result = engine.ingest(data["session"], row, stamp)
        if result is None:
            counts["duplicate_or_late"] += 1
            continue
        counts["scored"] += 1
        counts["closed"] += int(result.closed)
        counts["admissions"] += int(result.latency == result.count)
        counts["ensemble_scores"] += int("D6" in result.scores)
    if not counts["scored"]:
        raise ValueError("No usable Cowrie observations")
    return {"evidence": "Unlabelled local observations. Ranking accuracy cannot be inferred.",
            "scope": "Independent online replay with fresh state and no supervised labels",
            "counts":counts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    reader = gzip.open if args.source.suffix == ".gz" else open
    with reader(args.source, "rt", encoding="utf8") as stream:
        print(json.dumps(replay(stream), indent=2))


if __name__ == "__main__":
    main()
