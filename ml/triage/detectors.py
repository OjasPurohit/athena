"""Prequential detector bank. Score each prefix before learning from it."""
import math
from collections import deque

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor

from .budget import Tail
from .features import BASE


def rule(x):
    return ((x["unique_usernames"] >= 4 and x["failed_login_count"] >= 3) or
            (x["failed_login_count"] >= 5 and x["login_attempts_per_min"] >= 8))


def expected_depth(n):
    return np.where(n <= 1, 0., np.where(n == 2, 1.,
                    2*(np.log(np.maximum(n-1, 1))+np.euler_gamma)-2*(n-1)/np.maximum(1,n)))


class Paths:
    """Flatten fitted sklearn trees to score one vector across all trees at once."""
    def __init__(self, X, trees, seed):
        forest = IsolationForest(n_estimators=trees, random_state=seed, contamination=.05).fit(X)
        self.norm = float(expected_depth(np.asarray(forest.max_samples_)))
        ts = [t.tree_ for t in forest.estimators_]
        offsets = np.cumsum([0]+[t.node_count for t in ts[:-1]])
        self.roots = offsets
        self.left = np.concatenate([np.where(t.children_left<0, -1, t.children_left+o)
                                    for t,o in zip(ts,offsets)])
        self.right = np.concatenate([t.children_right+o for t,o in zip(ts,offsets)])
        self.features = np.concatenate([t.feature for t in ts])
        self.threshold = np.concatenate([t.threshold for t in ts])
        self.mass = np.concatenate([t.n_node_samples for t in ts])
        self.correction = expected_depth(self.mass)

    def score(self, x):
        pos = self.roots.copy()
        depth = np.zeros(len(pos))
        importance = np.zeros(len(x))
        x = np.asarray(x, dtype=np.float32)
        while True:
            live = self.left[pos] >= 0
            if not live.any():
                break
            nodes = pos[live]
            col = self.features[nodes]
            child = np.where(x[col] <= self.threshold[nodes], self.left[nodes], self.right[nodes])
            # Local path attribution: early and low-mass branches get greater weight.
            gain = np.log(self.mass[nodes]/self.mass[child])/(1+depth[live])
            importance += np.bincount(col, weights=gain, minlength=len(x))
            depth[live] += 1
            pos[live] = child
        return float(2**(-(depth+self.correction[pos]).mean()/self.norm)), importance


class ObliqueForest:
    """Full-dimensional random hyperplane splits with size-corrected leaf depths."""
    def __init__(self, X, seed, trees=24):
        self.rng = np.random.default_rng(seed)
        self.height = math.ceil(math.log2(min(128,len(X))))
        self.norm = float(expected_depth(np.asarray(min(128,len(X)))))
        self.trees = [self.grow(X[self.rng.choice(len(X), min(128,len(X)), replace=False)],0)
                      for _ in range(trees)]

    def grow(self, X, level):
        if len(X)>1 and level < self.height:
            lo, hi = X.min(axis=0), X.max(axis=0)
            for _ in range(4):
                normal = self.rng.normal(size=X.shape[1])
                cut = self.rng.uniform(lo,hi) @ normal
                left = X @ normal <= cut
                if left.any() and not left.all():
                    return normal, cut, self.grow(X[left], level+1), self.grow(X[~left], level+1)
        return float(level+expected_depth(np.asarray(len(X))))

    def score(self, x):
        total = 0.
        for node in self.trees:
            while isinstance(node,tuple):
                w, cut, left, right = node
                node = left if x @ w <= cut else right
            total += node
        return 2**(-total/(self.norm*len(self.trees)))


class HalfSpace:
    """Windowed half-space trees with fixed dyadic cuts in scaled feature space."""
    def __init__(self, dim, seed, window=64, trees=24, height=7):
        rng = np.random.default_rng(seed)
        self.n = 0
        self.window, self.height = window, height
        self.rows = np.arange(trees)
        self.cols = rng.integers(dim,size=(trees,2**height))
        self.current = np.zeros((trees,2**(height+1)),dtype=int)
        self.reference = self.current.copy()

    def walk(self,x,learn):
        lo = np.zeros((len(self.rows),len(x)))
        hi = np.ones_like(lo)
        pos = np.ones(len(self.rows), dtype=int)
        total = 0.
        for level in range(1,self.height+1):
            col = self.cols[self.rows,pos]
            idx = self.rows, col
            mid = (lo[idx]+hi[idx])/2
            right = x[col] > mid
            pos = pos*2+right
            lo[idx] = np.where(right,mid,lo[idx])
            hi[idx] = np.where(right,hi[idx],mid)
            if learn:
                self.current[self.rows,pos] += 1
            else:
                total += self.reference[self.rows,pos].mean()*2**level
        if learn:
            self.n += 1
            if self.n % self.window == 0:
                self.reference, self.current = self.current, self.reference
                self.current.fill(0)
        return 1-total/(self.window*(2**(self.height+1)-2))


