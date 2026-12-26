"""L'ottimizzatore: si avvicina all'ottimo vero con poche prove, non esce dai limiti, non consiglia modifiche inutili."""

import numpy as np

from app.tecnica.ottimizza import Variabile, Vincolo, ottimizza

VAR = [Variabile("a", -10, 15, 0.5), Variabile("b", -8, 8, 0.5), Variabile("c", -5, 5, 0.5)]


def motore(seme):
    """Un motore «vero» che la fisica non conosce esattamente; la terza regolazione non conta nulla."""
    r = np.random.default_rng(seme)
    k, oa, ob = r.uniform(0.7, 1.3, 2), r.uniform(6, 14), r.uniform(-3, 4)
    vero = lambda x: 170 + 0.018 * k[0] * (x[..., 0] - oa) ** 2 + 0.03 * k[1] * (x[..., 1] - ob) ** 2
    pressione = lambda x: 160 + 1.0 * x[..., 0] + 0.5 * x[..., 1]
    fisica = lambda x: (170 + 0.018 * (x[:, 0] - 10) ** 2 + 0.03 * (x[:, 1] - 0.5) ** 2, {"p": 161 + 0.95 * x[:, 0] + 0.45 * x[:, 1]})
    valuta = lambda x: (vero(x) + r.normal(0, 0.15), {"p": pressione(x) + r.normal(0, 0.3)})
    return vero, pressione, fisica, valuta


def _esegui(seme, limite):
    vero, pressione, fisica, valuta = motore(seme)
    vincoli = [Vincolo("p", limite, 0.3, 2.0)]
    ris = ottimizza(VAR, vincoli, fisica, valuta, np.zeros(3), rumore=0.15, scala=1.0, seme=seme)
    griglia = np.stack(np.meshgrid(*[np.arange(v.minimo, v.massimo + 0.1, 0.5) for v in VAR[:2]], [0.0]), -1).reshape(-1, 3)
    ottimo = vero(griglia[pressione(griglia) <= limite]).min()
    return ris, vero(ris.consigliato) - ottimo, vero(np.zeros(3)) - vero(ris.consigliato), pressione


def test_vicino_all_ottimo_e_dentro_i_limiti():
    perdite, fuori, prove = [], 0, 0
    for seme in range(12):
        ris, perdita, guadagno, pressione = _esegui(seme, 168.0)
        perdite.append(perdita)
        assert pressione(ris.consigliato) <= 168.0 + 0.2
        assert abs(guadagno - ris.risparmio) < 4 * max(ris.incertezza, 0.1)  # la promessa è onesta
        fuori += sum(pressione(p.x) > 168.0 + 0.2 for p in ris.prove)
        prove += len(ris.prove)
        assert len(ris.prove) <= 14
    assert np.median(perdite) < 0.15 and max(perdite) < 0.6
    assert fuori / prove < 0.05


def test_non_tocca_cio_che_non_serve():
    assert sum(_esegui(s, 175.0)[0].consigliato[2] == 0 for s in range(8)) >= 7
