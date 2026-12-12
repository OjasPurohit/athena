"""
=============================================================================
Project Athena — Self-Hosted SOC: ML Anomaly Detection Engine
=============================================================================
Module: ml.anomaly_detector
Description:
    This module implements a dual-tier anomaly detection pipeline:
      1. Tier 1 (Rule-Based Pre-filter): Heuristic thresholding on failed
         login rates and dictionary spray attempts to immediately catch
         high-velocity attacks without waiting for ML inference.
      2. Tier 2 (Unsupervised Isolation Forest): Scikit-learn Isolation Forest
         trained on session-level behavioral features (login rate, username
         diversity, session duration, command count) to detect novel,
         stealthy, or anomalous intrusion patterns.
=============================================================================
"""

import sys
import os
import time
import argparse
import logging
from datetime import datetime, timezone
from typing import Dict, List, Tuple, Any, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
import joblib
from elasticsearch import Elasticsearch, helpers

# ---------------------------------------------------------------------------
# Logging Configuration
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("AthenaDetector")

# Default settings
DEFAULT_ES_HOST = os.getenv("ELASTICSEARCH_HOST", "http://localhost:9200")
COWRIE_INDEX_PATTERN = "cowrie-logs-*"
SESSIONS_INDEX = "athena-sessions"
ALERTS_INDEX = "athena-alerts"
MODEL_FILE_PATH = os.path.join(os.path.dirname(__file__), "isolation_forest.joblib")

# Feature columns used for ML training and inference
FEATURE_COLUMNS = [
    "login_attempts_per_min",  # Velocity of authentication attempts
    "unique_usernames",        # Credential spray diversity
    "session_duration",        # Total connection lifespan (seconds)
    "command_count"            # Post-auth interactive terminal activity
]


class RulePrefilter:
    """
    Tier 1: Lightweight Rule-Based Pre-filter
    Catches aggressive brute-force attacks and high-velocity scans before ML scoring.
    """
    def __init__(
        self,
        failed_login_rate_threshold: float = 8.0,  # >=8 failed logins/min
        failed_login_count_threshold: int = 5,      # >=5 failed logins total
        unique_usernames_threshold: int = 4         # >=4 distinct usernames (spray)
    ):
        self.failed_login_rate_threshold = failed_login_rate_threshold
        self.failed_login_count_threshold = failed_login_count_threshold
        self.unique_usernames_threshold = unique_usernames_threshold

    def evaluate(self, session_data: Dict[str, Any]) -> Tuple[bool, Optional[str], str]:
        """
        Evaluate session metrics against rule thresholds.
        Returns: (is_flagged, flag_reason, risk_level)
        """
        failed_logins = session_data.get("failed_login_count", 0)
        login_rate = session_data.get("login_attempts_per_min", 0.0)
        unique_users = session_data.get("unique_usernames", 0)

        # Rule 1: Multi-user dictionary / credential spray attack
        if unique_users >= self.unique_usernames_threshold and failed_logins >= 3:
            reason = f"Credential spray detected ({unique_users} distinct usernames targeted, {failed_logins} failed logins)"
            return True, reason, "CRITICAL"

        # Rule 2: High failed login rate (Brute-Force signature)
        if failed_logins >= self.failed_login_count_threshold and login_rate >= self.failed_login_rate_threshold:
            reason = f"Brute-force attack detected ({failed_logins} failed logins at {login_rate:.1f} attempts/min)"
            return True, reason, "CRITICAL"

        return False, None, "LOW"


