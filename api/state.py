"""Event loop owned, bounded read model. Elasticsearch remains the live source."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

from . import models as m

MAX_SESSIONS = 256
MAX_EVENTS = 64
RING = 2048
MAX_BYTES = 65536
RATE = 1000
LAG = 256


def dedup_key(row):
    return (row.get("session"), row.get("timestamp", ""), row.get("eventid", ""),
            *(str(row.get(k, "")) for k in ("message", "username", "password")))


def parse_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp requires an offset")
    return dt.astimezone(timezone.utc)


def encode(frame):
    payload = frame.model_dump_json()
    if len(payload.encode()) > MAX_BYTES:
        raise ValueError("frame too large")
    return payload


class Store:
    def __init__(self):
        self.started = time.monotonic()
        self.key = (os.getenv("ATHENA_V2_IP_KEY") or secrets.token_hex(32)).encode()
        self.live = os.getenv("ATHENA_V2_SOURCE", "offline") == "elasticsearch"
        self.es = "unavailable" if self.live else "disabled"
        self.es_version = None
        self.source = "LIVE" if self.live else "OFFLINE"
        self.sessions = OrderedDict()
        self.events = {}
        self.campaigns = {}
        self.labels = deque(maxlen=MAX_SESSIONS)
        self.target = 20
        self.day = m.utc()[:10]
        self.admitted = set()
        self.run = None
        self.ring = deque(maxlen=RING)
        # A process-specific epoch avoids replaying an old cursor after restart.
        self.seq = time.time_ns() // 1000
        self.research = os.getenv("ATHENA_TRIAGE","0") == "1"
        self.invalid_events = 0
        self.reset_engine()

    def reset_engine(self):
        self.engine = None
        self.shadow = None
        if self.research:
            from ml.triage.engine import Engine
            from ml.triage.early import Shadow
            self.shadow = Shadow()
            self.engine = Engine(self.key, external=os.getenv("ATHENA_DETECTORS")=="external")

    def digest(self, value):
        return hmac.new(self.key, value.encode(), hashlib.sha256).hexdigest()[:24]

    def publish(self, cls, kind, **fields):
        frame = cls(type=kind, ts=m.utc(), seq=self.seq + 1, **fields)
        encode(frame)
        self.seq = frame.seq
        self.ring.append(frame)

    def budget(self):
        used = len(self.admitted)
        return m.Budget(day=self.day, target=self.target, used=used,
                        remaining=max(0, self.target - used))

    def rollover(self):
        today = m.utc()[:10]
        if self.day != today:
            self.day = today
            self.admitted.clear()
            self.publish(m.BudgetFrame, "budget_update", budget=self.budget())

    def queue(self, limit=10):
        ranked = sorted(self.sessions.values(), key=lambda s: (s.priority, s.last_seen, s.id),
                        reverse=True)
        return [m.Entry(id=s.id, priority=s.priority, priority_rank=i, reasons=s.reasons)
                for i, s in enumerate(ranked[:limit], 1)]

    def snapshot(self):
        return m.Snapshot(seq=self.seq, source=self.source, sessions=len(self.sessions),
                          events=sum(map(len, self.events.values())), queue=self.queue(),
                          budget=self.budget(), replay_running=self.run is not None)

    def broadcast_state(self):
        snapshot = self.snapshot()
        snapshot.seq += 1
        self.publish(m.StateFrame, "snapshot", snapshot=snapshot)

    def put(self, session, events):
        self.rollover()
        sid = session.id
        previous = self.sessions.get(sid)
        if previous == session and self.events.get(sid) == events:
            return
        old_head = self.queue()
        old_ids = {e.id for e in self.events.get(sid, [])}
        old = previous
        removed = sid
        if previous is None and len(self.sessions) >= MAX_SESSIONS:
            removed, old = self.sessions.popitem(last=False)
            del self.events[removed]
        if old:
            if old.campaign_id and old.campaign_id != session.campaign_id:
                campaign = self.campaigns[old.campaign_id].model_copy(deep=True)
                campaign.members = [mid for mid in campaign.members if mid != removed]
                if campaign.members:
                    self.campaigns[campaign.id] = campaign
                    campaign.first_seen = min(self.sessions[mid].first_seen for mid in campaign.members)
                    campaign.last_seen = max(self.sessions[mid].last_seen for mid in campaign.members)
                else:
                    del self.campaigns[campaign.id]
                self.publish(m.CampaignFrame, "campaign_update", campaign=campaign.model_copy(deep=True))
        self.sessions[sid] = session
        self.sessions.move_to_end(sid)
        self.events[sid] = events[-MAX_EVENTS:]
        for event in self.events[sid]:
            if event.id not in old_ids:
                self.publish(m.EventFrame, "event", event=event)
        self.publish(m.SessionFrame, "session_update", session=session)
        if not previous or session.scores != previous.scores:
            self.publish(m.ScoreFrame, "model_scores", scores=session.scores)
        if session.campaign_id:
            members = [s for s in self.sessions.values() if s.campaign_id == session.campaign_id]
            campaign = m.Campaign(id=session.campaign_id, members=[s.id for s in members],
                                  fingerprint="behavioral MinHash" if self.engine else "fixture family", source=session.source,
                                  first_seen=min(s.first_seen for s in members),
                                  last_seen=max(s.last_seen for s in members))
            self.campaigns[campaign.id] = campaign
            self.publish(m.CampaignFrame, "campaign_update", campaign=campaign)
        admit = session.flag_latency_events is not None if self.engine else session.priority >= 0.5
        if (admit and sid not in self.admitted and
                session.last_seen[:10] == self.day and len(self.admitted) < self.target):
            self.admitted.add(sid)
            self.publish(m.BudgetFrame, "budget_update", budget=self.budget())
        head = self.queue()
        if head != old_head:
            self.publish(m.TriageFrame, "triage_update", queue=head)

    def import_live(self, doc, rows):
        sid = self.digest("session:" + doc["session_id"])
        address = self.digest("ip:" + str(doc.get("src_ip", "")))
        events = {}
        for row in rows:
            eid = self.digest(json.dumps(dedup_key(row)))
            kind = row.get("eventid", "")
            if not re.fullmatch(r"cowrie\.[a-z_.-]{1,80}", kind):
                kind = "other"
            command = None
            if kind in ("cowrie.command.input", "cowrie.command.failed"):
                raw = row.get("input")
                if not isinstance(raw, str) or not raw:
                    raw = str(row.get("message", "")).removeprefix("CMD: ")
                # Allow only known command names. Arguments can contain credentials.
                word = (raw.split() or [""])[0]
                command = word if word in {"ls", "pwd", "date", "whoami", "id", "uname"} else "[redacted]"
            events[eid] = m.Event(id=eid, session_id=sid, ts=m.utc(parse_time(row["timestamp"])),
                                  kind=kind, source="LIVE", ip_display="hashed", ip=address,
                                  command=command)
        ordered = sorted(events.values(), key=lambda e: parse_time(e.ts))[-MAX_EVENTS:]
        features = m.Features(**{k: doc[k] for k in m.Features.model_fields})
        rule = doc.get("detection_method") == "RULE_PREFILTER"
        priority = doc["anomaly_score"]
        scores = m.Scores(session_id=sid, legacy_composite=priority, rule_triggered=rule)
        reason = m.Reason(feature="legacy_rule" if rule else "legacy_composite",
                          direction="high" if priority >= 0.5 else "low")
        self.put(m.Session(id=sid, source="LIVE", ip_display="hashed", ip=address,
                           state="closed" if any(e.kind == "cowrie.session.closed" for e in ordered) else "unknown",
                           first_seen=m.utc(parse_time(doc["start_time"])),
                           last_seen=m.utc(parse_time(doc["end_time"])), events_seen=len(ordered),
                           features=features, priority=priority, scores=scores,
                           reasons=[reason], campaign_id=None), ordered)

    def fixture(self, scenario, sid, start, count):
        """Labelled local records only. Never connects to any host."""
        self.source = "SYNTHETIC"
        if self.engine:
            from .triage import observe
            for i in range(count):
                kind = ("command.input" if i else "login.success") if scenario=="benign" else "login.failed"
                row = dict(timestamp=m.utc(start+timedelta(seconds=i)), eventid="cowrie."+kind,
                           username=f"fixture-{i if scenario=='spray' else 0}", password=f"opaque-{i}",
                           input="pwd" if kind=="command.input" else "", src_ip="classroom")
                observe(self,sid,row,closed=i==4)
            return
        failed = scenario != "benign"
        priority = 1.0 if failed else 0.0
        ip = self.digest("fixture:" + scenario)
        rows = []
        for i in range(count):
            command = None if failed or not i else "pwd"
            kind = "login.failed" if failed else ("command.input" if i else "login.success")
            rows.append(m.Event(id=f"{sid}-{i}", session_id=sid, source=self.source,
                                ts=m.utc(start + timedelta(seconds=i)), kind="cowrie." + kind,
                                command=command, ip_display="hashed", ip=ip))
        features = m.Features(login_attempts_per_min=60 * (count if failed else 1) / max(count-1, 1),
                              unique_usernames=count if scenario == "spray" else 1,
                              session_duration=max(count-1, 1), command_count=0 if failed else count-1,
                              failed_login_count=count if failed else 0)
        rule = (features.unique_usernames >= 4 or features.failed_login_count >= 5)
        scores = m.Scores(session_id=sid, legacy_composite=None, rule_triggered=rule)
        session = m.Session(id=sid, source=self.source, state="closed" if count == 5 else "open",
                            first_seen=rows[0].ts, last_seen=rows[-1].ts, events_seen=count,
                            ip_display="hashed", ip=ip, features=features, scores=scores,
                            priority=priority, campaign_id="fixture-" + scenario,
                            reasons=[m.Reason(feature="fixture_failure", direction="high" if failed else "low")])
        self.put(session, rows)
