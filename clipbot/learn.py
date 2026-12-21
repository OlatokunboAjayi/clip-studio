"""The part that gets smarter every post.

Two Bayesian learners, both updated from real retention rewards:

1. LinearTS (linear Thompson sampling) over psychology features.
   Prior mean = PRIOR_WEIGHTS (so day-one = expert heuristics). Each reward shifts the
   posterior; sampling one weight vector per batch balances exploiting what works with
   exploring what might work better.

2. ArmBandit: Beta posteriors per hook *type* (curiosity, story, contrarian...), per creator,
   with a pooled cross-creator prior so a new friend never starts cold.
"""
from __future__ import annotations

import numpy as np

from .psychology import ARMS, FEATURE_ORDER, PRIOR_WEIGHTS

SCALE = 0.08  # maps heuristic weights onto the [0,1] reward scale
BIAS = 0.2


def vec(features: dict) -> np.ndarray:
    return np.array([1.0] + [float(features.get(k, 0.0)) for k in FEATURE_ORDER])


class LinearTS:
    def __init__(self, prior_strength: float = 25.0, noise: float = 0.15, state: dict | None = None):
        d = len(FEATURE_ORDER) + 1
        self.noise = noise
        if state and state.get("d") == d:
            self.A = np.array(state["A"])
            self.b = np.array(state["b"])
            self.n = state["n"]
        else:
            prior = np.array([BIAS] + [PRIOR_WEIGHTS[k] * SCALE for k in FEATURE_ORDER])
            self.A = np.eye(d) * prior_strength
            self.b = prior_strength * prior
            self.n = 0

    @property
    def mean(self) -> np.ndarray:
        return np.linalg.solve(self.A, self.b)

    def sample(self, rng: np.random.Generator) -> np.ndarray:
        cov = self.noise ** 2 * np.linalg.inv(self.A)
        cov = (cov + cov.T) / 2
        return rng.multivariate_normal(self.mean, cov)

    def update(self, features: dict, reward: float) -> None:
        x = vec(features)
        self.A += np.outer(x, x)
        self.b += reward * x
        self.n += 1

    def weights(self) -> dict:
        m = self.mean
        return {k: float(m[i + 1] / SCALE) for i, k in enumerate(FEATURE_ORDER)}

    def state(self) -> dict:
        return {"d": len(self.b), "A": self.A.tolist(), "b": self.b.tolist(), "n": self.n}


class ArmBandit:
    def __init__(self, state: dict | None = None):
        self.s = state or {}  # {"global": {arm: [a,b]}, "<creator>": {arm: [a,b]}}

    def _ab(self, who: str, arm: str) -> list[float]:
        return self.s.setdefault(who, {}).setdefault(arm, [1.0, 1.0])

    def sample(self, creator: str, rng: np.random.Generator, pool_w: float = 0.5) -> dict:
        out = {}
        for arm in ARMS:
            ga, gb = self._ab("global", arm)
            ca, cb = self._ab(creator, arm)
            out[arm] = float(rng.beta(ca + pool_w * (ga - 1), cb + pool_w * (gb - 1)))
        return out

    def update(self, creator: str, arm: str, reward: float) -> None:
        for who in ("global", creator):
            ab = self._ab(who, arm)
            ab[0] += reward
            ab[1] += 1.0 - reward

    def means(self, creator: str) -> dict:
        return {a: self._ab(creator, a)[0] / sum(self._ab(creator, a)) for a in ARMS}


class Learner:
    """Persists both models in the store, keyed per creator."""

    def __init__(self, store, creator: str, cfg: dict, seed: int | None = None):
        self.store, self.creator, self.cfg = store, creator, cfg
        lc = cfg["learning"]
        self.lin = LinearTS(lc["prior_strength"], state=store.get_model(f"lin:{creator}"))
        self.arms = ArmBandit(store.get_model("arms"))
        self.rng = np.random.default_rng(seed)
        self.theta = self.lin.sample(self.rng)  # one draw per batch = proper Thompson sampling
        self.arm_draw = self.arms.sample(creator, self.rng, lc["pooled_prior_weight"])

    def score(self, features: dict, arm: str, affinity: float = 0.5, conf: float = 0.0) -> float:
        base = float(vec(features) @ self.theta)
        return base + 0.15 * (self.arm_draw[arm] - 0.5) + 0.2 * conf * (affinity - 0.5)

    def update(self, features: dict, arm: str, reward: float) -> None:
        self.lin.update(features, reward)
        self.arms.update(self.creator, arm, reward)
        self.store.put_model(f"lin:{self.creator}", self.lin.state())
        self.store.put_model("arms", self.arms.s)
