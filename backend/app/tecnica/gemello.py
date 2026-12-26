"""Il gemello digitale: che cosa cambia nel motore quando si tocca una regolazione.

È un modello semplice e dichiarato, non una simulazione termodinamica completa. La pendenza della pressione massima (0,20-0,25 g/kWh per
bar) è pubblicata da MAN; NOx per bar, effetto della valvola di scarico e temperature sono STIME (docs/FONTI.md). Per questo il gemello è
solo il punto di partenza dell'ottimizzatore, che poi impara dal motore vero.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.tecnica.curve import CurvaBanco
from app.tecnica.ottimizza import Variabile, Vincolo

COEFFICIENTI = {
    "sfoc_pmax": -0.23, "sfoc_pmax2": 0.006,  # g/kWh per bar, e quanto l'effetto si smorza
    "sfoc_pcomp": -0.05, "sfoc_pcomp2": 0.009,
    "sfoc_scarico2": 0.45, "scarico_ottimo": 0.9,  # gradi di anticipo che convengono a basso carico
    "nox_pmax": 0.20, "nox_pcomp": 0.04, "nox_scarico": -0.15,
    "t_pmax": -1.0, "t_pcomp": -0.4, "t_scarico": 4.0,
    "giri_pmax": -0.05, "giri_scarico": 0.7,
}


@dataclass(frozen=True)
class Leva:
    chiave: str
    nome: str
    unita: str
    minimo: float
    massimo: float
    passo: float
    spiegazione: str
    dove: str  # dove si trova sul pannello


MAN = [
    Leva("pmax", "Pressione massima", "bar", -6, 12, 0.5, "Più alta è, più energia si ricava dallo stesso carburante, finché il motore la sopporta.", "Pannello MOP → Process Adjustment → Cylinder Press. → Pmax offset"),
    Leva("compressione", "Rapporto di compressione", "", -0.6, 1.0, 0.1, "Quanto si schiaccia l'aria prima di bruciare: serve a dare spazio alla pressione massima.", "Pannello MOP → Process Adjustment → Pcomp/Pscav ratio offset"),
    Leva("scarico", "Apertura della valvola di scarico", "°", -2.0, 0.0, 0.5, "Aprire prima dà più spinta alla turbosoffiante, ma toglie un po' di lavoro al pistone.", "Pannello MOP → Exhaust Valve → Open timing offset"),
]
WINGD = [
    Leva("iniezione", "Anticipo dell'iniezione", "°", -1.5, 1.5, 0.1, "Iniettare prima alza la pressione massima e fa rendere di più il carburante.", "flexView → Adjust → Injection begin offset"),
    Leva("chiusura", "Chiusura della valvola di scarico", "°", -1.5, 2.0, 0.25, "Chiudere prima intrappola più aria e alza la compressione.", "flexView → Adjust → Exhaust valve closing offset"),
]
CAMME = [
    Leva("vit", "Pressione massima (con la VIT)", "bar", -5, 6, 1.0, "Si sposta il perno comune della VIT, che anticipa l'iniezione su tutti i cilindri.", "Perno comune della VIT, circa 1 bar per ogni spessore"),
]


def leve(costruttore: str, controllo: str) -> list[Leva]:
    if controllo == "camme":
        return CAMME
    return WINGD if costruttore.lower().startswith(("wingd", "wärtsilä", "wartsila")) else MAN


def _fisiche(x: np.ndarray, insieme: list[Leva], pscav: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Regolazioni → scarti di (pressione massima, compressione, gradi di anticipo dello scarico)."""
    zero = np.zeros(len(x))
    if insieme is CAMME:
        return x[:, 0], zero, zero
    if insieme is WINGD:
        dc = 2.5 * x[:, 1]
        return 3.2 * x[:, 0] + 0.8 * dc, dc, zero
    return x[:, 0], x[:, 1] * pscav, -x[:, 2]


