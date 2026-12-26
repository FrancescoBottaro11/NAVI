"""Ottimizzazione bayesiana con vincoli.

Cerca le regolazioni che fanno consumare meno usando poche prove, perché ogni prova su una nave vera costa ore di navigazione stabile.

1. La fisica (il gemello digitale) dice che cosa aspettarsi; un processo gaussiano per il consumo e uno per ogni vincolo imparano la
   differenza fra la fisica e questo motore.
2. La prova successiva massimizza il miglioramento atteso (EI), pesato con la probabilità di rispettare tutti i limiti.
3. Si prova solo dove i limiti sono quasi certamente rispettati e vicino a punti già provati: mai un salto.
4. Il consiglio finale è il punto con il consumo atteso più basso fra quelli sicuri, tolte le modifiche che non servono.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import norm, qmc

from app.tecnica.processo import ProcessoGaussiano

SICUREZZA_PROVA = 0.96  # probabilità minima di stare nei limiti per fare una prova
SICUREZZA_CONSIGLIO = 0.975  # e per dare un consiglio
PASSO_MASSIMO = 0.22  # distanza massima da un punto già provato, con ogni regolazione fra 0 e 1
MIGLIORAMENTO_MINIMO = 0.05  # g/kWh: sotto, altre prove non valgono il tempo
EVIDENZA = 1.64  # quante deviazioni standard deve valere un guadagno per fidarsi (95%, un lato)
MODIFICA_INUTILE = 0.12  # g/kWh: una modifica che rende meno di così si toglie


@dataclass(frozen=True)
class Variabile:
    chiave: str
    minimo: float
    massimo: float
    passo: float  # la più piccola regolazione che ha senso impostare a bordo


@dataclass(frozen=True)
class Vincolo:
    chiave: str
    limite: float
    rumore: float
    scala: float  # quanto il motore vero può scostarsi dal gemello


@dataclass
class Prova:
    x: np.ndarray
    obiettivo: float
    vincoli: dict[str, float]
    tipo: str  # partenza | esplora | migliora | conferma
    atteso: float | None = None

    def ammissibile(self, vincoli: list[Vincolo]) -> bool:
        return all(self.vincoli[v.chiave] <= v.limite for v in vincoli)


@dataclass
class Risultato:
    prove: list[Prova]
    partenza: np.ndarray
    consigliato: np.ndarray
    risparmio: float  # quanto scende l'obiettivo, valore atteso (positivo = meglio)
    incertezza: float  # una deviazione standard
    sicurezza: float  # probabilità di rispettare tutti i limiti nel punto consigliato
    margini: dict[str, float] = field(default_factory=dict)
    ricerca: "Ricerca | None" = None


Valuta = Callable[[np.ndarray], tuple[float, dict[str, float]]]
# La fisica: punti (n, d) → (obiettivo, {vincolo: valori})
Fisica = Callable[[np.ndarray], tuple[np.ndarray, dict[str, np.ndarray]]]


class Ricerca:
    def __init__(self, variabili: list[Variabile], vincoli: list[Vincolo], fisica: Fisica, *, rumore: float, scala: float, seme: int = 0) -> None:
        self.variabili, self.vincoli, self.fisica = variabili, vincoli, fisica
        self.d = len(variabili)
        self.lo = np.array([v.minimo for v in variabili])
        self.ampiezza = np.array([v.massimo for v in variabili]) - self.lo
        self.passi = np.array([v.passo for v in variabili])
        self.rng = np.random.default_rng(seme)
        self.seme = seme
        self.prove: list[Prova] = []
        self.gp = ProcessoGaussiano(self.d, rumore=rumore, scala=scala, media=lambda u: fisica(self.reali(u))[0])
        self.gp_vincoli = {
            v.chiave: ProcessoGaussiano(self.d, rumore=v.rumore, scala=v.scala, media=lambda u, k=v.chiave: fisica(self.reali(u))[1][k]) for v in vincoli
        }

    def unitari(self, x: np.ndarray) -> np.ndarray:
        return (np.atleast_2d(x) - self.lo) / self.ampiezza

    def reali(self, u: np.ndarray) -> np.ndarray:
        return self.lo + np.atleast_2d(u) * self.ampiezza

    def _arrotonda(self, u: np.ndarray) -> np.ndarray:
        x = np.round(self.reali(u) / self.passi) * self.passi
        return np.clip(self.unitari(x), 0.0, 1.0)

    def impara(self, *, ottimizza: bool = True) -> None:
        u = self.unitari(np.array([p.x for p in self.prove]))
        self.gp.adatta(u, np.array([p.obiettivo for p in self.prove]), ottimizza=ottimizza)
        for v in self.vincoli:
            self.gp_vincoli[v.chiave].adatta(u, np.array([p.vincoli[v.chiave] for p in self.prove]), ottimizza=ottimizza)

    def sicurezza(self, u: np.ndarray) -> np.ndarray:
        """Probabilità di rispettare tutti i limiti insieme."""
        p = np.ones(len(np.atleast_2d(u)))
        for v in self.vincoli:
            m, s = self.gp_vincoli[v.chiave].prevedi(u)
            p *= norm.cdf((v.limite - m) / np.maximum(s, 1e-9))
        return p

    def _candidati(self, n: int, seme: int) -> np.ndarray:
        """Punti vicini a quelli già provati e riusciti, sparsi in modo uniforme, sulla griglia delle regolazioni impostabili."""
        noti = self.unitari(np.array([p.x for p in self.prove if p.ammissibile(self.vincoli)] or [self.prove[0].x]))
        sobol = qmc.Sobol(self.d, seed=self.seme * 1000 + seme).random(n)
        centri = noti[self.rng.integers(len(noti), size=n)]
        u = self._arrotonda(np.clip(centri + (2 * sobol - 1) * PASSO_MASSIMO, 0, 1))
        return np.unique(np.vstack([u, self._arrotonda(noti)]), axis=0)

    def prossima(self, seme: int) -> tuple[np.ndarray, float, float] | None:
        """La prova che promette di più senza uscire dai limiti: (punto, miglioramento atteso, consumo previsto)."""
        u = self._candidati(2048, seme)
        fatte = self.unitari(np.array([p.x for p in self.prove]))
        u = u[(np.abs(u[:, None] - fatte[None]).max(-1) > 1e-6).all(1)]
        sicure = self.sicurezza(u)
        u, sicure = u[sicure >= SICUREZZA_PROVA], sicure[sicure >= SICUREZZA_PROVA]
        if not len(u):
            return None
        m, s = self.gp.prevedi(u)
        buone = [p.x for p in self.prove if p.ammissibile(self.vincoli)] or [self.prove[0].x]
        riferimento = self.gp.prevedi(self.unitari(np.array(buone)))[0].min()  # il migliore stimato, non il più fortunato: le misure hanno rumore
        z = (riferimento - m) / np.maximum(s, 1e-9)
        ei = (riferimento - m) * norm.cdf(z) + s * norm.pdf(z)
        i = int(np.argmax(ei * sicure))
        return self.reali(u[i])[0], float(ei[i] * sicure[i]), float(m[i])

    def consiglia(self, partenza: np.ndarray) -> np.ndarray:
        """Il consumo atteso più basso fra i punti sicuri, poi si riporta a zero ogni modifica che non rende."""
        u = np.vstack([self._candidati(4096, 777 + k) for k in range(2)])
        u = u[self.sicurezza(u) >= SICUREZZA_CONSIGLIO]
        u0 = self.unitari(partenza)
        if not len(u):
            return np.array(partenza, dtype=float)
        migliore = u[int(np.argmin(self.gp.prevedi(u)[0]))].copy()
        for j in range(self.d):
            prova = migliore.copy()
            prova[j] = u0[0, j]
            perso, incerto = self.gp.differenza(migliore, prova)
            # si tiene solo una modifica che rende davvero (95%): il resto può essere rumore di misura
            if perso < max(MODIFICA_INUTILE, EVIDENZA * incerto) and self.sicurezza(prova)[0] >= SICUREZZA_CONSIGLIO:
                migliore = prova
        if self.gp.prevedi(u0)[0][0] - self.gp.prevedi(migliore)[0][0] < MODIFICA_INUTILE:
            return np.array(partenza, dtype=float)
        return self.reali(migliore)[0]


def ottimizza(
    variabili: list[Variabile], vincoli: list[Vincolo], fisica: Fisica, valuta: Valuta, partenza: np.ndarray, *, rumore: float, scala: float,
    prove_massime: int = 14, seme: int = 0,
) -> Risultato:
    ricerca = Ricerca(variabili, vincoli, fisica, rumore=rumore, scala=scala, seme=seme)
    partenza = np.asarray(partenza, dtype=float)

    def prova(x: np.ndarray, tipo: str, atteso: float | None = None) -> None:
        y, c = valuta(x)
        ricerca.prove.append(Prova(np.array(x, dtype=float), float(y), {k: float(v) for k, v in c.items()}, tipo, atteso))

    prova(partenza, "partenza")
    ricerca.impara(ottimizza=False)
    # Primi passi: piccoli, sicuri e il più possibile diversi fra loro, per capire come risponde questo motore
    for k in range(min(3, prove_massime - 2)):
        u = ricerca._candidati(512, k)
        u = u[ricerca.sicurezza(u) >= SICUREZZA_PROVA]
        if not len(u):
            break
        fatte = ricerca.unitari(np.array([p.x for p in ricerca.prove]))
        lontananza = np.linalg.norm(u[:, None] - fatte[None], axis=-1).min(1)
        i = int(np.argmax(lontananza))
        prova(ricerca.reali(u[i])[0], "esplora", float(ricerca.gp.prevedi(u[i])[0][0]))
        ricerca.impara(ottimizza=False)
    deboli = 0
    while len(ricerca.prove) < prove_massime - 1:
        ricerca.impara()
        scelta = ricerca.prossima(100 + len(ricerca.prove))
        if scelta is None:
            break
        x, ei, atteso = scelta
        deboli = deboli + 1 if ei < MIGLIORAMENTO_MINIMO else 0
        if deboli >= 2:
            break
        prova(x, "migliora", atteso)
    ricerca.impara()
    consigliato = ricerca.consiglia(partenza)
    if not np.allclose(consigliato, partenza):  # un'ultima prova proprio nel punto consigliato
        prova(consigliato, "conferma", float(ricerca.gp.prevedi(ricerca.unitari(consigliato))[0][0]))
        ricerca.impara()
        if ricerca.sicurezza(ricerca.unitari(consigliato))[0] < SICUREZZA_CONSIGLIO:
            consigliato = ricerca.consiglia(partenza)
    u = ricerca.unitari(consigliato)
    delta, inc = ricerca.gp.differenza(ricerca.unitari(partenza), u)
    margini = {v.chiave: float(v.limite - ricerca.gp_vincoli[v.chiave].prevedi(u)[0][0]) for v in vincoli}
    return Risultato(ricerca.prove, partenza, consigliato, -delta, inc, float(ricerca.sicurezza(u)[0]), margini, ricerca)
