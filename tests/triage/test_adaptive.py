"""Invariants for research-only first-login scoring and offline selection."""
import json

import numpy as np
import pytest

from api.state import Store
from api.triage import observe
from eval.field.__main__ import stream
from eval.field.datasets import CONNECT, example
from eval.train import train
from ml.triage.adaptive import Adaptive, Prefix, ReviewBudget
from ml.triage.early import Frozen, Shadow

FAIL = "cowrie.login.failed"
CMD = "cowrie.command.input"


def test_prefix_outcome_boundary():
    start = [(100,CONNECT,7),(102,FAIL,7)]
    assert example(start+[(102,CMD,7)])[-2:] == (0,0)
    assert example(start+[(162,CMD,7)])[-2:] == (1,1)
    assert example(start+[(163,CMD,7)])[-2:] == (0,0)
    assert example(start+[(105,FAIL,7)])[-2:] == (1,0)
    assert example([(1,CONNECT,7)]+[(2,"other",7)]*3+[(3,FAIL,7)]) is None
    assert example([(1,CONNECT,7),(2,CMD,7),(3,FAIL,7)]) is None


def test_no_label_leakage():
    rows=[(t,7,1.,2,0,0,0) for t in (1,2,61,62)]
    changed=rows.copy()
    changed[0]=(1,7,1.,2,0,1,0)
    a,b=stream(rows),stream(changed)
    for before,after in zip(a,b):
        np.testing.assert_equal(before[:3],after[:3])
    assert b[1][-1]>a[1][-1]


def test_maturity_capacity_and_time():
    learner=Adaptive(capacity=3)
    x=Prefix(100,7,1.,2,0)
    with pytest.raises(ValueError):
        learner.learn(x,1,159)
    learner.learn(x,1,160)
    assert len(learner.cells)<=3
    with pytest.raises(ValueError):
        learner.predict(x)


def test_online_budget_never_exceeded():
    gate=ReviewBudget(20,[0.1]*50,100)
    accepted=[gate.admit(.99,i/100.,.5) for i in range(100)]
    assert sum(accepted)==gate.used==20
    assert not gate.admit(1,.999,0.)


def test_shadow_preserves_first_score_and_matches_replay():
    s=Shadow()
    assert not s.observe("a","a",CONNECT,100)
    first=s.observe("a","a",FAIL,101)
    assert s.observe("a","a",CMD,102)==first
    s.observe("b","a",CONNECT,164)
    second=s.observe("b","a",FAIL,165)
    X,score=stream([(101,10,1.,2,0,1,1),(165,10,1.,2,0,0,0)])
    assert second["Adaptive engagement"]==pytest.approx(score[-1])
    assert second["Synthetic ML"]==pytest.approx(Frozen().predict(X[-1]))
    assert not s.observe("c","a",CONNECT,20)
    assert s.skipped==1


def test_read_model_emits_only_scores(monkeypatch):
    monkeypatch.setenv("ATHENA_TRIAGE","1")
    store=Store()
    sid=store.digest("fixture")
    for i,kind in enumerate([CONNECT,FAIL,CMD,"cowrie.session.closed"]):
        observe(store,sid,dict(eventid=kind,src_ip="private-fixture",
                               timestamp=f"2026-01-01T00:00:0{i}Z"))
    current=store.sessions[sid]
    assert 0<current.scores.detectors["Synthetic ML"]<1
    assert 0<current.scores.detectors["Adaptive engagement"]<1
    assert "private-fixture" not in current.model_dump_json()


def test_training_export_round_trip(tmp_path):
    report=train(5,1500,1000,tmp_path)
    assert 0<report["average_precision"]<=1
    path=tmp_path/"first_login.json"
    assert 0<Frozen(path).predict([0.]*11)<1
    data=json.loads(path.read_text())
    data["weights"][2]=float("inf")
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        Frozen(path)
