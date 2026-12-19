"""Run from the repository root with python -m tests.service.load."""
import asyncio
import json
import os
import platform
import secrets
import socket
import sys
import time
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from statistics import quantiles
from unittest.mock import patch

import psutil
import uvicorn
from websockets.asyncio.client import connect

from api.main import create_app
from api.state import MAX_SESSIONS, RING

EVENTS = 2000
SPEED = 50


async def run():
    key = secrets.token_hex(32)
    with patch.dict(os.environ, ATHENA_READ_TOKEN=key, ATHENA_V2_SOURCE="offline"):
        app = create_app()
    store = app.state.store
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="websockets-sansio",
                                           ws_max_size=1024, ws_per_message_deflate=False))
    process = psutil.Process()
    latency, rss, sent = [], [], {}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        worker = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if worker.done():
                    await worker
                    raise RuntimeError("Server failed to start")
                await asyncio.sleep(0.01)
            async with connect(f"ws://127.0.0.1:{port}/v2/ws", proxy=None) as ws:
                await ws.send(json.dumps(dict(type="hello", token=key, protocol_version="2")))
                welcome = json.loads(await ws.recv())
                snapshot = json.loads(await ws.recv())
                start_seq = snapshot["seq"]
                assert welcome["seq_now"] == start_seq
                clock = time.perf_counter()
                base = datetime.now(timezone.utc) - timedelta(seconds=EVENTS)
                async def produce():
                    for i in range(EVENTS):
                        await asyncio.sleep(max(0, clock+i/SPEED-time.perf_counter()))
                        sid = f"test-{i//5}"
                        sent[f"{sid}-{i%5}"] = time.perf_counter()
                        store.fixture(("benign", "spray", "brute-force")[(i//5)%3], sid,
                                      base + timedelta(seconds=i-i%5), i%5+1)
                    return store.seq
                producer = asyncio.create_task(produce())
                cursor = start_seq
                while not producer.done() or cursor < producer.result():
                    frame = json.loads(await asyncio.wait_for(ws.recv(), timeout=6))
                    if frame["seq"] != cursor+1:
                        raise AssertionError("Sequence discontinuity")
                    cursor += 1
                    if frame["type"] == "event":
                        latency.append(1000*(time.perf_counter()-sent.pop(frame["event"]["id"])))
                        if len(latency) % 100 == 0:
                            rss.append(process.memory_info().rss)
                elapsed = time.perf_counter()-clock
                assert not sent and len(latency) == EVENTS and len(store.ring) == RING
                assert len(store.sessions) == len(store.events) == MAX_SESSIONS
                assert sum(len(c.members) for c in store.campaigns.values()) == MAX_SESSIONS
                assert max(rss[-7:])-min(rss[-7:]) < 16*1024**2
                print(json.dumps(dict(
                    source="SYNTHETIC", started_utc=(base + timedelta(seconds=EVENTS)).isoformat().replace("+00:00","Z"),
                    platform=platform.system(), python=sys.version.split()[0], cpu_count=os.cpu_count(),
                    packages={n:version(n) for n in ["fastapi","pydantic","uvicorn","websockets","psutil"]},
                    speed=SPEED, source_interval_seconds=1, events=len(latency),
                    frames=cursor-start_seq, missing_sequences=0, duration_seconds=round(elapsed,3),
                    p95_event_ms=round(quantiles(latency,n=100,method="inclusive")[94],3),
                    rss_bytes_per_100_events=rss, post_fill_rss_range_bytes=max(rss[-7:])-min(rss[-7:]),
                    retained_sessions=len(store.sessions), retained_frames=len(store.ring)),indent=2))
        finally:
            server.should_exit = True
            await worker


if __name__ == "__main__":
    asyncio.run(run())
