"""
=============================================================================
Project Athena — Honeypot Traffic & Attack Simulation Engine
=============================================================================
Module: scripts.simulate_attack
Description:
    Generates real SSH traffic against the LOCAL Cowrie honeypot (default
    localhost:2222) to exercise the whole Athena detection pipeline.

    Optional hooks used by the dashboard's scenario runner:
      * progress(dict)  -> called after every attempt / command
      * should_stop()   -> polled between attempts; return True to cancel.
=============================================================================
"""

from __future__ import annotations

import argparse
import ipaddress
import logging
import os
import socket
import sys
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import paramiko

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [AttackSim] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("AttackSim")

DEFAULT_HOST = os.getenv("HONEYPOT_HOST", "localhost")
DEFAULT_PORT = int(os.getenv("HONEYPOT_PORT", "2222"))

CONNECT_TIMEOUT_S = 5.0
BANNER_TIMEOUT_S = 10.0
AUTH_TIMEOUT_S = 10.0

SPRAY_USERNAMES = [
    "admin", "ubuntu", "oracle", "postgres", "test",
    "guest", "deploy", "git", "ftpuser", "support",
]

BRUTE_FORCE_PASSWORDS = [
    "123456", "root", "admin", "12345678", "toor",
    "qwerty", "secret", "pass123", "letmein", "welcome",
    "cisco", "password123", "iloveyou", "master", "dragon",
]

BENIGN_COMMANDS = [
    "whoami",
    "uname -a",
    "uptime",
    "ls -la /var/log",
    "cat /etc/os-release",
    "df -h",
]

DEFAULT_BRUTE_FORCE_ATTEMPTS = 10
DEFAULT_ATTEMPT_DELAY_S = 0.06
BENIGN_COMMAND_PAUSE_S = 0.9

WALKTHROUGH_ORDER = ["benign", "brute-force", "spray"]

# DDoS replay is an in-memory synthetic scenario — not a live SSH simulation.
# It injects a fixed set of synthetic Cowrie events directly into the ML pipeline
# to demonstrate a distributed spike across multiple fictional source IPs.
DDOS_REPLAY_SOURCES = [
    "203.0.113.10",
    "203.0.113.11",
    "203.0.113.12",
    "203.0.113.13",
    "203.0.113.14",
    "203.0.113.15",
    "203.0.113.16",
    "203.0.113.17",
    "203.0.113.18",
    "203.0.113.19",
]

DDOS_REPLAY_ATTEMPTS_PER_SOURCE = 3  # Each source tries 3 passwords
DDOS_REPLAY_TIME_WINDOW_SECONDS = 15  # All attempts within 15 seconds
DDOS_REPLAY_PASSWORDS = ["admin", "root", "123456"]  # Common passwords tried


def generate_ddos_replay_events() -> list[dict[str, Any]]:
    """
    Generate a fixed set of synthetic Cowrie events simulating a distributed
    brute-force spike across multiple fictional source IPs.

    Returns a list of event dicts compatible with the ML pipeline's
    aggregate_sessions() input format. No network traffic is generated.
    """
    from datetime import datetime, timedelta, timezone

    base_time = datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    events = []

    for src_idx, src_ip in enumerate(DDOS_REPLAY_SOURCES):
        session_id = f"ddos-replay-{src_ip.replace('.', '-')}"
        # Stagger each source's attempts slightly within the time window
        for attempt_idx in range(DDOS_REPLAY_ATTEMPTS_PER_SOURCE):
            offset_seconds = (
                src_idx * (DDOS_REPLAY_TIME_WINDOW_SECONDS / len(DDOS_REPLAY_SOURCES))
                + attempt_idx * 0.5
            )
            timestamp = (base_time + timedelta(seconds=offset_seconds)).isoformat()
            password = DDOS_REPLAY_PASSWORDS[attempt_idx % len(DDOS_REPLAY_PASSWORDS)]
            events.append(
                {
                    "session": session_id,
                    "timestamp": timestamp,
                    "eventid": "cowrie.login.failed",
                    "src_ip": src_ip,
                    "username": "root",
                    "password": password,
                    "message": f"login attempt [root/{password}] failed",
                }
            )

    return events


