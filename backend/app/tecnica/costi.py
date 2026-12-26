"""Dai grammi ai soldi: quanto costa davvero ogni g/kWh in più, compresa la CO₂ europea."""

from __future__ import annotations

# t di CO2 per t di carburante (IMO, MEPC.364(79)) e CO2 equivalente per il mercato europeo (metano e protossido compresi, dal 2026)
CO2 = {"HSFO": 3.114, "VLSFO": 3.151, "MGO": 3.206, "GNL": 2.750}
CO2E_UE = {"HSFO": 3.1631, "VLSFO": 3.2001, "MGO": 3.2551, "GNL": 3.2079}
# FuelEU Maritime: costo per t comprando l'avanzo di altre navi (il caso normale), $/t
FUELEU = {"HSFO": 8.0, "VLSFO": 6.9, "MGO": 5.0, "GNL": -26.0}
PCI = {"HSFO": 40_400, "VLSFO": 41_700, "MGO": 42_700, "GNL": 48_000}

# Prezzi del 24 dicembre 2026 (Ship & Bunker, Rotterdam); GNL Rotterdam del 18 dicembre (Engine)
PREDEFINITI: dict[str, float | str] = {
    "prezzo_vlsfo": 641.5, "prezzo_hsfo": 562.5, "prezzo_mgo": 987.5, "prezzo_gnl": 1279.0,
    "co2_ue_eur": 89.75, "cambio_eur_usd": 1.0695, "data_prezzi": "2026-12-24",
}


def costo_tonnellata(carburante: str, quota_ue: float, imp: dict) -> float:
    """$/t tutto compreso: carburante, più la CO₂ per la parte di viaggi che la paga."""
    prezzo = float(imp[f"prezzo_{carburante.lower()}"])
    return prezzo + quota_ue * (CO2E_UE[carburante] * float(imp["co2_ue_eur"]) * float(imp["cambio_eur_usd"]) + FUELEU[carburante])


def tonnellate_giorno(g_kwh: float, potenza_kw: float, ore: float = 24.0) -> float:
    return g_kwh * potenza_kw * ore / 1e6


def g_kwh_reali(g_iso: float, carburante: str) -> float:
    """I grammi ISO valgono per un carburante da 42.700 kJ/kg: con uno meno ricco se ne bruciano di più."""
    return g_iso * 42_700 / PCI[carburante]


def spesa(g_iso: float, potenza_kw: float, carburante: str, quota_ue: float, giorni_mare: int, imp: dict) -> dict:
    t = tonnellate_giorno(g_kwh_reali(g_iso, carburante), potenza_kw)
    usd_t = costo_tonnellata(carburante, quota_ue, imp)
    return {"t_giorno": t, "usd_giorno": t * usd_t, "usd_anno": t * usd_t * giorni_mare, "t_anno": t * giorni_mare, "co2_t_anno": t * giorni_mare * CO2[carburante]}


# --------------------------------------------------------------------------------------------- CII: il voto IMO da A a E

RIDUZIONE = {2023: 5, 2024: 7, 2025: 9, 2026: 11, 2027: 13.625, 2028: 16.25, 2029: 18.875, 2030: 21.5}
# tipo: (a, c, limiti A-B-C-D); capacità in tonnellate di portata lorda
LINEE = {
    "rinfusiera": (4745, 0.622, (0.86, 0.94, 1.06, 1.18)),
    "petroliera": (5247, 0.610, (0.82, 0.93, 1.08, 1.28)),
    "chimichiera": (5247, 0.610, (0.82, 0.93, 1.08, 1.28)),
    "portacontainer": (1984, 0.489, (0.83, 0.94, 1.07, 1.19)),
    "gasiera": (8104, 0.639, (0.85, 0.95, 1.06, 1.25)),
}


def cii(tipo: str, dwt: int, carburante: str, consumo_t: float, miglia: float, anno: int) -> dict | None:
    if tipo not in LINEE or not dwt or miglia <= 0:
        return None
    a, c, limiti = LINEE[tipo]
    richiesto = a * dwt**-c * (1 - RIDUZIONE.get(anno, 21.5) / 100)
    ottenuto = consumo_t * 1e6 * CO2[carburante] / (dwt * miglia)
    r = ottenuto / richiesto
    voto = next((v for v, lim in zip("ABCD", limiti) if r <= lim), "E")
    return {"voto": voto, "ottenuto": round(ottenuto, 3), "richiesto": round(richiesto, 3), "rapporto": round(r, 3)}
