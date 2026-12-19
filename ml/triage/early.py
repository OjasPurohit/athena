"""Portable first-login model. Shadow scores never change admission decisions."""
import json
import math
from collections import OrderedDict
from pathlib import Path

from .adaptive import Adaptive, Prefix

MODEL = Path(__file__).with_name("first_login.json")
FEATURES = ["log_delay","position","success","hour_sin","hour_cos","log_source_support",
            "source_rate","context_rate","joint_rate","recent_rate","log_recent_support"]
LOGINS = {"cowrie.login.success","cowrie.login.failed","SSH login"}
ACTIONS = {"exec_command","cowrie.command.input","cowrie.direct-tcpip.request",
           "cowrie.session.file_download","cowrie.session.file_upload"}


class Frozen:
    def __init__(self, path=MODEL):
        data=json.loads(Path(path).read_text(encoding="utf8"))
        self.bias=data["intercept"]
        self.weights=data["weights"]
        if (data.get("features")!=FEATURES or len(self.weights)!=len(FEATURES)
                or not all(math.isfinite(x) for x in [self.bias,*self.weights])):
            raise ValueError("Incompatible model")

    def predict(self, features):
        z=self.bias+sum(w*x for w,x in zip(self.weights,features,strict=True))
        return 1/(1+math.exp(-max(-50,min(50,z))))


class Shadow:
    """Process ordered Cowrie events without retaining payloads or IP strings."""
    def __init__(self, capacity=8192, model=None):
        self.model=model or Frozen()
        self.capacity=capacity
        self.active=OrderedDict()
        self.pending=OrderedDict()
        self.history=Adaptive()
        self.latest=-math.inf
        self.skipped=0

    def observe(self,sid,source,kind,now):
        if now < self.latest:
            self.skipped+=1
            return {}
        self.latest=now
        while self.pending:
            key=next(iter(self.pending))
            x,outcome=self.pending[key]
            if x.at+60>=now:
                break
            self.pending.popitem(last=False)
            self.history.learn(x,outcome,x.at+60)
        if kind=="cowrie.session.connect":
            self.active[sid]=[now,source,1,{}]
            if len(self.active)>self.capacity:
                self.active.popitem(last=False)
            return {}
        if sid not in self.active:
            return {}
        state=self.active[sid]
        state[2]+=1
        if sid in self.pending:
            record=self.pending[sid]
            if now>record[0].at and (kind in LOGINS or kind in ACTIONS):
                record[1]=1
        elif not state[3] and state[2]<=4:
            if kind in ACTIONS:
                self.active.pop(sid)
                return {}
            if kind in LOGINS:
                x=Prefix(now,int(state[1] or sid,16),now-state[0],state[2],
                         int(kind=="cowrie.login.success"))
                value,features=self.history.predict(x)
                state[3]={"Adaptive engagement":value,"Synthetic ML":self.model.predict(features)}
                self.pending[sid]=[x,0]
                if len(self.pending)>self.capacity:
                    self.pending.popitem(last=False)
                    self.skipped+=1
        if kind=="cowrie.session.closed":
            self.active.pop(sid,None)
        return state[3]