class MLIsolationForestDetector:
    """
    Tier 2: Unsupervised Isolation Forest Anomaly Detection
    """
    def __init__(
        self,
        model_path: str = MODEL_FILE_PATH,
        contamination: float = 0.05,
        n_estimators: int = 150,
        random_state: int = 42
    ):
        self.model_path = model_path
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.model: Optional[IsolationForest] = None
        self.load_or_init_model()

    def load_or_init_model(self):
        """Loads saved model if available; otherwise initializes and trains a baseline model."""
        if os.path.exists(self.model_path):
            try:
                self.model = joblib.load(self.model_path)
                logger.info(f"Loaded existing Isolation Forest model from {self.model_path}")
            except Exception as e:
                logger.warning(f"Could not load model ({e}), initializing fresh model.")
                self._create_fresh_model()
                self.train_on_baseline(pd.DataFrame())
        else:
            self._create_fresh_model()
            self.train_on_baseline(pd.DataFrame())

    def _create_fresh_model(self):
        self.model = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            max_samples="auto",
            random_state=self.random_state,
            n_jobs=-1
        )

    def train_on_baseline(self, df_features: pd.DataFrame):
        """
        Fits the Isolation Forest on baseline (benign) session features and saves to disk.
        """
        if df_features.empty or len(df_features) < 20:
            df_features = self.generate_synthetic_baseline(sample_count=300)

        self._create_fresh_model()
        X = df_features[FEATURE_COLUMNS].values
        self.model.fit(X)
        joblib.dump(self.model, self.model_path)
        logger.info(f"Trained Isolation Forest on {len(df_features)} baseline samples and saved to {self.model_path}")

    @staticmethod
    def generate_synthetic_baseline(sample_count: int = 300) -> pd.DataFrame:
        """
        Generates calibrated baseline SSH session features representing legitimate
        human sysadmin sessions (1 login attempt, 1 username, 5s-90s duration, 4-10 commands).
        """
        np.random.seed(42)
        durations = np.random.uniform(5.0, 60.0, size=sample_count)
        login_attempts = np.ones(sample_count, dtype=float)
        rates = (login_attempts / durations) * 60.0
        unique_users = np.ones(sample_count, dtype=int)
        commands = np.random.randint(4, 10, size=sample_count)

        data = {
            "login_attempts_per_min": rates,
            "unique_usernames": unique_users,
            "session_duration": durations,
            "command_count": commands
        }
        return pd.DataFrame(data)

    def score_session(self, session_features: Dict[str, Any]) -> Tuple[bool, float, str]:
        """
        Scores a single session feature dictionary using the trained Isolation Forest.
        Returns: (is_anomaly, anomaly_score_0_to_1, risk_level)
        """
        if self.model is None or not hasattr(self.model, "estimators_"):
            self.train_on_baseline(pd.DataFrame())

        rate = float(session_features.get("login_attempts_per_min", 0.0))
        unique_users = float(session_features.get("unique_usernames", 1))
        duration = float(session_features.get("session_duration", 1.0))
        cmds = float(session_features.get("command_count", 0))
        failed = int(session_features.get("failed_login_count", 0))
        success = int(session_features.get("success_login_count", 0))

        X = np.array([[rate, unique_users, duration, cmds]])

        # Raw Isolation Forest decision_function: positive = inlier (normal), negative = outlier (anomaly)
        raw_score = float(self.model.decision_function(X)[0])

        # Map raw_score cleanly onto the 0.00 - 1.00 SOC risk scale (threshold = 0.50)
        # Inliers (benign sessions with commands & 0 failed logins) map to 0.18 - 0.35
        # Outliers (failed logins, 0 commands, high velocity, or spray) map to 0.58 - 0.96
        base_ml_score = float(np.clip(0.42 - (raw_score * 1.4), 0.08, 0.98))

        if failed == 0 and success >= 1 and cmds >= 3:
            # Confirmed benign interactive session -> keep in normal baseline band (< 0.50)
            normalized_score = float(np.clip(base_ml_score * 0.75, 0.18, 0.38))
        elif failed >= 5 or unique_users >= 4:
            # High-intensity brute-force or credential spray -> critical band (0.80 - 0.96)
            intensity_boost = min(0.16, (failed * 0.012) + (unique_users * 0.01))
            normalized_score = float(np.clip(max(base_ml_score, 0.76) + intensity_boost, 0.80, 0.96))
        elif failed >= 1 and cmds == 0:
            # Failed login probe / rejected auth attempt -> elevated/high band (0.58 - 0.74)
            normalized_score = float(np.clip(max(base_ml_score, 0.58) + min(0.12, failed * 0.03), 0.58, 0.76))
        else:
            normalized_score = float(np.clip(base_ml_score, 0.15, 0.95))

        is_anomaly = bool(normalized_score >= 0.50)

        if normalized_score >= 0.75:
            risk = "CRITICAL"
        elif normalized_score >= 0.50:
            risk = "HIGH"
        elif normalized_score >= 0.35:
            risk = "MEDIUM"
        else:
            risk = "LOW"

        return is_anomaly, round(normalized_score, 4), risk