def iter_ddos_replay_frames():
    """Score each new synthetic event using only evidence available at its timestamp."""
    from ml.anomaly_detector import AthenaSessionPipeline

    pipeline = AthenaSessionPipeline(None)
    events = sorted(generate_ddos_replay_events(), key=lambda event: event["timestamp"])
    by_session = {}
    sessions = {}
    feed = []
    history = []
    origin = datetime.fromisoformat(events[0]["timestamp"])
    for event in events:
        sid = event["session"]
        observed = by_session.setdefault(sid, [])
        observed.append(event)
        row = pipeline.score_session(pipeline.aggregate_sessions(observed)[sid])
        sessions[sid] = row
        history.append(row)
        feed.insert(0, event)
        latest_first = sorted(sessions.values(), key=lambda s: s["end_time"], reverse=True)
        alerts = [s for s in latest_first if s["is_anomaly"]]
        yield {
            "synthetic": True,
            "elapsed": (datetime.fromisoformat(event["timestamp"]) - origin).total_seconds(),
            "total": len(events),
            "feed": list(feed),
            "sessions": latest_first,
            "history": list(history),
            "alerts": alerts,
            "stats": {
                "total_raw_events": len(feed), "total_sessions": len(sessions),
                "total_alerts": len(alerts), "benign_sessions": len(sessions) - len(alerts),
                "active_alerts": len(alerts), "latest_session": row,
                "latest_anomaly_score": row["anomaly_score"],
                "max_anomaly_score": max(s["anomaly_score"] for s in latest_first),
                "avg_anomaly_score": sum(s["anomaly_score"] for s in latest_first) / len(sessions),
                "last_updated": event["timestamp"],
            },
        }


def run_ddos_replay(
    progress: Optional[ProgressCallback] = None,
    should_stop: Optional[StopCheck] = None,
    snapshot_callback: Optional[Callable[[dict[str, Any]], None]] = None,
) -> dict[str, Any]:
    """Return a summary for existing non-streaming callers."""
    result = {
        "mode": "ddos-replay",
        "label": "DDoS Traffic Replay (Synthetic)",
        "short": "DDoS Replay",
        "target": {"host": "in-memory", "port": 0},
        "started_at": _now_iso(),
        "finished_at": None,
        "duration_s": None,
        "ok": False,
        "error": None,
        "planned_attempts": len(DDOS_REPLAY_SOURCES) * DDOS_REPLAY_ATTEMPTS_PER_SOURCE,
        "attempts": 0,
        "failures": 0,
        "successes": 0,
        "errors": 0,
        "reconnects": 0,
        "commands_executed": 0,
        "events": [],
        "synthetic": True,
        "distinct_sources": len(DDOS_REPLAY_SOURCES),
        "time_window_seconds": DDOS_REPLAY_TIME_WINDOW_SECONDS,
        "session_ids": [],
    }

    t0 = time.perf_counter()

    try:
        for frame in iter_ddos_replay_frames():
            _check_stop(should_stop)
            count = frame["stats"]["total_raw_events"]
            _emit(progress, phase="ddos-replay", current=count, total=frame["total"],
                  message=f"Scored synthetic event {count}/{frame['total']}")
            if snapshot_callback:
                snapshot_callback(frame)
        result.update(
            attempts=count, failures=count, session_details=frame["sessions"],
            session_ids=[s["session_id"] for s in frame["sessions"]],
            sessions_scored=len(frame["sessions"]), alerts_generated=len(frame["alerts"]),
            alert_details=frame["alerts"],
        )
    except (SimulationCancelled,) as exc:
        result["error"] = str(exc)
        raise
    except Exception as exc:
        result["error"] = str(exc)
        logger.error(f"DDoS replay failed: {exc}")
    finally:
        _finish(result, t0)

    return result


