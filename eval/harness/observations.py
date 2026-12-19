"""Offline fixture labels. Opaque identifiers only, no network or command execution."""
from collections import Counter
from datetime import datetime, timezone
import random
import statistics
import time
import uuid

import psutil

from ml.triage.checks import KEY
from ml.triage.engine import Engine


def join_outcomes(sessions, labels):
    """Require a unique match in both directions on endpoint and time overlap."""
    if len({s["id"] for s in sessions}) != len(sessions):
        raise ValueError("Duplicate observations")
    if len({r["run_id"] for r in labels}) != len(labels):
        raise ValueError("Duplicate runs")
    by_session = {}
    for s in sessions:
        endpoint = s.get("source"), s.get("port")
        by_session[s["id"]] = [
            r for r in labels if all(endpoint) and endpoint == (r["source"], r["port"])
            and s["start"] <= r["end"] and r["start"] <= s["end"]]
    counts = Counter(r["run_id"] for items in by_session.values() for r in items)
    joined = {}
    for sid, matches in by_session.items():
        if len(matches) == 1 and counts[matches[0]["run_id"]] == 1:
            joined[sid] = matches[0]
    return joined, dict(matched=len(joined), unknown=sum(not v for v in by_session.values()),
                        ambiguous=sum(bool(v) for v in by_session.values()) - len(joined),
                        unused_labels=len(labels) - len(joined))


def fixture(kind):
    """In-memory records. Markers carry no runnable instructions."""
    if kind in ("reference_order", "changed_order", "long_gaps"):
        order = "BCDA" if kind == "changed_order" else "ABCD"
        rows = [dict(eventid="cowrie.login.failed", username="test-label", password="opaque-"+t)
                for t in order]
    elif kind == "client_change":
        rows = [dict(eventid="cowrie.client.version", version="fixture-new")]
    else:
        markers = ("indigo", "umber", "saffron") if kind == "new_sequence" else ("blue", "red", "green")
        rows = [dict(eventid="cowrie.command.input", input="marker-"+t) for t in markers]
        if kind == "irregular_timing":
            rows[0]["tty_gaps_ms"] = [22, 55, 137, 180, 41]
    rows.append(dict(eventid="cowrie.session.closed"))
    return [(n * (30 if kind == "long_gaps" else 1), row) for n, row in enumerate(rows)]


def scenario_check(seed):
    rng = random.Random(seed)
    origin = datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp()
    engine = Engine(KEY)
    observations, labels, flags = [], [], {}
    for i in range(105):
        warm = i < 100
        kind = (("reference_order", "reference_sequence")[i % 2] if warm else
                ("changed_order", "long_gaps", "irregular_timing", "new_sequence", "client_change")[i-100])
        sid = f"s{i}"
        start = origin + (i * 120 if warm else 86400 + (i - 100) * 120)
        events = fixture(kind)
        for offset, event in events:
            outcome = engine.ingest(sid, event, start + offset)
        if warm:
            continue
        meta = dict(source="fixture", port=i+1, start=start, end=start+events[-1][0])
        observations.append(dict(id=sid, **meta))
        flags[sid] = dict(flag_event=outcome.latency, seconds=outcome.seconds,
                          missed=outcome.latency is None, final_priority=outcome.priority)
        labels.append(dict(run_id=str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                           scenario=kind, **meta))
    joined, coverage = join_outcomes(observations, labels)
    return dict(burn_in=100, coverage=coverage,
                scenarios={r["scenario"]:dict(**flags[sid], run_id=r["run_id"],
                    utc=datetime.fromtimestamp(r["start"], timezone.utc).isoformat())
                    for sid, r in joined.items()})


def performance(sessions):
    """Measure the unmodified online engine, separately from the frozen models."""
    engine = Engine(KEY)
    process = psutil.Process()
    latencies, rss = [], []
    started = time.perf_counter()
    for i, session in enumerate(sessions):
        for event in session["events"]:
            before = time.perf_counter()
            engine.ingest(session["id"], event["row"], event["at"])
            latencies.append((time.perf_counter() - before)*1000)
        if i % 10 == 0:
            rss.append(process.memory_info().rss)
    seconds = time.perf_counter() - started
    return dict(events=len(latencies), elapsed_seconds=seconds, throughput=len(latencies)/seconds,
                median_ms=statistics.median(latencies),
                p95_ms=statistics.quantiles(latencies, n=100, method="inclusive")[94],
                peak_sampled_rss=max(rss), steady_median_rss=statistics.median(rss[-10:]),
                last_samples_rss=rss[-10:], session_count=len(engine.active),
                campaign_count=len(engine.index.groups), ids=len(engine.seen))
