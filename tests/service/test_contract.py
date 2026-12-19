import asyncio
import json
import os
import random
import secrets
import time
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from api import models as m
from api.export import ROOT, export
from api.main import create_app
from api.sources import refresh
from api.state import MAX_BYTES, MAX_SESSIONS, RATE, RING, Store, dedup_key, encode
from api.stream import Limiter, pending, serve

OPEN = json.loads((ROOT / "openapi.json").read_text())
WS = Draft202012Validator(json.loads((ROOT / "ws_messages.schema.json").read_text()))


class Contract(unittest.TestCase):
    def setUp(self):
        self.tokens = {scope: secrets.token_hex(24) for scope in ["read", "admin", "inject"]}
        env = {f"ATHENA_{scope.upper()}_TOKEN": key for scope, key in self.tokens.items()}
        with patch.dict(os.environ, dict(env, ATHENA_V2_SOURCE="offline")):
            self.api = create_app()
        self.store = self.api.state.store
        self.client = self.enterContext(TestClient(self.api))
        self.called = set()

    def call(self, path, method="get", scope="read", body=None, status=200, **params):
        template = "/v2/" + path.split("?")[0]
        headers = {"Authorization": "Bearer " + self.tokens[scope]} if scope else {}
        response = self.client.request(method, "/v2/" + path.format(**params), headers=headers, json=body)
        self.assertEqual(response.status_code, status, response.text)
        schema = OPEN["paths"][template][method]["responses"][str(status)]["content"]["application/json"]["schema"]
        Draft202012Validator({"components": OPEN["components"], **schema}).validate(response.json())
        if status == 200:
            self.called.add((template, method))
        return response.json()

    def hello(self, socket, **args):
        data = dict(type="hello", token=self.tokens["read"], protocol_version="2")
        data.update(args)
        WS.validate(data)
        socket.send_json(data)

    def receive(self, ws):
        obj = ws.receive_json()
        WS.validate(obj)
        self.assertLessEqual(len(json.dumps(obj).encode()), MAX_BYTES)
        return obj

    def test_every_operation(self):
        export(True)
        self.call("health", scope=None, status=401)
        self.call("budget", "put", body={"target": 1}, status=403)
        self.call("inject/{scenario}", "post", scenario="benign", status=403)
        self.call("health", scope="inject", status=403)
        self.call("sessions?since=invalid", status=422)
        self.call("sessions?limit=101", status=422)
        self.call("sessions?cursor=expired", status=409)
        self.call("sessions/{id}", id="missing", status=404)
        self.call("budget", "put", "admin", {"target": 1})
        for scenario in ("benign", "spray", "brute-force"):
            result = self.call("inject/{scenario}", "post", "inject", scenario=scenario)
            if scenario == "benign":
                sid = result["session_id"]
        self.call("health")
        self.assertEqual(self.call("snapshot")["sessions"], 3)
        page = self.call("sessions?min_priority=0.5&limit=1")
        self.assertEqual(len(self.call("sessions?cursor=" + page["next_cursor"] + "&min_priority=0.5")["items"]), 1)
        self.assertEqual(self.call("sessions?since=2099-01-01T00:00:00Z")["items"], [])
        session = self.call("sessions/{id}", id=sid)
        self.assertEqual(len(self.call("sessions/{id}/events", id=sid)), 5)
        self.assertEqual([r["offset_ms"] for r in self.call("sessions/{id}/replay", id=sid)],
                         [1000, 2000, 3000, 4000])
        self.call("campaigns")
        self.call("campaigns/{id}", id=session["campaign_id"])
        self.assertEqual(self.call("triage/queue?limit=1")[0]["priority_rank"], 1)
        self.assertEqual(self.call("budget")["used"], 1)
        self.assertEqual(len(self.call("models/compare?window=30")), 3)
        self.call("eval/summary")
        request = {"dataset_id": "classroom", "speed": 50}
        self.call("replay/start", "post", "admin", request)
        self.call("replay/start", "post", "admin", request, status=409)
        self.call("replay/stop", "post", "admin")
        self.call("replay/start", "post", "admin", request)
        for _ in range(100):
            time.sleep(0.02)
            snap = self.call("snapshot")
            if not snap["replay_running"]:
                break
        self.assertEqual(snap["events"], 15)
        self.assertFalse(snap["replay_running"])
        self.assertEqual(self.called, {(p, op) for p, methods in OPEN["paths"].items() for op in methods})

    def test_ws(self):
        observed = set()
        with self.client.websocket_connect("/v2/ws") as ws:
            self.hello(ws)
            welcome = self.receive(ws)
            snap = self.receive(ws)
            self.assertEqual(welcome["seq_now"], snap["seq"])
            observed.update([welcome["type"], snap["type"]])
            cursor = snap["seq"]
            self.call("inject/{scenario}", "post", "inject", scenario="spray")
            for _ in range(10):
                frame = self.receive(ws)
                self.assertEqual(frame["seq"], cursor + 1)
                cursor = frame["seq"]
                observed.add(frame["type"])
        self.call("budget", "put", "admin", {"target": 5})
        with self.client.websocket_connect("/v2/ws") as ws:
            self.hello(ws, resume_from_seq=cursor)
            self.assertEqual(self.receive(ws)["seq"], cursor)
            got = self.receive(ws)
            self.assertEqual(got["seq"], cursor + 1)
            self.assertEqual(got["type"], "budget_update")
        with self.client.websocket_connect("/v2/ws") as ws:
            self.hello(ws, resume_from_seq=1)
            self.receive(ws)
            self.assertEqual(self.receive(ws)["type"], "snapshot")
        for data in ("invalid", "x"*1025, json.dumps(dict(type="hello", protocol_version="2",
                                                            token=self.tokens["admin"]))):
            with self.client.websocket_connect("/v2/ws") as ws:
                ws.send_text(data)
                observed.add(self.receive(ws)["type"])
        heart = m.Heartbeat(seq=1, ts=m.utc(), type="heartbeat").model_dump()
        WS.validate(heart)
        observed.add(heart["type"])
        self.assertEqual(observed, {"welcome", "snapshot", "event", "session_update", "budget_update",
                                    "triage_update", "campaign_update", "model_scores", "heartbeat", "error"})

    def test_live_adapter(self):
        store = self.store
        store.live = True
        self.call("inject/{scenario}", "post", "inject", scenario="spray", status=409)
        at = m.utc()
        doc = dict(session_id="sample", start_time=at, end_time=at, src_ip="192.0.2.77",
                   anomaly_score=0.66, login_attempts_per_min=2, unique_usernames=1,
                   session_duration=5, command_count=1, failed_login_count=1)
        event = dict(session="sample", timestamp=at, eventid="cowrie.command.input",
                     password="never-export", input="ls 192.0.2.77")
        def handle(req):
            if req.url.path == "/":
                return httpx.Response(200, json={"version": {"number": "8.17.2"}})
            rows = [doc] if "athena-sessions" in req.url.path else [event, event]
            return httpx.Response(200, json={"hits": {"hits": [{"_source": r} for r in rows]}})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle), base_url="http://test") as c:
                await refresh(c, store)
                before = store.seq
                await refresh(c, store)
                self.assertEqual(store.seq, before)
        asyncio.run(run())
        self.assertEqual(self.call("health")["elasticsearch"], "connected")
        rows = self.call("sessions/{id}/events", id=next(iter(store.sessions)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["command"], "ls")
        for f in store.ring:
            WS.validate(f.model_dump())
            for forbidden in ["never-export", "192.0.2.77"]:
                self.assertNotIn(forbidden, encode(f))

    def test_configuration_and_summary(self):
        with patch.dict(os.environ, ATHENA_V2_SOURCE="elasticsearch",
                        ATHENA_V2_ES_URL="http://192.0.2.10:9200"):
            with self.assertRaises(ValueError):
                create_app()
        with patch.dict(os.environ, ATHENA_READ_TOKEN="short"):
            with self.assertRaises(ValueError):
                create_app()
        with patch("api.main.Path.read_bytes", return_value=b"{}"):
            self.call("eval/summary", status=409)
        example = dict(status="available", measured_at=m.utc(), metrics={"fixture": 0.0})
        with patch("api.main.Path.read_bytes", return_value=json.dumps(example).encode()):
            self.assertEqual(self.call("eval/summary"), example)
        for operations in OPEN["paths"].values():
            for op in operations.values():
                self.assertIn(op["x-athena-scope"], {"read", "admin", "inject"})


class Bounds(unittest.TestCase):
    def test_blocked_socket_coalesces_and_resyncs(self):
        async def run():
            token = secrets.token_hex(32)
            first = asyncio.Event()
            release = asyncio.Event()
            done = asyncio.Event()
            store = Store()
            sent = []

            class Slow:
                async def accept(self):
                    pass

                async def receive(self):
                    if not sent:
                        return {"type": "websocket.receive", "text": json.dumps(
                            dict(type="hello", token=token, protocol_version="2"))}
                    await done.wait()
                    return {"type": "websocket.disconnect"}

                async def send_text(self, text):
                    sent.append(json.loads(text))
                    if len(sent) == 2:
                        first.set()
                        await release.wait()
                    elif len(sent) > 2 and sent[-1]["type"] == "snapshot":
                        done.set()

            task = asyncio.create_task(serve(Slow(), store, {"read": token}))
            await asyncio.wait_for(first.wait(), 2)
            now = datetime.now(timezone.utc)
            for i in range(120):
                store.fixture("benign", str(i%3), now, i%5+1)
            release.set()
            await asyncio.wait_for(task, 3)
            self.assertEqual(sent[-1]["seq"], store.seq)
            self.assertEqual(sent[-1]["type"], "snapshot")
            self.assertEqual(len(sent[2:-1]), 3)
            self.assertEqual(len({f["session"]["id"] for f in sent[2:-1]}), 3)
            for frame in sent:
                WS.validate(frame)
        asyncio.run(run())

    def test_dedup_properties(self):
        rng = random.Random(4906)
        fields = ["session", "timestamp", "eventid", "message", "username", "password"]
        for _ in range(1000):
            row = {k: "".join(rng.choices("ab☃| ", k=rng.randrange(16))) for k in fields}
            key = dedup_key(row)
            self.assertEqual(key, tuple(row[k] for k in fields))
            self.assertEqual(key, dedup_key(dict(row, input="extra", metadata=rng.random())))
            for name in fields:
                self.assertNotEqual(key, dedup_key(dict(row, **{name: row[name]+"!"})))

    def test_lag_and_limits(self):
        store = Store()
        start = store.seq
        now = datetime.now(timezone.utc)
        for i in range(100):
            store.fixture("benign", str(i % 3), now, i % 5 + 1)
        frames = pending(store, start)
        self.assertEqual(frames[-1].type, "snapshot")
        self.assertEqual(len({f.session.id for f in frames[:-1]}), len(frames)-1)
        self.assertGreater(len(frames), 1)
        self.assertEqual(len(pending(store, start, True)), store.seq-start)
        for i in range(MAX_SESSIONS + 5):
            store.fixture("spray", str(i), now, 5)
        self.assertEqual(len(store.ring), RING)
        self.assertEqual(len(store.events), MAX_SESSIONS)
        self.assertEqual(len(pending(store, start)), 1)
        self.assertEqual(len(store.admitted), store.target)
        self.assertTrue(all(len(encode(f).encode()) <= MAX_BYTES for f in store.ring))
        with self.assertRaises(ValueError):
            encode(m.Error(seq=0, ts=m.utc(), type="error", detail="x"*MAX_BYTES))

    def test_rate(self):
        async def run():
            limiter = Limiter()
            start = time.monotonic()
            for _ in range(RATE+1):
                await limiter.wait()
            self.assertGreaterEqual(time.monotonic()-start, 1)
            self.assertEqual(len(limiter.sent), RATE)
        asyncio.run(run())
