"""Riporta una misura alle condizioni ISO (aria 25 °C, acqua 25 °C, 1000 mbar, carburante da 42.700 kJ/kg).

Senza questo passo una nave ai tropici sembrerebbe sempre guasta. Coefficienti: manuali e guide di progetto MAN per i due tempi (fonti
in docs/FONTI.md, righe ISO). WinGD non li pubblica: per i suoi motori si usano gli stessi e il risultato è segnato «approssimato».
"""

from __future__ import annotations

T_RIF, P_RIF, PCI_RIF, CONTRO_RIF = 25.0, 1000.0, 42_700.0, 300.0

# A_iso = A + (t − 25)·F·(K + A): qui le pressioni sono già assolute, quindi K = 0
F_ARIA = {"pmax": 2.198e-3, "pcomp": 2.954e-3, "pscav": 2.856e-3, "t_scarico": -2.466e-3}
F_ACQUA = {"pmax": -0.810e-3, "pcomp": -1.530e-3, "pscav": -2.220e-3, "t_scarico": -0.590e-3}


def fattore_sfoc(t_aria: float, t_acqua: float, p_ambiente: float) -> float:
    """Quanto l'ambiente fa salire il consumo (1,00 = niente). Valori per la pressione massima non riportata al suo posto."""
    pct = 0.41 * (t_acqua - T_RIF) / 10 + 0.71 * (t_aria - T_RIF) / 10 - 0.05 * (p_ambiente - P_RIF) / 10
    return 1 + pct / 100


def _scarto_dopo_turbina(t_aria: float, t_acqua: float, p_ambiente: float) -> float:
    return 1.6 * (t_aria - T_RIF) - 0.01 * (p_ambiente - P_RIF) + 0.1 * (t_acqua - T_RIF)


def _ambiente(v: dict) -> tuple[float, float, float, float]:
    return (v.get("t_aria") or T_RIF, v.get("t_acqua") or T_RIF, v.get("p_ambiente") or P_RIF, v.get("pci") or PCI_RIF)


def a_iso(valori: dict) -> dict:
    """Valori letti → valori ISO. Ciò che manca resta mancante; le grandezze locali (cadute di pressione) non si correggono."""
    t_aria, t_acqua, p_amb, pci = _ambiente(valori)
    fuori = {k: v for k, v in valori.items() if v is not None}
    for k, f in F_ARIA.items():
        if k in fuori:
            assoluto = fuori[k] + (273.0 if k == "t_scarico" else 0.0)
            fuori[k] += (t_aria - T_RIF) * f * assoluto + (t_acqua - T_RIF) * F_ACQUA[k] * assoluto
    if "t_prima_turbina" in fuori:  # stessa correzione dei gas dopo le valvole
        assoluto = fuori["t_prima_turbina"] + 273.0
        fuori["t_prima_turbina"] += (t_aria - T_RIF) * F_ARIA["t_scarico"] * assoluto + (t_acqua - T_RIF) * F_ACQUA["t_scarico"] * assoluto
    if "t_dopo_turbina" in fuori:
        fuori["t_dopo_turbina"] -= _scarto_dopo_turbina(t_aria, t_acqua, p_amb)
    if "sfoc" in fuori:
        fuori["sfoc"] = fuori["sfoc"] * pci / PCI_RIF / fattore_sfoc(t_aria, t_acqua, p_amb)
    if "giri_turbo" in fuori:
        fuori["giri_turbo"] *= (298.0 / (273.0 + t_aria)) ** 0.5
    return fuori


def da_iso(iso: dict, ambiente: dict) -> dict:
    """L'inverso, per il motore simulato: che cosa leggerebbero gli strumenti in quell'ambiente."""
    t_aria, t_acqua, p_amb, pci = _ambiente(ambiente)
    letto = dict(iso)
    for k, f in {**F_ARIA, "t_prima_turbina": F_ARIA["t_scarico"]}.items():
        if k in letto:
            z = 273.0 if k.startswith("t_") else 0.0
            fa = F_ACQUA["t_scarico" if k.startswith("t_") else k]
            letto[k] = (letto[k] + z) / (1 + (t_aria - T_RIF) * f + (t_acqua - T_RIF) * fa) - z
    if "t_dopo_turbina" in letto:
        letto["t_dopo_turbina"] += _scarto_dopo_turbina(t_aria, t_acqua, p_amb)
    if "sfoc" in letto:
        letto["sfoc"] = letto["sfoc"] * PCI_RIF / pci * fattore_sfoc(t_aria, t_acqua, p_amb)
    if "giri_turbo" in letto:
        letto["giri_turbo"] /= (298.0 / (273.0 + t_aria)) ** 0.5
    return {**letto, **{k: ambiente[k] for k in ("t_aria", "t_acqua", "p_ambiente", "pci") if ambiente.get(k) is not None}}
