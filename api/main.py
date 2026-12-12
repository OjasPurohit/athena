"""
=============================================================================
Project Athena — Stage 5: Custom SOC Dashboard Backend
=============================================================================
File: api/main.py

Architecture:
  Elasticsearch (port 9200)
    ├── cowrie-logs-*     (raw honeypot events)
    ├── athena-sessions   (aggregated + ML-scored sessions)
    └── athena-alerts     (confirmed anomaly alerts)
          │
          ▼
  FastAPI (port 8000)
    ├── Background Auto-Scorer (runs ML pipeline automatically on new logs)
    ├── GET  /api/stats            → aggregate KPIs + latest session verdict
    ├── GET  /api/sessions         → recent ML-scored sessions
    ├── GET  /api/alerts           → recent anomaly alerts
    ├── GET  /api/feed             → deduplicated raw Cowrie event stream
    ├── POST /api/simulate/{mode}  → 1-click live SSH attack/benign simulator
    └── WS   /ws/live              → broadcasts snapshot every 2s
=============================================================================
"""

import os
import sys
import asyncio
import json
import logging
import socket
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from elasticsearch import Elasticsearch

# Ensure project root is on sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ml.anomaly_detector import AthenaSessionPipeline
from scripts.simulate_attack import (
    SCENARIOS,
    WALKTHROUGH_ORDER,
    HoneypotUnreachableError,
    SimulationCancelled,
    list_scenarios,
    probe_honeypot,
    run_scenario,
    run_ddos_replay,
    iter_ddos_replay_frames,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
ES_HOST = os.getenv("ELASTICSEARCH_HOST", "http://localhost:9200")
ES_REQUEST_TIMEOUT = float(os.getenv("ATHENA_ES_TIMEOUT_S", "1.5"))
POLL_INTERVAL_SECONDS = 2   # Fast 2s WebSocket refresh cadence
MAX_FEED_EVENTS = 40        # Raw events in the live feed
MAX_SESSIONS = 30           # Sessions in the sessions endpoint
MAX_ALERTS = 25             # Alerts in the alerts endpoint

INDEX_RAW      = "cowrie-logs-*"
INDEX_SESSIONS = "athena-sessions"
INDEX_ALERTS   = "athena-alerts"

# Relevant security event types for the live telemetry stream (filters out noisy kex/version spam)
MEANINGFUL_EVENT_IDS = [
    "cowrie.login.failed",
    "cowrie.login.success",
    "cowrie.command.input",
    "cowrie.command.failed",
    "cowrie.session.connect",
    "cowrie.session.closed",
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("AthenaAPI")

es = Elasticsearch(
    ES_HOST,
    request_timeout=ES_REQUEST_TIMEOUT,
    retry_on_timeout=False,
    max_retries=0,
)
_es_available: bool | None = None
_es_checked_at: float = 0.0
_ml_pipeline: AthenaSessionPipeline | None = None
_last_raw_count: int = -1
_sim_lock = asyncio.Lock()
_demo_cancel = False

# Global snapshot cache shared across all WebSocket connections
_snapshot: dict[str, Any] = {}
_ws_clients: set[WebSocket] = set()

# Dashboard scenario runner / guided walkthrough state (polled via REST)
_demo_state: dict[str, Any] = {
    "phase": "idle",  # idle | running | completed | failed | cancelled
    "current_mode": None,
    "progress": None,
    "steps": [],
    "summary": None,
    "started_at": None,
    "finished_at": None,
    "error": None,
}

HONEYPOT_HOST = os.getenv("HONEYPOT_HOST", "localhost")
HONEYPOT_PORT = int(os.getenv("HONEYPOT_PORT", "2222"))
INGEST_WAIT_S = float(os.getenv("ATHENA_INGEST_WAIT_S", "1.8"))


def _es_is_up(force: bool = False) -> bool:
    """Fast TCP check (cached) so an offline cluster never blocks the API thread pool."""
    global _es_available, _es_checked_at
    now = time.monotonic()
    if not force and _es_available is not None and (now - _es_checked_at) < 5.0:
        return _es_available
    host = "localhost"
    port = 9200
    if ES_HOST.startswith("http://"):
        rest = ES_HOST[7:]
        if ":" in rest:
            host, port_str = rest.split(":", 1)
            port = int(port_str.split("/")[0])
        else:
            host = rest.split("/")[0]
    try:
        with socket.create_connection((host, port), timeout=1.0):
            _es_available = True
    except OSError:
        _es_available = False
    _es_checked_at = now
    return bool(_es_available)


def _empty_snapshot() -> dict[str, Any]:
    return {
        "type": "snapshot",
        "stats": {
            "total_raw_events": 0,
            "total_sessions": 0,
            "total_alerts": 0,
            "benign_sessions": 0,
            "active_alerts": 0,
            "avg_anomaly_score": 0.0,
            "max_anomaly_score": 0.0,
            "latest_anomaly_score": 0.0,
            "latest_session": None,
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "infrastructure_ok": False,
        },
        "sessions": [],
        "alerts": [],
        "feed": [],
    }


def _get_pipeline() -> AthenaSessionPipeline:
    global _ml_pipeline
    if _ml_pipeline is None:
        _ml_pipeline = AthenaSessionPipeline(es)
    return _ml_pipeline


# ---------------------------------------------------------------------------
# Elasticsearch query helpers
# ---------------------------------------------------------------------------

def _query_sessions(limit: int = MAX_SESSIONS) -> list[dict]:
    """
    Retrieve the most recent ML-scored sessions from athena-sessions.
    Sorted by start_time descending so newest sessions appear first.
    """
    try:
        r = es.search(index=INDEX_SESSIONS, body={
            "size": limit,
            "sort": [{"start_time": {"order": "desc", "unmapped_type": "date"}}],
            "query": {"match_all": {}},
        })
        return [h["_source"] for h in r["hits"]["hits"]]
    except Exception as e:
        logger.warning(f"sessions query failed: {e}")
        return []


def _query_alerts(limit: int = MAX_ALERTS) -> list[dict]:
    """
    Retrieve the most recent anomaly alerts from athena-alerts.
    Sorted by start_time descending — most recent alert at top.
    """
    try:
        r = es.search(index=INDEX_ALERTS, body={
            "size": limit,
            "sort": [{"start_time": {"order": "desc", "unmapped_type": "date"}}],
            "query": {"match_all": {}},
        })
        return [h["_source"] for h in r["hits"]["hits"]]
    except Exception as e:
        logger.warning(f"alerts query failed: {e}")
        return []


def _query_feed(limit: int = MAX_FEED_EVENTS) -> list[dict]:
    """
    Retrieve the most recent meaningful Cowrie events from cowrie-logs-*,
    deduplicated so container restarts never produce duplicate lines.
    """
    try:
        r = es.search(index=INDEX_RAW, body={
            "size": limit * 3,
            "sort": [{"timestamp": {"order": "desc", "unmapped_type": "date"}}],
            "query": {
                "terms": {"eventid.keyword": MEANINGFUL_EVENT_IDS}
            },
            "_source": ["session", "src_ip", "eventid", "timestamp",
                        "message", "username", "password", "input"],
        })
        hits = [h["_source"] for h in r["hits"]["hits"]]
    except Exception:
        hits = []

    # Fallback if eventid.keyword wasn't mapped
    if not hits:
        try:
            r = es.search(index=INDEX_RAW, body={
                "size": limit * 3,
                "sort": [{"timestamp": {"order": "desc", "unmapped_type": "date"}}],
                "query": {"match_all": {}},
                "_source": ["session", "src_ip", "eventid", "timestamp",
                            "message", "username", "password", "input"],
            })
            hits = [
                h["_source"] for h in r["hits"]["hits"]
                if h["_source"].get("eventid") in MEANINGFUL_EVENT_IDS
            ]
        except Exception as e:
            logger.warning(f"feed query failed: {e}")
            return []

    deduped = []
    seen = set()
    for evt in hits:
        key = (
            evt.get("session", ""),
            evt.get("timestamp", ""),
            evt.get("eventid", ""),
            str(evt.get("message", "")),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(evt)
        if len(deduped) >= limit:
            break

    return deduped


def _query_stats(recent_sessions: list[dict]) -> dict[str, Any]:
    """
    Aggregate counts and KPIs from all three indices.
    Includes both global aggregates AND the latest session's live score/features
    so the Threat Detector gauge responds immediately to new sessions.
    """
    total_raw = 0
    try:
        r = es.count(index=INDEX_RAW)
        total_raw = r["count"]
    except Exception:
        pass

    total_sessions, total_alerts = 0, 0
    avg_score, max_score = 0.0, 0.0

    try:
        r = es.count(index=INDEX_SESSIONS)
        total_sessions = r["count"]
    except Exception:
        pass

    try:
        r = es.count(index=INDEX_ALERTS)
        total_alerts = r["count"]
    except Exception:
        pass

    try:
        r = es.search(index=INDEX_SESSIONS, body={
            "size": 0,
            "aggs": {
                "avg_score": {"avg": {"field": "anomaly_score"}},
                "max_score": {"max": {"field": "anomaly_score"}},
            }
        })
        avg_score = round(r["aggregations"]["avg_score"]["value"] or 0.0, 4)
        max_score = round(r["aggregations"]["max_score"]["value"] or 0.0, 4)
    except Exception:
        pass

    latest_session = recent_sessions[0] if recent_sessions else None
    latest_score = round(float(latest_session.get("anomaly_score", 0.0)), 4) if latest_session else max_score

    return {
        "total_raw_events": total_raw,
        "total_sessions": total_sessions,
        "total_alerts": total_alerts,
        "benign_sessions": max(0, total_sessions - total_alerts),
        "active_alerts": total_alerts,
        "avg_anomaly_score": avg_score,
        "max_anomaly_score": max_score,
        "latest_anomaly_score": latest_score,
        "latest_session": latest_session,
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }


def _evaluate_scenario_outcome(mode: str, simulation: dict[str, Any], session: dict | None) -> dict[str, Any]:
    """Compare wire-level simulation results with the latest ML-scored session."""
    meta = SCENARIOS.get(mode, {})
    outcome: dict[str, Any] = {
        "mode": mode,
        "label": meta.get("label", mode),
        "simulation_ok": bool(simulation.get("ok")),
        "simulation_error": simulation.get("error"),
        "simulation_duration_s": simulation.get("duration_s"),
        "expected_anomaly": meta.get("expected_anomaly"),
        "expected_method": meta.get("expected_method"),
        "expected_summary": meta.get("expected"),
        "session_id": session.get("session_id") if session else None,
        "anomaly_score": None,
        "is_anomaly": None,
        "detection_method": None,
        "flag_reason": None,
        "login_attempts_per_min": None,
        "command_count": None,
        "unique_usernames": None,
        "verification": "unknown",
        "verification_detail": None,
    }

    if not simulation.get("ok"):
        outcome["verification"] = "failed"
        outcome["verification_detail"] = simulation.get("error") or "Simulation did not complete on the honeypot."
        return outcome

    if not session:
        outcome["verification"] = "failed"
        outcome["verification_detail"] = "No ML-scored session found after ingestion (check Filebeat / Elasticsearch)."
        return outcome

    score = float(session.get("anomaly_score", 0.0))
    is_anomaly = bool(session.get("is_anomaly", score >= 0.5))
    method = session.get("detection_method") or ("RULE_PREFILTER" if is_anomaly else "BENIGN")

    outcome.update({
        "anomaly_score": round(score, 4),
        "is_anomaly": is_anomaly,
        "detection_method": method,
        "flag_reason": session.get("flag_reason"),
        "login_attempts_per_min": session.get("login_attempts_per_min"),
        "command_count": session.get("command_count"),
        "unique_usernames": session.get("unique_usernames"),
    })

    expected_anomaly = meta.get("expected_anomaly")
    if expected_anomaly is False:
        if not is_anomaly and score < 0.5:
            outcome["verification"] = "passed"
            outcome["verification_detail"] = f"Baseline session scored {score:.3f} (< 0.50 threshold)."
        else:
            outcome["verification"] = "unexpected"
            outcome["verification_detail"] = f"Expected benign baseline but score={score:.3f}, anomaly={is_anomaly}."
    elif expected_anomaly is True:
        if is_anomaly or score >= 0.5:
            outcome["verification"] = "passed"
            outcome["verification_detail"] = (
                f"Attack session flagged (score {score:.3f}, method {method})."
            )
        else:
            outcome["verification"] = "unexpected"
            outcome["verification_detail"] = f"Expected attack detection but score={score:.3f}."
    else:
        outcome["verification"] = "passed"
        outcome["verification_detail"] = "Scenario completed; review session metrics manually."

    return outcome


def _build_walkthrough_summary(steps: list[dict[str, Any]]) -> dict[str, Any]:
    outcomes = [s.get("outcome") for s in steps if s.get("outcome")]
    passed = sum(1 for o in outcomes if o and o.get("verification") == "passed")
    failed = sum(1 for o in outcomes if o and o.get("verification") == "failed")
    unexpected = sum(1 for o in outcomes if o and o.get("verification") == "unexpected")
    total_sim_s = sum((s.get("simulation") or {}).get("duration_s") or 0 for s in steps)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scenario_count": len(steps),
        "passed": passed,
        "failed": failed,
        "unexpected": unexpected,
        "total_simulation_duration_s": round(total_sim_s, 2),
        "comparisons": [
            {
                "mode": o.get("mode"),
                "label": o.get("label"),
                "score": o.get("anomaly_score"),
                "is_anomaly": o.get("is_anomaly"),
                "detection_method": o.get("detection_method"),
                "command_count": o.get("command_count"),
                "login_rate_per_min": o.get("login_attempts_per_min"),
                "unique_usernames": o.get("unique_usernames"),
                "verification": o.get("verification"),
                "detail": o.get("verification_detail"),
                "flag_reason": o.get("flag_reason"),
            }
            for o in outcomes
        ],
        "narrative": (
            "Guided walkthrough comparing benign baseline traffic against rule-detected "
            "attack sessions using live Cowrie telemetry and Isolation Forest scoring."
        ),
    }


def _set_demo_progress(payload: dict[str, Any]) -> None:
    _demo_state["progress"] = payload


def _should_cancel_demo() -> bool:
    return _demo_cancel


def _run_single_scenario_sync(mode: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run one scenario, wait for ingestion, score ML, return (simulation, snapshot)."""
    sim = run_scenario(
        mode,
        HONEYPOT_HOST,
        HONEYPOT_PORT,
        progress=_set_demo_progress,
        should_stop=_should_cancel_demo,
    )
    time.sleep(INGEST_WAIT_S)
    snap = _build_snapshot(force_ml_eval=True)
    return sim, snap


def _build_snapshot(force_ml_eval: bool = False) -> dict[str, Any]:
    """
    Assembles the full data payload that gets broadcast to WebSocket clients.
    Automatically triggers ML session evaluation whenever new raw logs arrive!
    """
    global _last_raw_count
    if not _es_is_up():
        snap = _empty_snapshot()
        snap["stats"]["infrastructure_ok"] = False
        return snap

    try:
        raw_count = es.count(index=INDEX_RAW)["count"]
    except Exception:
        raw_count = 0

    if force_ml_eval or (raw_count != _last_raw_count and raw_count > 0):
        try:
            pipeline = _get_pipeline()
            pipeline.evaluate_and_index_sessions()
            _last_raw_count = raw_count
        except Exception as e:
            logger.warning(f"Auto ML evaluation warning: {e}")

    sessions = _query_sessions()
    alerts = _query_alerts()
    feed = _query_feed()
    stats = _query_stats(sessions)
    stats["infrastructure_ok"] = True

    return {
        "type": "snapshot",
        "stats": stats,
        "sessions": sessions,
        "alerts": alerts,
        "feed": feed,
    }


async def _broadcast_snapshot(snap: dict[str, Any]):
    """Pushes a snapshot immediately to all connected WebSocket clients."""
    payload = json.dumps(snap, default=str)
    dead = set()
    for ws in _ws_clients.copy():
        try:
            await ws.send_text(payload)
        except Exception:
            dead.add(ws)
    _ws_clients.difference_update(dead)


async def _poll_loop():
    """
    Runs forever in the background, querying ES every POLL_INTERVAL_SECONDS
    and pushing updates to connected WebSocket clients.
    """
    global _snapshot
    while True:
        try:
            snap = await asyncio.to_thread(_build_snapshot, False)
            _snapshot = snap
            await _broadcast_snapshot(snap)
        except Exception as e:
            logger.error(f"Poll loop error: {e}")

        await asyncio.sleep(POLL_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_poll_loop())
    logger.info("Athena API started — auto-evaluating ML & polling Elasticsearch every %ds", POLL_INTERVAL_SECONDS)
    yield
    task.cancel()
    logger.info("Athena API shutting down.")


app = FastAPI(
    title="Athena SOC API",
    description="Real-time honeypot telemetry, ML anomaly detection, and live attack simulation API",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# HTTP REST endpoints
# ---------------------------------------------------------------------------

@app.get("/api/stats")
async def get_stats():
    if _snapshot:
        return _snapshot.get("stats", {})
    snap = await asyncio.to_thread(_build_snapshot, False)
    return snap.get("stats", {})


@app.get("/api/sessions")
async def get_sessions(limit: int = MAX_SESSIONS):
    if _snapshot:
        return _snapshot.get("sessions", [])[:limit]
    return await asyncio.to_thread(_query_sessions, limit)


@app.get("/api/alerts")
async def get_alerts(limit: int = MAX_ALERTS):
    if _snapshot:
        return _snapshot.get("alerts", [])[:limit]
    return await asyncio.to_thread(_query_alerts, limit)


@app.get("/api/feed")
async def get_feed(limit: int = MAX_FEED_EVENTS):
    if _snapshot:
        return _snapshot.get("feed", [])[:limit]
    return await asyncio.to_thread(_query_feed, limit)


@app.post("/api/simulate/{mode}")
async def simulate_traffic(mode: str):
    """
    One-click simulation endpoint invoked directly from the SOC Dashboard UI
    (or via API). Generates real SSH traffic against Cowrie port 2222, waits
    briefly for Filebeat ingestion, runs ML scoring, and broadcasts the new
    state to all connected WebSocket clients.

    The 'ddos-replay' mode is a synthetic in-memory replay that does not
    generate network traffic or require a running honeypot.
    """
    global _snapshot
    if mode not in SCENARIOS:
        raise HTTPException(
            status_code=400,
            detail="Invalid mode. Choose 'brute-force', 'spray', 'benign', or 'ddos-replay'.",
        )

    if _demo_state.get("phase") in ("running", "starting"):
        raise HTTPException(status_code=409, detail="Guided walkthrough is running. Cancel it or wait for completion.")

    # DDoS replay is synthetic — no honeypot, no ingestion wait, no ES write
    if mode == "ddos-replay":
        async with _sim_lock:
            try:
                sim_result = await asyncio.to_thread(run_ddos_replay)
            except SimulationCancelled as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

        # Evaluate outcome for the synthetic replay
        sessions = sim_result.get("session_details", [])
        latest_session = sessions[0] if sessions else None
        outcome = _evaluate_scenario_outcome(mode, sim_result, latest_session)
        return {
            "status": "ok" if sim_result.get("ok") else "error",
            "simulation": sim_result,
            "latest_session": latest_session,
            "outcome": outcome,
        }

    async with _sim_lock:
        try:
            sim_result, snap = await asyncio.to_thread(_run_single_scenario_sync, mode)
        except HoneypotUnreachableError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except SimulationCancelled as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        _snapshot = snap
        await _broadcast_snapshot(snap)
        latest = snap["stats"].get("latest_session")
        outcome = _evaluate_scenario_outcome(mode, sim_result, latest)
        return {
            "status": "ok" if sim_result.get("ok") else "error",
            "simulation": sim_result,
            "latest_session": latest,
            "outcome": outcome,
        }


@app.get("/api/demo/ddos-replay/stream")
async def stream_ddos_replay():
    async def stream():
        frames = iter_ddos_replay_frames()
        origin = time.monotonic()
        while (frame := await asyncio.to_thread(next, frames, None)) is not None:
            await asyncio.sleep(max(0, origin + frame["elapsed"] - time.monotonic()))
            yield f"data: {json.dumps(frame)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/demo/scenarios")
async def get_demo_scenarios():
    return {"order": WALKTHROUGH_ORDER, "scenarios": list_scenarios()}


@app.get("/api/demo/status")
async def get_demo_status():
    honeypot = await asyncio.to_thread(probe_honeypot, HONEYPOT_HOST, HONEYPOT_PORT)
    es_ok = _es_is_up()
    return {
        "honeypot": honeypot,
        "elasticsearch": {"ok": es_ok, "host": ES_HOST},
        "runner": dict(_demo_state),
        "ingest_wait_s": INGEST_WAIT_S,
    }


@app.get("/api/demo/walkthrough")
async def get_walkthrough_state():
    return _demo_state


@app.post("/api/demo/walkthrough/cancel")
async def cancel_walkthrough():
    global _demo_cancel
    _demo_cancel = True
    if _demo_state.get("phase") == "running":
        _demo_state["error"] = "Cancellation requested"
    return {"status": "ok", "runner": _demo_state}


async def _execute_walkthrough():
    global _snapshot, _demo_cancel
    async with _sim_lock:
        steps: list[dict[str, Any]] = []
        _demo_state["steps"] = steps
        _demo_state["phase"] = "running"
        _demo_state["started_at"] = datetime.now(timezone.utc).isoformat()
        _demo_state["finished_at"] = None
        _demo_state["error"] = None
        _demo_state["summary"] = None

        try:
            for mode in WALKTHROUGH_ORDER:
                if _demo_cancel:
                    raise SimulationCancelled("Walkthrough cancelled by operator")

                _demo_state["current_mode"] = mode
                step: dict[str, Any] = {
                    "mode": mode,
                    "label": SCENARIOS[mode]["label"],
                    "status": "running",
                    "started_at": datetime.now(timezone.utc).isoformat(),
                    "simulation": None,
                    "outcome": None,
                }
                steps.append(step)
                _demo_state["steps"] = list(steps)

                try:
                    sim, snap = await asyncio.to_thread(_run_single_scenario_sync, mode)
                    _snapshot = snap
                    await _broadcast_snapshot(snap)
                    latest = snap["stats"].get("latest_session")
                    outcome = _evaluate_scenario_outcome(mode, sim, latest)
                    step["simulation"] = sim
                    step["outcome"] = outcome
                    step["finished_at"] = datetime.now(timezone.utc).isoformat()
                    if not sim.get("ok"):
                        step["status"] = "failed"
                        _demo_state["phase"] = "failed"
                        _demo_state["error"] = sim.get("error") or "Simulation failed"
                        break
                    if outcome.get("verification") == "failed":
                        step["status"] = "failed"
                        _demo_state["phase"] = "failed"
                        _demo_state["error"] = outcome.get("verification_detail")
                        break
                    step["status"] = "completed"
                    if outcome.get("verification") == "unexpected":
                        step["status"] = "completed_with_warnings"
                except SimulationCancelled as exc:
                    step["status"] = "cancelled"
                    step["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _demo_state["phase"] = "cancelled"
                    _demo_state["error"] = str(exc)
                    break
                except HoneypotUnreachableError as exc:
                    step["status"] = "failed"
                    step["finished_at"] = datetime.now(timezone.utc).isoformat()
                    _demo_state["phase"] = "failed"
                    _demo_state["error"] = str(exc)
                    break

                _demo_state["steps"] = list(steps)
                await asyncio.sleep(0.4)

            if _demo_state["phase"] == "running":
                _demo_state["phase"] = "completed"

        finally:
            _demo_state["current_mode"] = None
            _demo_state["progress"] = None
            _demo_state["finished_at"] = datetime.now(timezone.utc).isoformat()
            _demo_state["summary"] = _build_walkthrough_summary(steps)
            _demo_cancel = False


@app.post("/api/demo/walkthrough")
async def start_walkthrough():
    global _demo_cancel
    if _demo_state.get("phase") in ("running", "starting"):
        raise HTTPException(status_code=409, detail="A walkthrough is already running.")

    honeypot = await asyncio.to_thread(probe_honeypot, HONEYPOT_HOST, HONEYPOT_PORT)
    if not honeypot.get("ok"):
        raise HTTPException(
            status_code=503,
            detail=honeypot.get("error") or "Honeypot is not reachable on localhost:2222.",
        )

    _demo_cancel = False
    _demo_state.clear()
    _demo_state.update({
        "phase": "starting",
        "current_mode": None,
        "progress": None,
        "steps": [],
        "summary": None,
        "started_at": None,
        "finished_at": None,
        "error": None,
    })
    asyncio.create_task(_execute_walkthrough())

    return {"status": "started", "runner": _demo_state}


@app.get("/api/demo/summary")
async def get_demo_summary():
    if _demo_state.get("summary"):
        return _demo_state["summary"]
    raise HTTPException(status_code=404, detail="No walkthrough summary yet. Run the guided demo first.")


@app.get("/health")
async def health():
    es_ok, honeypot = await asyncio.gather(
        asyncio.to_thread(_es_is_up, True),
        asyncio.to_thread(probe_honeypot, HONEYPOT_HOST, HONEYPOT_PORT, 1.5),
    )
    return {
        "status": "ok",
        "elasticsearch": es_ok,
        "honeypot": honeypot.get("ok", False),
        "ready_for_demo": es_ok and honeypot.get("ok", False),
    }


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    await websocket.accept()
    _ws_clients.add(websocket)
    logger.info(f"WS client connected. Active clients: {len(_ws_clients)}")

    try:
        if _snapshot:
            await websocket.send_text(json.dumps(_snapshot, default=str))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        _ws_clients.discard(websocket)
        logger.info(f"WS client disconnected. Active clients: {len(_ws_clients)}")
