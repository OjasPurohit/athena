"""Translate passive event observations into bounded, sanitized v2 updates."""
from dataclasses import replace
import asyncio
import json
import re
from datetime import datetime, timezone

from . import models as m
from .state import MAX_EVENTS, dedup_key, parse_time


def prepare(store,sid,row,closed=False):
    ts = parse_time(row["timestamp"])
    kind = row.get("eventid","")
    if not isinstance(kind,str) or not re.fullmatch(r"cowrie\.[a-z_.-]{1,80}",kind):
        return
    address = store.digest("ip:"+str(row.get("src_ip",""))) if row.get("src_ip") else None
    command = None
    if kind in ("cowrie.command.input","cowrie.command.failed"):
        text = row.get("input")
        if not isinstance(text,str) or not text:
            text = str(row.get("message","")).removeprefix("CMD: ")
        word = (text.split() or [""])[0]
        command = word if word in {"ls","pwd","date","whoami","id","uname"} else "[redacted]"
    eid = store.digest(json.dumps((*dedup_key(row),sid)))
    store.engine.policy.target = store.target
    r = store.engine.ingest(sid,dict(row,_fixture_end=closed),ts.timestamp())
    if r is None:
        return
    if store.shadow is not None:
        extra = store.shadow.observe(sid, address or store.digest("missing:"+sid), kind, ts.timestamp())
        if extra:
            r = replace(r, scores={**r.scores, **extra})
    return sid,r,ts,kind,address,command,eid


def publish(store,item):
    if item is None:
        return
    sid,r,ts,kind,address,command,eid = item
    prior = store.sessions.get(sid)
    address = address or (prior.ip if prior else "unknown")
    event = m.Event(id=eid,session_id=sid,ts=m.utc(ts),kind=kind,command=command,
                    ip_display="hashed",ip=address,source=store.source)
    rows = [*store.events.get(sid,[]),event][-MAX_EVENTS:]
    scores = m.Scores(session_id=sid,legacy_composite=None,rule_triggered=bool(r.scores["B0"]),
                      detectors=r.scores,tail_ranks=r.tails)
    session = m.Session(id=sid,source=store.source,state="closed" if r.closed else "open",
                        first_seen=m.utc(datetime.fromtimestamp(r.start,timezone.utc)),
                        last_seen=event.ts,events_seen=r.count,ip_display="hashed",ip=address,
                        features=m.Features(**{k:r.features[k] for k in m.Features.model_fields}),
                        scores=scores,priority=r.priority,prefix_features=r.features,
                        reasons=[m.Reason(feature=f,direction=d,weight=w) for f,d,w in r.reasons],
                        campaign_id=r.campaign,campaign_novelty=r.parts[1],p_value=r.p_value,
                        priority_swings=r.swings,flag_latency_events=r.latency,
                        flag_latency_seconds=r.seconds)
    store.put(session,rows)


def observe(store,sid,row,closed=False):
    publish(store,prepare(store,sid,row,closed))


async def raw_window(client,store):
    # No v1 derived index dependency: an opening event can start a prefix immediately.
    response = await client.post("/cowrie-logs-*/_search",json={
        "size":1000,"sort":[{"timestamp":"desc"}],
        "_source":["session","timestamp","eventid","input","message","username","password",
                   "src_ip","hassh","version","tty_gaps_ms"]})
    response.raise_for_status()
    def process():
        for hit in reversed(response.json()["hits"]["hits"]):
            row=hit["_source"]
            if row.get("session") and isinstance(row.get("timestamp"),str):
                sid=store.digest("session:"+str(row["session"]))
                try:
                    yield prepare(store,sid,row)
                except (ValueError, OverflowError, OSError):
                    # Invalid event-time records must not prevent the next batch.
                    store.invalid_events += 1
    # The worker owns the ML state. Socket writes and read model changes stay on the event loop.
    iterator = process()
    def batch():
        from itertools import islice
        return list(islice(iterator,32))
    while items := await asyncio.to_thread(batch):
        for item in items:
            publish(store,item)
