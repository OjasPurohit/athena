import asyncio
import json
import math
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import numpy as np
from sklearn.ensemble import IsolationForest

from api import models as m
from api.sources import refresh
from api.state import Store
from ml.triage.budget import Policy, Tail
from ml.triage.campaigns import CampaignIndex, Distinct, tokens
from ml.triage.checks import KEY, series
from ml.triage.detectors import Bank, Paths, rule
from ml.triage.engine import Engine
from ml.triage.features import Context, Prefix, digest, normalize


class Checks(unittest.TestCase):
    def test_features_and_privacy(self):
        ctx=Context(KEY)
        ctx.common={digest(KEY,"sentinel")}
        state=Prefix(0)
        for i in range(4):
            state.update(dict(eventid="cowrie.login.failed",username=str(i),password="sentinel"),i,ctx)
        state.update(dict(eventid="cowrie.login.success",username="1"),4,ctx)
        state.update(dict(eventid="cowrie.command.input",input="pwd",tty_gaps_ms=[10,100]),5,ctx)
        state.update(dict(eventid="cowrie.command.failed",input={},message="CMD: date"),6,ctx)
        f=state.vector(ctx)
        self.assertEqual(f["login_attempts_per_min"],50)
        self.assertEqual(f["failures_before_success"],4)
        self.assertEqual(f["first_success"],4)
        self.assertEqual(f["command_count"],2)
        self.assertEqual(f["typed_fraction"],.5)
        self.assertEqual(f["common_fraction"],1)
        self.assertEqual(f["gap_regularity"],1)
        self.assertTrue(rule(f))
        self.assertNotIn("sentinel",repr(vars(state)))
        self.assertNotIn("192.0.2.1",normalize("device 192.0.2.1"))
        self.assertEqual(f["discovery"],2)

    def test_order_and_eviction(self):
        def encode(order):
            p=Prefix(0)
            ctx=Context(KEY)
            for i,k in enumerate(order):
                p.update(dict(eventid="cowrie.login.failed",username="opaque",password=str(k)),i,ctx)
            return p
        a,b=encode(range(10)),encode(reversed(range(10)))
        self.assertEqual(a.pairs,b.pairs)
        self.assertNotEqual(a.shingles,b.shingles)
        index=CampaignIndex(capacity=2,ttl=10)
        fp=tokens(a,KEY)
        first=index.match(fp,0,"a",1)
        second=index.match(fp,2,"b",2)
        self.assertEqual(first[0],second[0])
        self.assertLess(second[1],first[1])
        self.assertNotEqual(first[0],index.match(fp,20,"c",3)[0])
        self.assertEqual(index.evicted,1)
        self.assertLessEqual(len(index.buckets),16)
        h=Distinct()
        for i in range(1000):
            h.add(digest(KEY,i))
        self.assertLess(abs(h.estimate()-1000),400)

    def test_duplicates_late_events_and_bounds(self):
        engine=Engine(KEY,capacity=2,ttl=10)
        row={"eventid":"cowrie.session.connect"}
        r=engine.ingest("x",row,4)
        self.assertEqual(r.count,1)
        self.assertIsNone(engine.ingest("x",row,4))
        self.assertIsNone(engine.ingest("x",row,2))
        self.assertEqual(engine.late,1)
        for i in range(1,5):
            engine.ingest(str(i),row,i+10)
        self.assertEqual(len(engine.active),2)
        engine.ingest("new",row,100)
        self.assertEqual(len(engine.active),1)

    def test_dense_prefix_retains_events_and_throttles_learning(self):
        e=Engine(KEY)
        for i in range(3):
            r=e.ingest("dense",dict(eventid="cowrie.login.failed"),i*.001)
        self.assertEqual(r.count,3)
        self.assertEqual(r.features["failed_login_count"],3)
        self.assertEqual(e.policy.seen,2)
        self.assertEqual(e.ingest("dense",dict(eventid="cowrie.session.closed"),.004).count,4)

    def test_paths_reproduce_sklearn(self):
        x=np.random.default_rng(5).normal(size=(128,4))
        model=IsolationForest(n_estimators=24,random_state=4,contamination=.05).fit(x)
        paths=Paths(x,24,4)
        np.testing.assert_allclose([paths.score(row)[0] for row in x],-model.score_samples(x),atol=1e-10)

    def test_prequential_and_explanations(self):
        bank=Bank(size=64)
        e=Engine(KEY,bank=bank)
        for i in range(32):
            for at,row in series(i,10*i,i%6,.2+i/60):
                r=e.ingest(str(i),row,at)
        self.assertEqual(set(r.scores),{"B0","B1","D1","D2","D3","D3b","D4","D6"})
        self.assertTrue(all(math.isfinite(v) for v in r.scores.values()))
        self.assertTrue(all(0<v<=1 for v in r.tails.values()))
        before={k:len(t.values) for k,t in bank.tails.items()}
        for name in r.scores:
            for feature,direction,weight in bank.explain(r.features,model=name):
                self.assertIn(feature,r.features)
                self.assertIn(direction,["low","high"])
                self.assertTrue(0<=weight<=1)
        self.assertEqual(before,{k:len(t.values) for k,t in bank.tails.items()})

    def test_budget_and_reset(self):
        policy=Policy(target=2)
        self.assertEqual(sum(policy.consider(.9,0)[1] for _ in range(12)),2)
        self.assertTrue(policy.consider(.9,1)[1])
        self.assertFalse(policy.consider(.95,0)[1])
        policy.target=0
        self.assertFalse(policy.consider(.99,2)[1])
        tail=Tail(size=3)
        for x in range(10):
            tail.update(x)
        self.assertEqual(len(tail.values),3)
        self.assertLess(tail.p(11),tail.p(6))

    def test_raw_stream_no_derived_index_or_secrets(self):
        with patch.dict(os.environ,ATHENA_TRIAGE="1",ATHENA_V2_SOURCE="elasticsearch"):
            store=Store()
        now=datetime.now(timezone.utc)-timedelta(seconds=10)
        docs=[]
        for j in range(6):
            docs.append(dict(session="test",eventid="cowrie.login.failed",username="private-name",
                             password="private-data",src_ip="192.0.2.8",version="private-version",
                             timestamp=m.utc(now+timedelta(seconds=j))))
        def respond(req):
            if req.url.path=="/":
                return httpx.Response(200,json={"version":{"number":"8.17.2"}})
            self.assertEqual(req.url.path,"/cowrie-logs-*/_search")
            return httpx.Response(200,json={"hits":{"hits":[{"_source":d} for d in reversed(docs)]}})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond),base_url="http://test") as client:
                await refresh(client,store)
                seq=store.seq
                await refresh(client,store)
                self.assertEqual(seq,store.seq)
        asyncio.run(run())
        session=next(iter(store.sessions.values()))
        self.assertEqual(session.state,"open")
        self.assertEqual(session.events_seen,6)
        self.assertEqual(session.flag_latency_events,5)
        self.assertEqual(session.flag_latency_seconds,4)
        self.assertEqual(store.budget().used,1)
        for frame in store.ring:
            self.assertNotIn("private-",frame.model_dump_json())
            self.assertNotIn("192.0.2",frame.model_dump_json())

    def test_fixture_contract_and_membership(self):
        with patch.dict(os.environ,ATHENA_TRIAGE="1",ATHENA_V2_SOURCE="offline"):
            store=Store()
        store.target=1
        for i in range(45):
            store.fixture("spray",str(i),datetime.now(timezone.utc)-timedelta(seconds=6),5)
        self.assertEqual(store.budget().used,1)
        self.assertEqual(sum(len(c.members) for c in store.campaigns.values()),45)
        for session in store.sessions.values():
            self.assertIn(session.id,store.campaigns[session.campaign_id].members)
        self.assertIn("D6",store.sessions["44"].scores.detectors)
        self.assertTrue(all(m.protocol.validate_json(frame.model_dump_json()) for frame in store.ring))
