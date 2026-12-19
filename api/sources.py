"""Live mode is read-only. Synthetic mode has no Elasticsearch client."""
import asyncio
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from urllib.parse import urlsplit

import httpx

from . import models as m
from .state import MAX_EVENTS


def secure_endpoint(url):
    parts = urlsplit(url)
    if not parts.hostname or parts.username or parts.password:
        raise ValueError("Use a host URL without embedded credentials")
    if parts.scheme == "https" or (parts.scheme == "http" and parts.hostname == "localhost"):
        return
    if parts.scheme != "http" or not ip_address(parts.hostname).is_loopback:
        raise ValueError("Elasticsearch requires HTTPS outside loopback")


async def refresh(client, store):
    info = await client.get("/")
    info.raise_for_status()
    store.es_version = info.json()["version"]["number"]
    if store.engine:
        from .triage import raw_window
        await raw_window(client,store)
        store.es = "connected"
        return
    response = await client.post("/athena-sessions/_search", json={
        "size": 100, "sort": [{"end_time": "desc"}],
        "_source": ["session_id", "start_time", "end_time", "src_ip", "anomaly_score",
                    "detection_method", *m.Features.model_fields]})
    response.raise_for_status()
    docs = [hit["_source"] for hit in response.json()["hits"]["hits"]]
    groups = defaultdict(list)
    if docs:
        raw = await client.post("/cowrie-logs-*/_search", json={
            "size": 5000, "sort": [{"timestamp": "desc"}],
            "query": {"bool": {"should": [
                {"terms": {field: [d["session_id"] for d in docs]}}
                for field in ("session.keyword", "session")], "minimum_should_match": 1}},
            "_source": ["session", "timestamp", "eventid", "input", "username", "password", "message"]})
        raw.raise_for_status()
        for hit in raw.json()["hits"]["hits"]:
            row = hit["_source"]
            group = groups[row["session"]]
            if len(group) < MAX_EVENTS:
                group.append(row)
    for doc in reversed(docs):
        store.import_live(doc, groups[doc["session_id"]])
    store.es = "connected"


async def poll(store):
    endpoint = os.environ.get("ATHENA_V2_ES_URL", "http://127.0.0.1:9200")
    secure_endpoint(endpoint)
    key = os.getenv("ATHENA_V2_ES_KEY")
    headers = {"Authorization": "ApiKey " + key} if key else {}
    async with httpx.AsyncClient(base_url=endpoint, headers=headers, timeout=3, trust_env=False) as client:
        while True:
            try:
                await refresh(client, store)
            except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
                store.es = "unavailable"
            await asyncio.sleep(2)


async def ticks(store):
    while True:
        await asyncio.sleep(5)
        store.rollover()
        store.publish(m.Heartbeat, "heartbeat")


async def replay(store, speed):
    start = datetime.now(timezone.utc) - timedelta(seconds=15)
    try:
        for index, scenario in enumerate(("benign", "brute-force", "spray")):
            for count in range(1, 6):
                store.fixture(scenario, f"classroom-{index}", start + timedelta(seconds=index*5), count)
                await asyncio.sleep(1 / speed)
    finally:
        store.run = None
        store.broadcast_state()