class Bank:
    """B0/B1 and D1–D4, D6. Batch models freeze after bounded prefix warm-up."""
    def __init__(self, seed=42, size=128, external=False, trees=48):
        if external:
            from importlib.util import find_spec
            missing = [n for n in ("river","isotree","pyod") if find_spec(n) is None]
            if missing:
                raise RuntimeError("Unavailable external detectors: " + ", ".join(missing))
        self.seed, self.size, self.external, self.trees = seed, size, external, trees
        self.training = deque(maxlen=size)
        self.ready = False
        self.names = None
        self.tails = {}
        self.subset = ("D1","D2","D3","D3b","D4")

    def array(self, x):
        return np.asarray([x[k] for k in self.names],dtype=float)

    def fit_partial(self, x, sample=True):
        if self.names is None:
            self.names = tuple(x)
            assert self.names[:4] == BASE
        row = self.array(x)
        if not self.ready:
            if sample:
                self.training.append(row)
            if len(self.training) == self.size:
                self.fit(np.asarray(self.training))
            return
        self.learn(self.scale(row))

    def scale(self,x):
        return np.clip((x-self.lo)/self.span,0.,1.)

    def fit(self, X):
        self.mid = np.median(X,axis=0)
        self.lo = X.min(axis=0)
        self.span = np.maximum(X.max(axis=0)-self.lo,1e-6)
        Z = self.scale(X)
        self.b1 = Paths(X[:,:4],150,self.seed)
        self.d1 = Paths(X,self.trees,self.seed)
        if self.external:
            from river import anomaly
            from isotree import IsolationForest as Extended
            from pyod.models.hbos import HBOS
            self.d2 = Extended(ndim=2, ntrees=24, nthreads=1, random_seed=self.seed)
            self.d2.fit(Z)
            self.stream = (anomaly.HalfSpaceTrees(n_trees=24,height=7,window_size=64,seed=self.seed),
                           anomaly.OneClassSVM())
            self.d4 = HBOS().fit(Z)
        else:
            self.d2 = ObliqueForest(Z,self.seed)
            self.hst = HalfSpace(X.shape[1],self.seed)
            self.mean = np.zeros(X.shape[1])
            self.var = np.ones(X.shape[1])
            self.d4 = LocalOutlierFactor(n_neighbors=15, novelty=True, algorithm="kd_tree").fit(Z)
        for z in Z:
            self.learn(z)
        self.ready = True
        self.training.clear()

    def learn(self,z):
        if self.external:
            for detector in self.stream:
                detector.learn_one(dict(enumerate(z)))
        else:
            self.hst.walk(z,True)
            delta = z-self.mean
            self.mean += .025*delta
            self.var = .975*(self.var+.025*delta**2)

    def raw(self,x):
        scores = {"B0":float(rule(x))}
        if not self.ready:
            return scores, None
        row = self.array(x)
        z = self.scale(row)
        scores["B1"] = self.b1.score(row[:4])[0]
        scores["D1"], weights = self.d1.score(row)
        if self.external:
            scores["D2"] = float(self.d2.predict(z[None,:],output="score")[0])
            scores["D3"],scores["D3b"] = (float(d.score_one(dict(enumerate(z)))) for d in self.stream)
            scores["D4"] = float(self.d4.decision_function(z[None,:])[0])
        else:
            scores["D2"] = float(self.d2.score(z))
            scores["D3"] = float(self.hst.walk(z,False))
            scores["D3b"] = float(np.mean(abs(z-self.mean)/np.sqrt(self.var+.01)))
            scores["D4"] = float(-self.d4.score_samples(z[None,:])[0])
        return scores, weights

    def score(self,x,update=True):
        scores, weights = self.raw(x)
        tails = {}
        for k,v in scores.items():
            reference = self.tails.setdefault(k,Tail())
            tails[k] = reference.p(v)
        if self.ready:
            scores["D6"] = sum(1-tails[k] for k in self.subset)/len(self.subset)
            tails["D6"] = self.tails.setdefault("D6",Tail()).p(scores["D6"])
        if update:
            for k,v in scores.items():
                self.tails[k].update(v)
        return scores,tails,weights

    def explain(self,x,weights=None,model="D1"):
        """Tree path weights for the two axis forests, median substitution otherwise."""
        if model == "B0" or not self.ready:
            return [("failed_login_count","high" if rule(x) else "low",1.)]
        row = self.array(x)
        if model=="B1":
            weights = self.b1.score(row[:4])[1]
        elif model=="D1":
            if weights is None:
                weights = self.d1.score(row)[1]
        else:
            baseline = self.score(x,False)[0][model]
            weights = np.array([abs(baseline-self.score(dict(x,**{k:self.mid[i]}),False)[0][model])
                                for i,k in enumerate(self.names)])
        order = np.argsort(-weights)[:3]
        total = weights.sum()
        return [(self.names[i],"high" if row[i]>self.mid[i] else "low",float(weights[i]/total))
                for i in order if weights[i]>0 and row[i]!=self.mid[i]]
