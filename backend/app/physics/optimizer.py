"""Constrained Bayesian optimisation.

Looks for the settings that burn less using few trials, because every trial on a real vessel costs hours of steady sailing.

1. Physics (the digital twin) says what to expect; a Gaussian process for consumption and one for each constraint learn the
   difference between physics and this engine.
2. The next trial maximises expected improvement (EI), weighted by the probability of respecting every limit.
3. Trials happen only where limits are almost certainly respected and close to points already tried: never a jump.
4. The final advice is the point with the lowest expected consumption among the safe ones, without changes that are not needed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import norm, qmc

from app.physics.gp import GaussianProcess

TRIAL_SAFETY = 0.975  # minimum conservative probability of staying within limits to run a trial
ADVICE_SAFETY = 0.975  # and to give advice
MAX_STEP = 0.21  # maximum distance from a tried point, with every setting between 0 and 1
Z95 = 1.645  # one-sided 95%
MIN_PROVEN_GAIN = 0.15  # g/kWh: on a real vessel a permanent setting needs at least this, with 95% confidence
MIN_IMPROVEMENT = 0.05  # g/kWh: below this, more trials are not worth the time
EVIDENCE = 1.64  # how many standard deviations a gain must be worth to be trusted (95%, one side)
CHANGE_COST = 1.0  # g/kWh charged for moving one setting across its whole range
USELESS_CHANGE = 0.12  # g/kWh: a change worth less than this is removed


@dataclass(frozen=True)
class Variable:
    key: str
    min: float
    max: float
    step: float  # the smallest change that makes sense to set on board


@dataclass(frozen=True)
class Constraint:
    key: str
    limit: float
    noise: float
    scale: float  # how far the real engine can drift from the twin


@dataclass
class Trial:
    x: np.ndarray
    objective: float
    constraints: dict[str, float]
    kind: str  # start | explore | improve | confirm | measurement
    expected: float | None = None

    def feasible(self, constraints: list[Constraint]) -> bool:
        return all(self.constraints[c.key] <= c.limit for c in constraints)


@dataclass
class Result:
    trials: list[Trial]
    baseline: np.ndarray
    recommended: np.ndarray
    saving: float  # how much the objective drops, expected value (positive = better)
    uncertainty: float  # one standard deviation
    confidence: float  # probability of respecting every limit at the recommended point
    margins: dict[str, float] = field(default_factory=dict)
    search: Search | None = None


Evaluate = Callable[[np.ndarray], tuple[float, dict[str, float]]]
# Physics: points (n, d) → (objective, {constraint: values})
Physics = Callable[[np.ndarray], tuple[np.ndarray, dict[str, np.ndarray]]]


class Search:
    def __init__(self, variables: list[Variable], constraints: list[Constraint], physics: Physics, *, noise: float, scale: float, seed: int = 0,
                 allowed: Callable[[np.ndarray], np.ndarray] | None = None) -> None:
        """`allowed`: hard rules on the settings themselves (real units), which no probability can override."""
        self.variables, self.constraints, self.physics, self.allowed = variables, constraints, physics, allowed
        self.d = len(variables)
        self.lo = np.array([v.min for v in variables])
        self.span = np.array([v.max for v in variables]) - self.lo
        self.steps = np.array([v.step for v in variables])
        self.rng = np.random.default_rng(seed)
        self.seed = seed
        self.trials: list[Trial] = []
        self.gp = GaussianProcess(self.d, noise=noise, scale=scale, mean=lambda u: physics(self.real(u))[0])
        self.gp_constraints = {
            c.key: GaussianProcess(self.d, noise=c.noise, scale=c.scale, mean=lambda u, k=c.key: physics(self.real(u))[1][k]) for c in constraints
        }

    def unit(self, x: np.ndarray) -> np.ndarray:
        return (np.atleast_2d(x) - self.lo) / self.span

    def real(self, u: np.ndarray) -> np.ndarray:
        return self.lo + np.atleast_2d(u) * self.span

    def _snap(self, u: np.ndarray) -> np.ndarray:
        x = np.round(self.real(u) / self.steps) * self.steps
        return np.clip(self.unit(x), 0.0, 1.0)

    def learn(self, *, optimize: bool = True) -> None:
        u = self.unit(np.array([t.x for t in self.trials]))
        self.gp.fit(u, np.array([t.objective for t in self.trials]), optimize=optimize)
        for c in self.constraints:
            self.gp_constraints[c.key].fit(u, np.array([t.constraints[c.key] for t in self.trials]), optimize=optimize)

    def confidence(self, u: np.ndarray) -> np.ndarray:
        """Lower bound on the probability of respecting all limits together, whatever the correlation between them (Bonferroni)."""
        miss = np.zeros(len(np.atleast_2d(u)))
        for c in self.constraints:
            m, s = self.gp_constraints[c.key].predict(u)
            miss += norm.sf((c.limit - m) / np.maximum(s, 1e-9))
        p = np.clip(1 - miss, 0.0, 1.0)
        return p if self.allowed is None else p * self.allowed(self.real(u))

    def _candidates(self, n: int, seed: int) -> np.ndarray:
        """Points close to those already tried successfully, spread evenly, on the grid of settable values."""
        known = self.unit(np.array([t.x for t in self.trials if t.feasible(self.constraints)] or [self.trials[0].x]))
        sobol = qmc.Sobol(self.d, seed=self.seed * 1000 + seed).random(n)
        centres = known[self.rng.integers(len(known), size=n)]
        u = self._snap(np.clip(centres + (2 * sobol - 1) * MAX_STEP, 0, 1))
        return np.unique(np.vstack([u, self._snap(known)]), axis=0)

    def margins95(self, u: np.ndarray) -> dict[str, float]:
        """Room left below each limit with the 95% upper bound of the prediction."""
        out = {}
        for c in self.constraints:
            m, s = self.gp_constraints[c.key].predict(u)
            out[c.key] = float(c.limit - (m[0] + Z95 * s[0]))
        return out

    def proven(self, baseline: np.ndarray) -> np.ndarray:
        """The best setting actually tried within limits, if it beats the baseline beyond doubt; otherwise the baseline."""
        base = self.unit(baseline)
        best, gain = np.array(baseline, dtype=float), 0.0
        for t in self.trials:
            u = self.unit(t.x)
            if not t.feasible(self.constraints) or np.allclose(t.x, baseline) or self.confidence(u)[0] < ADVICE_SAFETY:
                continue
            delta, unsure = self.gp.difference(base, u)
            if -delta - Z95 * unsure >= MIN_PROVEN_GAIN and -delta > gain:
                best, gain = t.x.copy(), -delta
        return best

    def next_trial(self, seed: int) -> tuple[np.ndarray, float, float] | None:
        """The most promising trial that stays within limits: (point, expected improvement, predicted consumption)."""
        u = self._candidates(2048, seed)
        done = self.unit(np.array([t.x for t in self.trials]))
        u = u[(np.abs(u[:, None] - done[None]).max(-1) > 1e-6).all(1)]
        safe = self.confidence(u)
        u, safe = u[safe >= TRIAL_SAFETY], safe[safe >= TRIAL_SAFETY]
        if not len(u):
            return None
        m, s = self.gp.predict(u)
        good = [t.x for t in self.trials if t.feasible(self.constraints)] or [self.trials[0].x]
        reference = self.gp.predict(self.unit(np.array(good)))[0].min()  # the best estimate, not the luckiest: readings are noisy
        z = (reference - m) / np.maximum(s, 1e-9)
        ei = (reference - m) * norm.cdf(z) + s * norm.pdf(z)
        i = int(np.argmax(ei * safe))
        return self.real(u[i])[0], float(ei[i] * safe[i]), float(m[i])

    def recommend(self, baseline: np.ndarray) -> np.ndarray:
        """Lowest expected consumption among safe points, then every change that does not pay is set back."""
        u = np.vstack([self._candidates(4096, 777 + k) for k in range(2)])
        u = u[self.confidence(u) >= ADVICE_SAFETY]
        u0 = self.unit(baseline)
        if not len(u):
            return np.array(baseline, dtype=float)
        # among settings the model cannot tell apart, the one that changes least
        best = u[int(np.argmin(self.gp.predict(u)[0] + CHANGE_COST * np.abs(u - u0).sum(1)))].copy()
        for j in range(self.d):
            trial = best.copy()
            trial[j] = u0[0, j]
            lost, unsure = self.gp.difference(best, trial)
            # keep only a change that really pays (95%): the rest may be measurement noise
            if lost < max(USELESS_CHANGE, EVIDENCE * unsure) and self.confidence(trial)[0] >= ADVICE_SAFETY:
                best = trial
        if self.gp.predict(u0)[0][0] - self.gp.predict(best)[0][0] < USELESS_CHANGE:
            return np.array(baseline, dtype=float)
        return self.real(best)[0]


def optimize(
    variables: list[Variable], constraints: list[Constraint], physics: Physics, evaluate: Evaluate, baseline: np.ndarray, *, noise: float, scale: float,
    max_trials: int = 14, seed: int = 0,
) -> Result:
    search = Search(variables, constraints, physics, noise=noise, scale=scale, seed=seed)
    baseline = np.asarray(baseline, dtype=float)

    def trial(x: np.ndarray, kind: str, expected: float | None = None) -> None:
        y, c = evaluate(x)
        search.trials.append(Trial(np.array(x, dtype=float), float(y), {k: float(v) for k, v in c.items()}, kind, expected))

    trial(baseline, "start")
    search.learn(optimize=False)
    # First steps: small, safe and as different as possible, to see how this engine responds
    for k in range(min(3, max_trials - 2)):
        u = search._candidates(512, k)
        u = u[search.confidence(u) >= TRIAL_SAFETY]
        if not len(u):
            break
        done = search.unit(np.array([t.x for t in search.trials]))
        distance = np.linalg.norm(u[:, None] - done[None], axis=-1).min(1)
        i = int(np.argmax(distance))
        trial(search.real(u[i])[0], "explore", float(search.gp.predict(u[i])[0][0]))
        search.learn(optimize=False)
    weak = 0
    while len(search.trials) < max_trials - 1:
        search.learn()
        choice = search.next_trial(100 + len(search.trials))
        if choice is None:
            break
        x, ei, expected = choice
        weak = weak + 1 if ei < MIN_IMPROVEMENT else 0
        if weak >= 2:
            break
        trial(x, "improve", expected)
    search.learn()
    recommended = search.recommend(baseline)
    if not np.allclose(recommended, baseline):  # one last trial right at the advised point
        trial(recommended, "confirm", float(search.gp.predict(search.unit(recommended))[0][0]))
        search.learn()
        if search.confidence(search.unit(recommended))[0] < ADVICE_SAFETY:
            recommended = search.recommend(baseline)
    u = search.unit(recommended)
    delta, unc = search.gp.difference(search.unit(baseline), u)
    margins = {c.key: float(c.limit - search.gp_constraints[c.key].predict(u)[0][0]) for c in constraints}
    return Result(search.trials, baseline, recommended, -delta, unc, float(search.confidence(u)[0]), margins, search)
