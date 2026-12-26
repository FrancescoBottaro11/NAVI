"""Gaussian process: the optimiser's statistical model.

From a few noisy trials it estimates the expected value of a quantity (consumption, pressure, NOx…) at every point AND how
uncertain the estimate is. Matérn 5/2 kernel with one length per setting (ARD), so it learns by itself which matter most.
Hyperparameters are chosen by maximising the likelihood with loose priors (MAP), with an exact gradient.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize

SQRT5 = np.sqrt(5.0)

# Priors on the hyperparameters, log scale: (mean, deviation). Inputs in [0, 1], outputs normalised.
PRIOR_LENGTH = (np.log(0.6), 0.6)
PRIOR_SIGNAL = (0.0, 1.0)
# Smallest standard deviation, as a share of the expected drift from physics, while there are fewer than 2d+3 points
VARIANCE_FLOOR = 0.25


def _distances(a: np.ndarray, b: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    d = (a[:, None, :] - b[None, :, :]) / lengths
    return np.sqrt(np.maximum((d**2).sum(-1), 1e-20))


def matern52(a: np.ndarray, b: np.ndarray, lengths: np.ndarray, variance: float) -> np.ndarray:
    r = _distances(a, b, lengths)
    return variance * (1 + SQRT5 * r + 5.0 / 3.0 * r**2) * np.exp(-SQRT5 * r)


class GaussianProcess:
    """`mean` is the physics: a function saying what to expect before trying (the digital twin). The process learns only the
    difference between physics and the real engine, so a few trials are enough."""

    def __init__(self, dimensions: int, *, noise: float, mean: Callable[[np.ndarray], np.ndarray] | None = None, scale: float = 1.0) -> None:
        self.d = dimensions
        self.mean = mean or (lambda x: np.zeros(len(x)))
        self.scale = float(scale)  # how far the real engine is expected to drift from physics
        self.noise_min = max(float(noise), 1e-6) / self.scale
        self.log_l = np.full(dimensions, PRIOR_LENGTH[0])
        self.log_s = 0.0  # log of the signal variance
        self.log_n = 2 * np.log(self.noise_min)  # log of the noise variance
        self.x = np.empty((0, dimensions))
        self.r = np.empty(0)
        self._cho = None
        self._ensemble: list = []

    # ----------------------------------------------------------------------------------------------------------- learning

    def _nmll(self, theta: np.ndarray, x: np.ndarray, r: np.ndarray) -> tuple[float, np.ndarray]:
        """Negative log-likelihood (plus priors) and its gradient."""
        n = len(x)
        ell, s2, n2 = np.exp(theta[: self.d]), np.exp(theta[self.d]), np.exp(theta[self.d + 1])
        diff2 = (x[:, None, :] - x[None, :, :]) ** 2 / ell**2
        rr = np.sqrt(np.maximum(diff2.sum(-1), 1e-20))
        e = np.exp(-SQRT5 * rr)
        k = s2 * (1 + SQRT5 * rr + 5 / 3 * rr**2) * e
        try:
            c = cho_factor(k + (n2 + 1e-8) * np.eye(n), lower=True)
        except np.linalg.LinAlgError:
            return 1e10, np.zeros_like(theta)
        alpha = cho_solve(c, r)
        value = 0.5 * r @ alpha + np.log(np.diag(c[0])).sum() + 0.5 * n * np.log(2 * np.pi)
        q = cho_solve(c, np.eye(n)) - np.outer(alpha, alpha)
        grad = np.empty_like(theta)
        base = s2 * 5 / 3 * (1 + SQRT5 * rr) * e  # dk/d(log ell_j) = base * diff2_j
        for j in range(self.d):
            grad[j] = 0.5 * np.sum(q * base * diff2[:, :, j])
        grad[self.d] = 0.5 * np.sum(q * k)
        grad[self.d + 1] = 0.5 * n2 * np.trace(q)
        ml, sl = PRIOR_LENGTH
        value += 0.5 * np.sum(((theta[: self.d] - ml) / sl) ** 2)
        grad[: self.d] += (theta[: self.d] - ml) / sl**2
        ms, ss = PRIOR_SIGNAL
        value += 0.5 * ((theta[self.d] - ms) / ss) ** 2
        grad[self.d] += (theta[self.d] - ms) / ss**2
        mn = 2 * np.log(self.noise_min)
        value += 0.5 * ((theta[self.d + 1] - mn) / 0.5) ** 2
        grad[self.d + 1] += (theta[self.d + 1] - mn) / 0.25
        return float(value), grad

    def fit(self, x: np.ndarray, y: np.ndarray, *, optimize: bool = True) -> GaussianProcess:
        self.x = np.atleast_2d(np.asarray(x, dtype=float))
        self.r = (np.asarray(y, dtype=float) - self.mean(self.x)) / self.scale
        if optimize and len(self.x) >= self.d + 2:
            bounds = [(np.log(0.12), np.log(6.0))] * self.d + [(np.log(0.02), np.log(20.0)), (2 * np.log(self.noise_min * 0.5), 2 * np.log(self.noise_min * 4))]
            starts = [np.r_[self.log_l, self.log_s, self.log_n], np.r_[np.full(self.d, PRIOR_LENGTH[0]), 0.0, 2 * np.log(self.noise_min)]]
            best = min(
                (minimize(self._nmll, p, args=(self.x, self.r), jac=True, bounds=bounds, method="L-BFGS-B", options={"maxiter": 60}) for p in starts),
                key=lambda e: e.fun,
            )
            self.log_l, self.log_s, self.log_n = best.x[: self.d], float(best.x[self.d]), float(best.x[self.d + 1])
        k = matern52(self.x, self.x, np.exp(self.log_l), np.exp(self.log_s)) + (np.exp(self.log_n) + 1e-8) * np.eye(len(self.x))
        self._cho = cho_factor(k, lower=True)
        self._alpha = cho_solve(self._cho, self.r)
        self._ensemble = self._neighbours()
        return self

    def _neighbours(self) -> list:
        """A few hyperparameter settings around the chosen one, weighted by how well each explains the data."""
        best = np.r_[self.log_l, self.log_s, self.log_n]
        thetas = [best]
        for shift_l, shift_s in ((0.4, 0.0), (-0.4, 0.0), (0.0, 0.8), (0.0, -0.8), (0.4, 0.8), (-0.4, -0.8)):
            thetas.append(best + np.r_[np.full(self.d, shift_l), shift_s, 0.0])
        fits, scores = [], []
        for t in thetas:
            ell, s2, n2 = np.exp(t[: self.d]), np.exp(t[self.d]), np.exp(t[self.d + 1])
            c = cho_factor(matern52(self.x, self.x, ell, s2) + (n2 + 1e-8) * np.eye(len(self.x)), lower=True)
            scores.append(-self._nmll(t, self.x, self.r)[0])
            fits.append((ell, s2, c, cho_solve(c, self.r)))
        w = np.exp(np.array(scores) - max(scores))
        return [(wi, *f) for wi, f in zip(w / w.sum(), fits)]

    def _floor(self) -> float:
        """With few points the data cannot justify a very small uncertainty."""
        return VARIANCE_FLOOR if len(self.x) < 2 * self.d + 3 else 0.0

    # --------------------------------------------------------------------------------------------------------- prediction

    def predict(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Expected value and standard deviation (of the true effect, without measurement noise)."""
        x = np.atleast_2d(np.asarray(x, dtype=float))
        m = self.mean(x)
        s2 = np.exp(self.log_s)
        if self._cho is None:
            return m, np.full(len(x), np.sqrt(s2) * self.scale)
        ks = matern52(x, self.x, np.exp(self.log_l), s2)
        v = solve_triangular(self._cho[0], ks.T, lower=True)
        mean, var = ks @ self._alpha, np.maximum(s2 - (v**2).sum(0), 1e-12)
        spread = np.zeros(len(x))
        for w, ell, e2, c, alpha in self._ensemble:
            k = matern52(x, self.x, ell, e2)
            half = solve_triangular(c[0], k.T, lower=True)
            spread += w * (np.maximum(e2 - (half**2).sum(0), 1e-12) + (k @ alpha - mean) ** 2)
        var = np.maximum.reduce([var, spread, np.full(len(x), self._floor() ** 2)])
        return m + self.scale * mean, self.scale * np.sqrt(var)

    @property
    def noise(self) -> float:
        """Standard deviation of one more measurement around the true value."""
        return float(self.scale * np.exp(0.5 * self.log_n))

    def difference(self, a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
        """How much the quantity changes from `a` to `b`, with its uncertainty (smaller than the sum of the two)."""
        p = np.vstack([a, b])
        s2 = np.exp(self.log_s)
        k = matern52(p, p, np.exp(self.log_l), s2)
        m = self.mean(p)
        if self._cho is not None:
            ks = matern52(p, self.x, np.exp(self.log_l), s2)
            v = solve_triangular(self._cho[0], ks.T, lower=True)
            m = m + self.scale * (ks @ self._alpha)
            k = k - v.T @ v
        var = max(k[0, 0] + k[1, 1] - 2 * k[0, 1], 0.0)
        if self._cho is not None and not np.allclose(p[0], p[1]):
            var = max(var, sum(w * self._difference_var(p, ell, e2, c) for w, ell, e2, c, _ in self._ensemble), self._floor() ** 2)
        return float(m[1] - m[0]), float(self.scale * np.sqrt(var))

    def _difference_var(self, p: np.ndarray, ell: np.ndarray, s2: float, c: tuple) -> float:
        half = solve_triangular(c[0], matern52(p, self.x, ell, s2).T, lower=True)
        k = matern52(p, p, ell, s2) - half.T @ half
        return max(float(k[0, 0] + k[1, 1] - 2 * k[0, 1]), 0.0)

    @property
    def importance(self) -> np.ndarray:
        """How much each input matters (inverse of length), normalised."""
        w = 1 / np.exp(self.log_l)
        return w / w.sum()
