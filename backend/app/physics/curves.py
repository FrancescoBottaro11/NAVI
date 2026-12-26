"""The shop test: how the engine behaved when new at each load. Between points we interpolate without inventing bumps (PCHIP)."""

from __future__ import annotations

import numpy as np
from scipy.interpolate import PchipInterpolator

from app.physics.channels import CHANNELS, QUANTITIES


class ShopCurve:
    def __init__(self, points: list[dict]) -> None:
        self.points = sorted(points, key=lambda p: p["load"])
        if len(self.points) < 2:
            raise ValueError("The shop test needs at least two loads.")
        self.loads = np.array([p["load"] for p in self.points])
        self._f = {}
        for k in {c for p in self.points for c in p} - {"load"}:
            pairs = [(p["load"], p[k]) for p in self.points if p.get(k) is not None]
            if len(pairs) >= 2:
                x, y = zip(*pairs)
                self._f[k] = PchipInterpolator(x, y, extrapolate=True)

    def at(self, key: str, load: float) -> float | None:
        f = self._f.get(key)
        return None if f is None else float(f(np.clip(load, self.loads[0] - 0.05, self.loads[-1] + 0.05)))

    def all(self, load: float) -> dict[str, float]:
        return {k: self.at(k, load) for k in self._f}

    def deviations(self, iso: dict, load: float) -> dict[str, float]:
        """Measured minus expected, in the quantity's unit (in percent for relative ones)."""
        out = {}
        for k in CHANNELS:
            expected, read = self.at(k, load), iso.get(k)
            if expected is None or read is None:
                continue
            out[k] = (read / expected - 1) * 100 if QUANTITIES[k].relative else read - expected
        return out