def effetti(x: np.ndarray, insieme: list[Leva], carico: float, pscav: float, coeff: dict | None = None, deriva: float = 0.0) -> dict[str, np.ndarray]:
    """Scarti dal motore con le regolazioni a zero. `deriva` = bar di pressione massima persi rispetto alla prova al banco."""
    c = {**COEFFICIENTI, **(coeff or {})}
    x = np.atleast_2d(np.asarray(x, dtype=float))
    dp, dc, de = _fisiche(x, insieme, pscav)
    q = lambda p: c["sfoc_pmax"] * p + c["sfoc_pmax2"] * p**2
    ott = c["scarico_ottimo"] * float(np.clip((0.85 - carico) / 0.35, 0, 1))
    return {
        "sfoc": q(dp + deriva) - q(deriva) + c["sfoc_pcomp"] * dc + c["sfoc_pcomp2"] * dc**2 + c["sfoc_scarico2"] * ((de - ott) ** 2 - ott**2) * 0.5,
        "pmax": dp, "pcomp": dc,
        "nox": c["nox_pmax"] * dp + c["nox_pcomp"] * dc + c["nox_scarico"] * de,
        "t_scarico": c["t_pmax"] * dp + c["t_pcomp"] * dc + c["t_scarico"] * de,
        "t_prima_turbina": c["t_pmax"] * dp + c["t_pcomp"] * dc + c["t_scarico"] * de,
        "t_dopo_turbina": 0.7 * c["t_pmax"] * dp + 0.3 * c["t_scarico"] * de,
        "giri_turbo": c["giri_pmax"] * dp + c["giri_scarico"] * de,
        "pscav": 0.012 * de - 0.002 * dp,
    }


NOMI_VINCOLI = {
    "pmax_alto": ("Pressione massima al 90% del carico", "bar"),
    "salita": ("Salto fra compressione e pressione massima", "bar"),
    "t_prima_turbina": ("Gas prima della turbina", "°C"),
    "giri_turbo": ("Giri della turbosoffiante", "%"),
    "nox": ("Ossidi di azoto (NOx)", "g/kWh"),
}


class Problema:
    """Il problema dell'ottimizzatore per un motore a un carico: variabili, vincoli e la fisica che li prevede."""

    def __init__(self, *, costruttore: str, controllo: str, curva: CurvaBanco, limiti: dict, carico: float, stato: dict[str, float]) -> None:
        """`stato` = i valori ISO attesi adesso con tutte le regolazioni a zero."""
        self.insieme = leve(costruttore, controllo)
        self.curva, self.limiti, self.carico, self.stato = curva, limiti, carico, stato
        self.salto90 = (curva.a("pmax", 0.9) or 0) - (curva.a("pmax", carico) or 0) if carico < 0.9 else 0.0
        self.salto90_giri = 100.0 * ((curva.a("giri_turbo", 0.9) or 1) / (limiti.get("giri_turbo") or 1e9)) if limiti.get("giri_turbo") else 0
        self.deriva = min((stato.get("pmax") or 0) - (curva.a("pmax", carico) or 0), 0.0)
        self.variabili = [Variabile(v.chiave, v.minimo, v.massimo, v.passo) for v in self.insieme]
        rumore = {"pmax_alto": 0.5, "salita": 0.6, "t_prima_turbina": 2.0, "giri_turbo": 0.2, "nox": 0.12}
        scala = {"pmax_alto": 1.2, "salita": 1.5, "t_prima_turbina": 5.0, "giri_turbo": 0.5, "nox": 0.35}
        lim = {"pmax_alto": limiti.get("pmax"), "salita": limiti.get("salita"), "t_prima_turbina": limiti.get("t_prima_turbina"), "giri_turbo": 97.0 if limiti.get("giri_turbo") else None, "nox": limiti.get("nox")}
        self.vincoli = [Vincolo(k, float(v), rumore[k], scala[k]) for k, v in lim.items() if v is not None]

    def da_effetti(self, e: dict[str, np.ndarray]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        s = self.stato
        c = {
            "pmax_alto": s["pmax"] + self.salto90 + e["pmax"],
            "salita": s["pmax"] - s["pcomp"] + e["pmax"] - e["pcomp"],
            "t_prima_turbina": s["t_prima_turbina"] + e["t_prima_turbina"],
            "giri_turbo": self.salto90_giri + e["giri_turbo"],
            "nox": s["nox"] + e["nox"],
        }
        return s["sfoc"] + e["sfoc"], {v.chiave: c[v.chiave] for v in self.vincoli}

    def fisica(self, x: np.ndarray) -> tuple[np.ndarray, dict[str, np.ndarray]]:
        return self.da_effetti(effetti(x, self.insieme, self.carico, self.stato["pscav"], deriva=self.deriva))

    def vettore(self, regolazioni: dict) -> np.ndarray:
        return np.array([float(regolazioni.get(v.chiave, 0.0)) for v in self.insieme])

    def dizionario(self, x: np.ndarray) -> dict[str, float]:
        return {v.chiave: round(float(a), 2) + 0.0 for v, a in zip(self.insieme, x)}
