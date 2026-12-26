"""La prova al banco: come si comportava il motore da nuovo a ogni carico. Fra un punto e l'altro si interpola senza inventare gobbe (PCHIP)."""

from __future__ import annotations

import numpy as np
from scipy.interpolate import PchipInterpolator

from app.tecnica.grandezze import CANALI, GRANDEZZE


class CurvaBanco:
    def __init__(self, punti: list[dict]) -> None:
        self.punti = sorted(punti, key=lambda p: p["carico"])
        if len(self.punti) < 2:
            raise ValueError("La prova al banco deve avere almeno due carichi.")
        self.carichi = np.array([p["carico"] for p in self.punti])
        self._f = {}
        for k in {c for p in self.punti for c in p} - {"carico"}:
            coppie = [(p["carico"], p[k]) for p in self.punti if p.get(k) is not None]
            if len(coppie) >= 2:
                x, y = zip(*coppie)
                self._f[k] = PchipInterpolator(x, y, extrapolate=True)

    def a(self, chiave: str, carico: float) -> float | None:
        f = self._f.get(chiave)
        return None if f is None else float(f(np.clip(carico, self.carichi[0] - 0.05, self.carichi[-1] + 0.05)))

    def tutto(self, carico: float) -> dict[str, float]:
        return {k: self.a(k, carico) for k in self._f}

    def scostamenti(self, iso: dict, carico: float) -> dict[str, float]:
        """Misurato meno atteso, nelle unità della grandezza (in percento per quelle relative)."""
        fuori = {}
        for k in CANALI:
            atteso, letto = self.a(k, carico), iso.get(k)
            if atteso is None or letto is None:
                continue
            fuori[k] = (letto / atteso - 1) * 100 if GRANDEZZE[k].relativa else letto - atteso
        return fuori