SCENARIOS: dict[str, dict[str, Any]] = {
    "benign": {
        "label": "Benign sysadmin session",
        "short": "Benign",
        "summary": (
            f"Logs in as root:password (allowed by userdb.txt), opens a shell and runs "
            f"{len(BENIGN_COMMANDS)} diagnostic commands, then exits."
        ),
        "expected": "Scored below the 0.50 threshold (baseline inlier).",
        "expected_anomaly": False,
        "expected_method": "BENIGN",
        "planned_logins": 1,
        "planned_commands": len(BENIGN_COMMANDS),
    },
    "brute-force": {
        "label": "Brute-force attack",
        "short": "Brute-force",
        "summary": (
            f"One SSH connection guessing {DEFAULT_BRUTE_FORCE_ATTEMPTS} common passwords for "
            f"the single account 'root'. All guesses are rejected by the honeypot policy."
        ),
        "expected": "Tier-1 rule: >=5 failed logins at >=8 attempts/min -> CRITICAL.",
        "expected_anomaly": True,
        "expected_method": "RULE_PREFILTER",
        "planned_logins": DEFAULT_BRUTE_FORCE_ATTEMPTS,
        "planned_commands": 0,
    },
    "spray": {
        "label": "Credential spray attack",
        "short": "Credential spray",
        "summary": (
            f"One SSH connection trying the password 'password123' against "
            f"{len(SPRAY_USERNAMES)} different usernames."
        ),
        "expected": "Tier-1 rule: >=4 distinct usernames with >=3 failures -> CRITICAL.",
        "expected_anomaly": True,
        "expected_method": "RULE_PREFILTER",
        "planned_logins": len(SPRAY_USERNAMES),
        "planned_commands": 0,
    },
    "ddos-replay": {
        "label": "DDoS Traffic Replay (Synthetic)",
        "short": "DDoS Replay",
        "summary": (
            f"In-memory synthetic replay: {len(DDOS_REPLAY_SOURCES)} fictional source IPs "
            f"each attempting {DDOS_REPLAY_ATTEMPTS_PER_SOURCE} logins within "
            f"{DDOS_REPLAY_TIME_WINDOW_SECONDS}s. No network traffic generated."
        ),
        "expected": "Distributed spike across sources; each session scored by Isolation Forest.",
        "expected_anomaly": None,  # Depends on model output per session
        "expected_method": "ISOLATION_FOREST or RULE_PREFILTER",
        "planned_logins": len(DDOS_REPLAY_SOURCES) * DDOS_REPLAY_ATTEMPTS_PER_SOURCE,
        "planned_commands": 0,
    },
}

ProgressCallback = Callable[[dict[str, Any]], None]
StopCheck = Callable[[], bool]


class HoneypotUnreachableError(RuntimeError):
    """The local Cowrie honeypot did not accept a TCP/SSH connection."""


class SimulationCancelled(RuntimeError):
    """The caller asked the running scenario to stop."""


