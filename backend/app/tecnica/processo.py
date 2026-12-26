"""Processo gaussiano: il modello statistico dell'ottimizzatore.

Da poche prove rumorose stima il valore atteso di una grandezza (consumo, pressione, NOx…) in ogni punto E quanto è incerta la stima.
Nucleo di Matérn 5/2 con una lunghezza per ogni regolazione (ARD), così impara da solo quali contano di più. Gli iperparametri si
scelgono massimizzando la verosimiglianza con distribuzioni a priori poco stringenti (MAP), con gradiente esatto.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.optimize import minimize

RADICE5 = np.sqrt(5.0)

# A priori sugli iperparametri, in scala logaritmica: (media, deviazione). Ingressi in [0, 1], uscite normalizzate.
PRIORE_LUNGHEZZA = (np.log(0.6), 0.6)
PRIORE_SEGNALE = (0.0, 1.0)


def _distanze(a: np.ndarray, b: np.ndarray, lunghezze: np.ndarray) -> np.ndarray:
    d = (a[:, None, :] - b[None, :, :]) / lunghezze
    return np.sqrt(np.maximum((d**2).sum(-1), 1e-20))


def matern52(a: np.ndarray, b: np.ndarray, lunghezze: np.ndarray, varianza: float) -> np.ndarray:
    r = _distanze(a, b, lunghezze)
    return varianza * (1 + RADICE5 * r + 5.0 / 3.0 * r**2) * np.exp(-RADICE5 * r)


class ProcessoGaussiano:
    """`media` è la fisica: una funzione che dice che cosa ci si aspetta prima di aver provato (il gemello digitale). Il processo impara
    solo la differenza fra la fisica e il motore vero, per questo bastano poche prove."""

    def __init__(self, dimensioni: int, *, rumore: float, media: Callable[[np.ndarray], np.ndarray] | None = None, scala: float = 1.0) -> None:
        self.d = dimensioni
        self.media = media or (lambda x: np.zeros(len(x)))
        self.scala = float(scala)  # quanto ci si aspetta che il motore vero possa scostarsi dalla fisica
        self.rumore_min = max(float(rumore), 1e-6) / self.scala
        self.log_l = np.full(dimensioni, PRIORE_LUNGHEZZA[0])
        self.log_s = 0.0  # log della varianza del segnale
        self.log_n = 2 * np.log(self.rumore_min)  # log della varianza del rumore
        self.x = np.empty((0, dimensioni))
        self.r = np.empty(0)
        self._cho = None

    # ------------------------------------------------------------------------------------------------------ apprendimento

    def _nmll(self, theta: np.ndarray, x: np.ndarray, r: np.ndarray) -> tuple[float, np.ndarray]:
        """Meno log-verosimiglianza (più gli a priori) e il suo gradiente."""
        n = len(x)
        ell, s2, n2 = np.exp(theta[: self.d]), np.exp(theta[self.d]), np.exp(theta[self.d + 1])
        diff2 = (x[:, None, :] - x[None, :, :]) ** 2 / ell**2
        rr = np.sqrt(np.maximum(diff2.sum(-1), 1e-20))
        e = np.exp(-RADICE5 * rr)
        k = s2 * (1 + RADICE5 * rr + 5 / 3 * rr**2) * e
        try:
            c = cho_factor(k + (n2 + 1e-8) * np.eye(n), lower=True)
        except np.linalg.LinAlgError:
            return 1e10, np.zeros_like(theta)
        alfa = cho_solve(c, r)
        valore = 0.5 * r @ alfa + np.log(np.diag(c[0])).sum() + 0.5 * n * np.log(2 * np.pi)
        q = cho_solve(c, np.eye(n)) - np.outer(alfa, alfa)
        grad = np.empty_like(theta)
        base = s2 * 5 / 3 * (1 + RADICE5 * rr) * e  # dk/d(log ell_j) = base * diff2_j
        for j in range(self.d):
            grad[j] = 0.5 * np.sum(q * base * diff2[:, :, j])
        grad[self.d] = 0.5 * np.sum(q * k)
        grad[self.d + 1] = 0.5 * n2 * np.trace(q)
        ml, sl = PRIORE_LUNGHEZZA
        valore += 0.5 * np.sum(((theta[: self.d] - ml) / sl) ** 2)
        grad[: self.d] += (theta[: self.d] - ml) / sl**2
        ms, ss = PRIORE_SEGNALE
        valore += 0.5 * ((theta[self.d] - ms) / ss) ** 2
        grad[self.d] += (theta[self.d] - ms) / ss**2
        mn = 2 * np.log(self.rumore_min)
        valore += 0.5 * ((theta[self.d + 1] - mn) / 0.5) ** 2
        grad[self.d + 1] += (theta[self.d + 1] - mn) / 0.25
        return float(valore), grad

    def adatta(self, x: np.ndarray, y: np.ndarray, *, ottimizza: bool = True) -> ProcessoGaussiano:
        self.x = np.atleast_2d(np.asarray(x, dtype=float))
        self.r = (np.asarray(y, dtype=float) - self.media(self.x)) / self.scala
        if ottimizza and len(self.x) >= self.d + 2:
            limiti = [(np.log(0.12), np.log(6.0))] * self.d + [(np.log(0.02), np.log(20.0)), (2 * np.log(self.rumore_min * 0.5), 2 * np.log(self.rumore_min * 4))]
            partenze = [np.r_[self.log_l, self.log_s, self.log_n], np.r_[np.full(self.d, PRIORE_LUNGHEZZA[0]), 0.0, 2 * np.log(self.rumore_min)]]
            migliore = min(
                (minimize(self._nmll, p, args=(self.x, self.r), jac=True, bounds=limiti, method="L-BFGS-B", options={"maxiter": 60}) for p in partenze),
                key=lambda e: e.fun,
            )
            self.log_l, self.log_s, self.log_n = migliore.x[: self.d], float(migliore.x[self.d]), float(migliore.x[self.d + 1])
        k = matern52(self.x, self.x, np.exp(self.log_l), np.exp(self.log_s)) + (np.exp(self.log_n) + 1e-8) * np.eye(len(self.x))
        self._cho = cho_factor(k, lower=True)
        self._alfa = cho_solve(self._cho, self.r)
        return self

    # --------------------------------------------------------------------------------------------------------- previsione

    def prevedi(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Valore atteso e deviazione standard (dell'effetto vero, senza il rumore di misura)."""
        x = np.atleast_2d(np.asarray(x, dtype=float))
        m = self.media(x)
        s2 = np.exp(self.log_s)
        if self._cho is None:
            return m, np.full(len(x), np.sqrt(s2) * self.scala)
        ks = matern52(x, self.x, np.exp(self.log_l), s2)
        v = solve_triangular(self._cho[0], ks.T, lower=True)
        var = np.maximum(s2 - (v**2).sum(0), 1e-12)
        return m + self.scala * (ks @ self._alfa), self.scala * np.sqrt(var)

    def differenza(self, a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
        """Quanto cambia la grandezza passando da `a` a `b`, con la sua incertezza (che è minore della somma delle due)."""
        p = np.vstack([a, b])
        s2 = np.exp(self.log_s)
        k = matern52(p, p, np.exp(self.log_l), s2)
        m = self.media(p)
        if self._cho is not None:
            ks = matern52(p, self.x, np.exp(self.log_l), s2)
            v = solve_triangular(self._cho[0], ks.T, lower=True)
            m = m + self.scala * (ks @ self._alfa)
            k = k - v.T @ v
        var = max(k[0, 0] + k[1, 1] - 2 * k[0, 1], 0.0)
        return float(m[1] - m[0]), float(self.scala * np.sqrt(var))

    @property
    def importanza(self) -> np.ndarray:
        """Quanto conta ogni ingresso (inverso della lunghezza), normalizzato."""
        w = 1 / np.exp(self.log_l)
        return w / w.sum()