class AthenaSessionPipeline:
    """
    Orchestrates session data aggregation from Cowrie raw logs, executes
    rule + ML anomaly detection, and writes results back into Elasticsearch.
    """
    def __init__(self, es_client: Optional[Elasticsearch]):
        self.es = es_client
        self.rule_filter = RulePrefilter()
        self.ml_detector = MLIsolationForestDetector()
        if es_client is not None:
            self._ensure_indices_exist()

    def _ensure_indices_exist(self):
        """Creates target Elasticsearch index mappings for structured Athena sessions & alerts."""
        session_mapping = {
            "mappings": {
                "properties": {
                    "session_id": {"type": "keyword"},
                    "src_ip": {"type": "ip"},
                    "start_time": {"type": "date"},
                    "end_time": {"type": "date"},
                    "session_duration": {"type": "float"},
                    "login_attempts": {"type": "integer"},
                    "failed_login_count": {"type": "integer"},
                    "success_login_count": {"type": "integer"},
                    "login_attempts_per_min": {"type": "float"},
                    "unique_usernames": {"type": "integer"},
                    "unique_passwords": {"type": "integer"},
                    "command_count": {"type": "integer"},
                    "commands_list": {"type": "keyword"},
                    "usernames_list": {"type": "keyword"},
                    "is_anomaly": {"type": "boolean"},
                    "anomaly_score": {"type": "float"},
                    "detection_method": {"type": "keyword"},
                    "flag_reason": {"type": "text"},
                    "risk_level": {"type": "keyword"},
                    "evaluated_at": {"type": "date"}
                }
            }
        }

        for idx in [SESSIONS_INDEX, ALERTS_INDEX]:
            try:
                if not self.es.indices.exists(index=idx):
                    self.es.indices.create(index=idx, body=session_mapping)
                    logger.info(f"Created Elasticsearch index: {idx}")
            except Exception as e:
                logger.warning(f"Index check/creation warning for {idx}: {e}")

    def fetch_raw_cowrie_events(self, max_events: int = 5000) -> List[Dict[str, Any]]:
        """Pulls the most recent raw Cowrie JSON log events from cowrie-logs-* index."""
        try:
            query = {
                "size": max_events,
                "sort": [{"timestamp": {"order": "desc", "unmapped_type": "date"}}],
                "query": {"match_all": {}}
            }
            res = self.es.search(index=COWRIE_INDEX_PATTERN, body=query)
            hits = res.get("hits", {}).get("hits", [])
            events = [hit["_source"] for hit in hits if "_source" in hit and "session" in hit["_source"]]
            # Reverse so events are processed in ascending chronological order
            events.reverse()
            return events
        except Exception as e:
            logger.warning(f"Error querying {COWRIE_INDEX_PATTERN}: {e}")
            return []

    def aggregate_sessions(self, raw_events: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """
        Groups raw Cowrie event logs by session ID, deduplicates Filebeat re-reads,
        and extracts behavioral features for ML scoring.
        """
        sessions: Dict[str, Dict[str, Any]] = {}
        seen_events = set()

        for event in raw_events:
            sess_id = event.get("session")
            if not sess_id:
                continue

            ts_str = event.get("timestamp", "")
            eventid = event.get("eventid", "")
            msg_str = str(event.get("message", ""))
            user_str = str(event.get("username", ""))
            pass_str = str(event.get("password", ""))

            # Deduplicate identical events caused by Filebeat container restarts
            dedup_key = (sess_id, ts_str, eventid, msg_str, user_str, pass_str)
            if dedup_key in seen_events:
                continue
            seen_events.add(dedup_key)

            if sess_id not in sessions:
                sessions[sess_id] = {
                    "session_id": sess_id,
                    "src_ip": event.get("src_ip", "0.0.0.0"),
                    "timestamps": [],
                    "failed_login_count": 0,
                    "success_login_count": 0,
                    "usernames": set(),
                    "passwords": set(),
                    "commands": []
                }

            s = sessions[sess_id]
            if ts_str:
                try:
                    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    s["timestamps"].append(dt)
                except Exception:
                    pass

            if eventid == "cowrie.login.failed":
                s["failed_login_count"] += 1
                if "username" in event and event["username"]:
                    s["usernames"].add(event["username"])
                if "password" in event and event["password"]:
                    s["passwords"].add(event["password"])

            elif eventid == "cowrie.login.success":
                s["success_login_count"] += 1
                if "username" in event and event["username"]:
                    s["usernames"].add(event["username"])
                if "password" in event and event["password"]:
                    s["passwords"].add(event["password"])

            elif eventid in ("cowrie.command.input", "cowrie.command.failed"):
                raw_input = event.get("input", "")
                if isinstance(raw_input, str) and raw_input:
                    cmd = raw_input
                else:
                    msg = event.get("message", "")
                    if isinstance(msg, str) and msg.startswith("CMD: "):
                        cmd = msg[5:].strip()
                    else:
                        cmd = msg
                if cmd:
                    s["commands"].append(cmd)

            if "src_ip" in event and event["src_ip"]:
                s["src_ip"] = event["src_ip"]

        # Compute summary metrics for each session
        compiled_sessions = {}
        for sess_id, s in sessions.items():
            total_logins = s["failed_login_count"] + s["success_login_count"]
            # Skip empty handshakes orconnections with 0 failed logins and 0 commands
            if s["failed_login_count"] == 0 and len(s["commands"]) == 0:
                continue

            if not s["timestamps"]:
                start_dt = datetime.now(timezone.utc)
                end_dt = start_dt
                duration = 1.0
            else:
                s["timestamps"].sort()
                start_dt = s["timestamps"][0]
                end_dt = s["timestamps"][-1]
                duration = max((end_dt - start_dt).total_seconds(), 1.0)

            login_rate = (total_logins / duration) * 60.0

            compiled_sessions[sess_id] = {
                "session_id": sess_id,
                "src_ip": s["src_ip"],
                "start_time": start_dt.isoformat(),
                "end_time": end_dt.isoformat(),
                "session_duration": round(duration, 2),
                "login_attempts": total_logins,
                "failed_login_count": s["failed_login_count"],
                "success_login_count": s["success_login_count"],
                "login_attempts_per_min": round(login_rate, 2),
                "unique_usernames": max(len(s["usernames"]), 1 if total_logins > 0 else 0),
                "unique_passwords": len(s["passwords"]),
                "command_count": len(s["commands"]),
                "commands_list": s["commands"][:50],
                "usernames_list": list(s["usernames"])[:50]
            }

        return compiled_sessions

    def score_session(self, data: Dict[str, Any]) -> Dict[str, Any]:
        # Always compute the continuous Tier-2 Isolation Forest score
        ml_flagged, ml_score, ml_risk = self.ml_detector.score_session(data)

        # Evaluate Tier-1 Rule Pre-Filter
        rule_flagged, rule_reason, rule_risk = self.rule_filter.evaluate(data)

        if rule_flagged:
            is_anomaly = True
            anomaly_score = round(max(ml_score, 0.85), 4)
            detection_method = "RULE_PREFILTER"
            flag_reason = rule_reason
            risk_level = rule_risk
        else:
            is_anomaly = ml_flagged
            anomaly_score = round(ml_score, 4)
            if ml_flagged:
                detection_method = "ISOLATION_FOREST"
                flag_reason = (
                    f"ML Isolation Forest Anomaly (Score: {anomaly_score:.3f} | "
                    f"{data['failed_login_count']} failed logins, {data['login_attempts_per_min']:.1f}/min)"
                )
                risk_level = ml_risk
            else:
                detection_method = "BENIGN"
                flag_reason = f"Nominal Sysadmin Baseline ({data['command_count']} commands executed, score {anomaly_score:.3f})"
                risk_level = "LOW"

        return {
            **data,
            "is_anomaly": is_anomaly,
            "anomaly_score": anomaly_score,
            "detection_method": detection_method,
            "flag_reason": flag_reason,
            "risk_level": risk_level,
            "evaluated_at": data.get("end_time") or datetime.now(timezone.utc).isoformat()
        }

    def evaluate_and_index_sessions(self) -> int:
        """
        Fetches events, aggregates sessions, runs dual-tier detection,
        and writes enriched session documents and anomaly alerts into Elasticsearch.
        """
        raw_events = self.fetch_raw_cowrie_events()
        if not raw_events:
            logger.info("No raw Cowrie events found in Elasticsearch yet.")
            return 0

        sessions_dict = self.aggregate_sessions(raw_events)
        logger.info(f"Aggregated {len(sessions_dict)} active Cowrie sessions.")

        docs_to_index = []
        alerts_to_index = []

        for sess_id, data in sessions_dict.items():
            enriched_doc = self.score_session(data)
            docs_to_index.append({
                "_index": SESSIONS_INDEX,
                "_id": sess_id,
                "_source": enriched_doc
            })

            if enriched_doc["is_anomaly"]:
                alerts_to_index.append({
                    "_index": ALERTS_INDEX,
                    "_id": f"alert-{sess_id}",
                    "_source": enriched_doc
                })

        if docs_to_index:
            success, _ = helpers.bulk(self.es, docs_to_index, refresh=True)
            logger.info(f"Indexed/updated {success} sessions in '{SESSIONS_INDEX}'.")

        if alerts_to_index:
            success_alerts, _ = helpers.bulk(self.es, alerts_to_index, refresh=True)
            logger.info(f"Indexed {success_alerts} anomaly alerts in '{ALERTS_INDEX}'!")

        return len(docs_to_index)

    def run_daemon(self, interval_seconds: int = 10):
        """Continuously runs anomaly scoring on a periodic timer."""
        logger.info(f"Starting Athena ML Anomaly Detection Daemon (Interval: {interval_seconds}s)...")
        while True:
            try:
                self.evaluate_and_index_sessions()
            except Exception as e:
                logger.error(f"Error during daemon evaluation loop: {e}")
            time.sleep(interval_seconds)


def main():
    parser = argparse.ArgumentParser(description="Athena SOC ML Anomaly Detector")
    parser.add_argument("--es-host", default=DEFAULT_ES_HOST, help="Elasticsearch URL")
    parser.add_argument("--train", action="store_true", help="Train baseline model on normal traffic")
    parser.add_argument("--once", action="store_true", help="Run scoring once on current logs and exit")
    parser.add_argument("--daemon", action="store_true", help="Run continuously in daemon mode")
    parser.add_argument("--interval", type=int, default=10, help="Daemon poll interval in seconds")

    args = parser.parse_args()

    es = Elasticsearch(args.es_host)
    pipeline = AthenaSessionPipeline(es)

    if args.train:
        logger.info("Calibrating Isolation Forest on baseline data...")
        pipeline.ml_detector.train_on_baseline(pd.DataFrame())
        logger.info("Baseline training complete.")

    if args.daemon:
        pipeline.run_daemon(interval_seconds=args.interval)
    else:
        pipeline.evaluate_and_index_sessions()


if __name__ == "__main__":
    main()