class TargetNotAllowedError(ValueError):
    """Refusing to generate traffic against a non-local target."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _emit(progress: Optional[ProgressCallback], **payload: Any) -> None:
    if progress is None:
        return
    try:
        progress(payload)
    except Exception as exc:  # pragma: no cover
        logger.debug(f"progress callback error ignored: {exc}")


def _check_stop(should_stop: Optional[StopCheck]) -> None:
    if should_stop is not None and should_stop():
        raise SimulationCancelled("Scenario cancelled by operator")


def is_local_target(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    addresses = {info[4][0] for info in infos}
    if not addresses:
        return False
    try:
        return all(ipaddress.ip_address(addr.split("%")[0]).is_loopback for addr in addresses)
    except ValueError:
        return False


def ensure_local_target(host: str, port: int) -> None:
    if is_local_target(host):
        return
    if os.getenv("ATHENA_ALLOW_NON_LOCAL", "").strip() in ("1", "true", "yes"):
        logger.warning(
            f"Non-local target {host}:{port} allowed by ATHENA_ALLOW_NON_LOCAL."
        )
        return
    raise TargetNotAllowedError(
        f"Refusing to generate SSH traffic against non-local target '{host}'."
    )


def test_ssh_connection(host: str, port: int, timeout: float = 3.0) -> bool:
    return bool(probe_honeypot(host, port, timeout=timeout)["ok"])


def probe_honeypot(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    timeout: float = 3.0,
) -> dict[str, Any]:
    started = time.perf_counter()
    result: dict[str, Any] = {
        "ok": False,
        "host": host,
        "port": port,
        "banner": None,
        "latency_ms": None,
        "error": None,
        "checked_at": _now_iso(),
    }
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            banner = sock.recv(256).decode("utf-8", errors="ignore").strip()
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if not banner.startswith("SSH-"):
            result["error"] = f"Port open but no SSH banner (got {banner[:40]!r})"
            return result
        result["ok"] = True
        result["banner"] = banner
        return result
    except socket.timeout:
        result["error"] = f"Timed out after {timeout:.0f}s waiting for {host}:{port}"
    except ConnectionRefusedError:
        result["error"] = (
            f"Connection refused on {host}:{port} (is the cowrie container running?)"
        )
    except OSError as exc:
        result["error"] = f"{exc.__class__.__name__}: {exc}"
    return result


def _open_transport(host: str, port: int) -> paramiko.Transport:
    try:
        sock = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_S)
    except OSError as exc:
        raise HoneypotUnreachableError(
            f"Cannot connect to honeypot at {host}:{port}: {exc}"
        ) from exc
    sock.settimeout(AUTH_TIMEOUT_S)
    transport = paramiko.Transport(sock)
    transport.banner_timeout = BANNER_TIMEOUT_S
    try:
        transport.start_client(timeout=BANNER_TIMEOUT_S)
    except (paramiko.SSHException, OSError) as exc:
        try:
            transport.close()
        except Exception:
            pass
        raise HoneypotUnreachableError(
            f"SSH handshake with {host}:{port} failed: {exc}"
        ) from exc
    return transport


def _base_result(mode: str, host: str, port: int) -> dict[str, Any]:
    scenario = SCENARIOS[mode]
    return {
        "mode": mode,
        "label": scenario["label"],
        "target": {"host": host, "port": port},
        "started_at": _now_iso(),
        "finished_at": None,
        "duration_s": None,
        "ok": False,
        "error": None,
        "planned_attempts": 0,
        "attempts": 0,
        "failures": 0,
        "successes": 0,
        "errors": 0,
        "reconnects": 0,
        "commands_executed": 0,
        "events": [],
    }


def _finish(result: dict[str, Any], t0: float) -> dict[str, Any]:
    result["finished_at"] = _now_iso()
    result["duration_s"] = round(time.perf_counter() - t0, 3)
    result["ok"] = result.get("error") is None
    return result


def _record(result: dict[str, Any], t0: float, kind: str, detail: str) -> None:
    if len(result["events"]) < 60:
        result["events"].append({
            "t": round(time.perf_counter() - t0, 3),
            "kind": kind,
            "detail": detail,
        })


def run_brute_force_attack(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    target_user: str = "root",
    attempts: int = DEFAULT_BRUTE_FORCE_ATTEMPTS,
    delay: float = DEFAULT_ATTEMPT_DELAY_S,
    progress: Optional[ProgressCallback] = None,
    should_stop: Optional[StopCheck] = None,
) -> dict[str, Any]:
    ensure_local_target(host, port)
    total = max(1, min(attempts, len(BRUTE_FORCE_PASSWORDS)))
    result = _base_result("brute-force", host, port)
    result["planned_attempts"] = total
    t0 = time.perf_counter()
    transport: paramiko.Transport | None = None

    logger.info(
        f"==> BRUTE-FORCE on {host}:{port} user={target_user!r} attempts={total}"
    )
    _emit(
        progress,
        phase="brute-force",
        status="running",
        current=0,
        total=total,
        message="Opening SSH transport",
    )

    try:
        transport = _open_transport(host, port)
        _record(result, t0, "connect", "SSH transport ready")

        for i in range(total):
            _check_stop(should_stop)
            pwd = BRUTE_FORCE_PASSWORDS[i]
            if transport is None or not transport.is_active():
                if transport is not None:
                    try:
                        transport.close()
                    except Exception:
                        pass
                result["reconnects"] += 1
                transport = _open_transport(host, port)
                _record(result, t0, "reconnect", f"Transport reopened ({i + 1}/{total})")

            result["attempts"] += 1
            try:
                transport.auth_password(target_user, pwd)
                result["successes"] += 1
                _record(result, t0, "auth_ok", f"{target_user}:{pwd}")
                logger.info(f"  [{i + 1}/{total}] AUTH_OK {target_user}:{pwd}")
            except paramiko.AuthenticationException:
                result["failures"] += 1
                _record(result, t0, "auth_fail", f"{target_user}:{pwd}")
                logger.info(f"  [{i + 1}/{total}] AUTH_FAIL {target_user}:{pwd}")
            except Exception as exc:
                result["errors"] += 1
                _record(result, t0, "error", str(exc))
                logger.warning(f"  [{i + 1}/{total}] ERROR {exc}")

            _emit(
                progress,
                phase="brute-force",
                status="running",
                current=i + 1,
                total=total,
                failures=result["failures"],
                message=f"Attempt {i + 1}/{total}",
            )
            if delay > 0 and i < total - 1:
                time.sleep(delay)

        logger.info(
            f"[+] Brute-force done: {result['failures']} failures, "
            f"{result['successes']} successes"
        )
    except (HoneypotUnreachableError, SimulationCancelled) as exc:
        result["error"] = str(exc)
        raise
    except Exception as exc:
        result["error"] = str(exc)
        logger.error(f"Brute-force failed: {exc}")
    finally:
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass

    return _finish(result, t0)


def run_credential_spray(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    password: str = "password123",
    delay: float = DEFAULT_ATTEMPT_DELAY_S,
    progress: Optional[ProgressCallback] = None,
    should_stop: Optional[StopCheck] = None,
) -> dict[str, Any]:
    ensure_local_target(host, port)
    total = len(SPRAY_USERNAMES)
    result = _base_result("spray", host, port)
    result["planned_attempts"] = total
    t0 = time.perf_counter()
    transport: paramiko.Transport | None = None

    logger.info(f"==> CREDENTIAL SPRAY on {host}:{port} ({total} usernames)")
    _emit(
        progress,
        phase="spray",
        status="running",
        current=0,
        total=total,
        message="Opening SSH transport",
    )

    try:
        transport = _open_transport(host, port)
        _record(result, t0, "connect", "SSH transport ready")

        for i, user in enumerate(SPRAY_USERNAMES):
            _check_stop(should_stop)
            if transport is None or not transport.is_active():
                if transport is not None:
                    try:
                        transport.close()
                    except Exception:
                        pass
                result["reconnects"] += 1
                transport = _open_transport(host, port)

            result["attempts"] += 1
            try:
                transport.auth_password(user, password)
                result["successes"] += 1
                _record(result, t0, "auth_ok", f"{user}:{password}")
            except paramiko.AuthenticationException:
                result["failures"] += 1
                _record(result, t0, "auth_fail", f"{user}:{password}")
                logger.info(f"  [{i + 1}/{total}] AUTH_FAIL {user}:{password}")
            except Exception as exc:
                result["errors"] += 1
                _record(result, t0, "error", str(exc))

            _emit(
                progress,
                phase="spray",
                status="running",
                current=i + 1,
                total=total,
                failures=result["failures"],
                message=f"Username {i + 1}/{total}",
            )
            if delay > 0 and i < total - 1:
                time.sleep(delay)

        logger.info(f"[+] Spray done: {result['failures']} rejected usernames")
    except (HoneypotUnreachableError, SimulationCancelled) as exc:
        result["error"] = str(exc)
        raise
    except Exception as exc:
        result["error"] = str(exc)
        logger.error(f"Spray failed: {exc}")
    finally:
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass

    return _finish(result, t0)


def run_benign_session(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    username: str = "root",
    password: str = "password",
    progress: Optional[ProgressCallback] = None,
    should_stop: Optional[StopCheck] = None,
) -> dict[str, Any]:
    ensure_local_target(host, port)
    total_cmds = len(BENIGN_COMMANDS)
    result = _base_result("benign", host, port)
    result["planned_attempts"] = 1
    t0 = time.perf_counter()
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    logger.info(f"==> BENIGN session on {host}:{port} user={username!r}")
    _emit(
        progress,
        phase="benign",
        status="running",
        current=0,
        total=total_cmds,
        message="Authenticating",
    )

    try:
        client.connect(
            hostname=host,
            port=port,
            username=username,
            password=password,
            timeout=CONNECT_TIMEOUT_S,
            allow_agent=False,
            look_for_keys=False,
            banner_timeout=BANNER_TIMEOUT_S,
        )
        result["attempts"] = 1
        result["successes"] = 1
        _record(result, t0, "auth_ok", f"{username} logged in")

        shell = client.invoke_shell(term="xterm", width=220, height=50)
        time.sleep(0.8)
        _record(result, t0, "shell", "Interactive shell opened")

        for i, cmd in enumerate(BENIGN_COMMANDS):
            _check_stop(should_stop)
            shell.send(f"{cmd}\n")
            result["commands_executed"] += 1
            _record(result, t0, "command", cmd)
            logger.info(f"  [CMD] {cmd}")
            _emit(
                progress,
                phase="benign",
                status="running",
                current=i + 1,
                total=total_cmds,
                message=f"Command: {cmd}",
            )
            time.sleep(BENIGN_COMMAND_PAUSE_S)

        shell.send("exit\n")
        time.sleep(0.5)
        _record(result, t0, "disconnect", "Session closed")
        logger.info(f"[+] Benign session done ({result['commands_executed']} commands)")
    except (SimulationCancelled,) as exc:
        result["error"] = str(exc)
        raise
    except Exception as exc:
        result["error"] = str(exc)
        logger.error(f"Benign session error: {exc}")
    finally:
        try:
            client.close()
        except Exception:
            pass

    return _finish(result, t0)


def run_scenario(
    mode: str,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    progress: Optional[ProgressCallback] = None,
    should_stop: Optional[StopCheck] = None,
) -> dict[str, Any]:
    """Dispatch a named scenario for the API / dashboard runner."""
    if mode not in SCENARIOS:
        raise ValueError(f"Unknown scenario mode: {mode}")
    if mode == "brute-force":
        return run_brute_force_attack(
            host, port, progress=progress, should_stop=should_stop
        )
    if mode == "spray":
        return run_credential_spray(host, port, progress=progress, should_stop=should_stop)
    if mode == "ddos-replay":
        # DDoS replay is synthetic/in-memory — ignores host/port
        return run_ddos_replay(progress=progress, should_stop=should_stop)
    return run_benign_session(host, port, progress=progress, should_stop=should_stop)


def list_scenarios() -> list[dict[str, Any]]:
    return [
        {"id": mode, **meta, "order": idx + 1}
        for idx, mode in enumerate(WALKTHROUGH_ORDER)
        for meta in [SCENARIOS[mode]]
    ]


def trigger_immediate_ml_scoring(wait_s: float = 2.0) -> int:
    time.sleep(wait_s)
    from elasticsearch import Elasticsearch
    from ml.anomaly_detector import AthenaSessionPipeline, DEFAULT_ES_HOST

    es = Elasticsearch(DEFAULT_ES_HOST)
    pipeline = AthenaSessionPipeline(es)
    return pipeline.evaluate_and_index_sessions()


def main() -> None:
    parser = argparse.ArgumentParser(description="Athena SOC Honeypot Attack Simulator")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--mode",
        choices=["brute-force", "spray", "benign", "all"],
        default="brute-force",
    )
    parser.add_argument("--attempts", type=int, default=DEFAULT_BRUTE_FORCE_ATTEMPTS)
    parser.add_argument("--delay", type=float, default=DEFAULT_ATTEMPT_DELAY_S)
    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info(" Project Athena — Honeypot Attack Simulator")
    logger.info("=" * 60)

    probe = probe_honeypot(args.host, args.port)
    if not probe["ok"]:
        logger.error(f"Honeypot unavailable: {probe['error']}")
        sys.exit(1)

    modes = WALKTHROUGH_ORDER if args.mode == "all" else [args.mode]
    for mode in modes:
        if mode == "brute-force":
            run_brute_force_attack(
                args.host,
                args.port,
                attempts=args.attempts,
                delay=args.delay,
            )
        elif mode == "spray":
            run_credential_spray(args.host, args.port, delay=args.delay)
        else:
            run_benign_session(args.host, args.port)
        time.sleep(0.5)

    try:
        count = trigger_immediate_ml_scoring()
        logger.info(f"ML scoring updated {count} session(s)")
    except Exception as exc:
        logger.warning(f"ML scoring skipped: {exc}")

    logger.info("Simulation sequence completed.")


if __name__ == "__main__":
    main()
