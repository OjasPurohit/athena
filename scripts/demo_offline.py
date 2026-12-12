"""Classroom replay. Run from the Athena root with python -m scripts.demo_offline."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from ml.anomaly_detector import ALERTS_INDEX, SESSIONS_INDEX, AthenaSessionPipeline


def classroom_events():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def event(session, seconds, kind, **fields):
        return {
            "session": session,
            "timestamp": (start + timedelta(seconds=seconds)).isoformat(),
            "eventid": "cowrie." + kind,
            "src_ip": "192.0.2.10",
            **fields,
        }

    events = [event("class-baseline", 0, "login.success", username="demo")]
    for seconds, command in [(5, "pwd"), (10, "date"), (15, "ls"), (20, "whoami")]:
        events.append(event("class-baseline", seconds, "command.input", input=command))
    events.append(event("class-review", 30, "login.failed", username="demo"))
    for seconds in (40, 43, 46, 49, 52):
        events.append(event("class-alert", seconds, "login.failed", username="demo"))
    return events


def main():
    events = classroom_events()
    print(f"Offline replay | {len(events)} synthetic Cowrie events | in-memory storage", flush=True)
    storage = Mock()
    storage.indices.exists.return_value = True
    # The real fetch method reverses descending Elasticsearch hits before aggregation.
    storage.search.return_value = {"hits": {"hits": [{"_source": e} for e in reversed(events)]}}
    outputs = {SESSIONS_INDEX: [], ALERTS_INDEX: []}

    def collect(_client, actions, **_options):
        for action in actions:
            outputs[action["_index"]].append(action["_source"])
        return len(actions), []

    with patch("ml.anomaly_detector.helpers.bulk", side_effect=collect):
        AthenaSessionPipeline(storage).evaluate_and_index_sessions()

    print(f"\n{'Session':<17}{'Failures':>8}{'Commands':>10}{'Score':>9}   Verdict")
    for doc in outputs[SESSIONS_INDEX]:
        print(f"{doc['session_id']:<17}{doc['failed_login_count']:>8}"
              f"{doc['command_count']:>10}{doc['anomaly_score']:>9.3f}   {doc['detection_method']}")
    print("\nAlert reasons")
    for alert in outputs[ALERTS_INDEX]:
        print(f"  {alert['session_id']} | {alert['flag_reason']}")


if __name__ == "__main__":
    main()
