"""From grams to money: what every extra g/kWh really costs, European CO2 included."""

from __future__ import annotations

# t of CO2 per t of fuel (IMO, MEPC.364(79)) and CO2 equivalent for the European market (methane and N2O included, from 2026)
CO2 = {"HSFO": 3.114, "VLSFO": 3.151, "MGO": 3.206, "LNG": 2.750}
CO2E_EU = {"HSFO": 3.1631, "VLSFO": 3.2001, "MGO": 3.2551, "LNG": 3.2079}
# FuelEU Maritime: cost per t when buying other ships' surplus (the normal case), $/t
FUELEU = {"HSFO": 8.0, "VLSFO": 6.9, "MGO": 5.0, "LNG": -26.0}
LCV = {"HSFO": 40_400, "VLSFO": 41_700, "MGO": 42_700, "LNG": 48_000}

# Prices of 24 December 2026 (Ship & Bunker, Rotterdam); LNG Rotterdam of 18 December (Engine)
DEFAULTS: dict[str, float | str] = {
    "price_vlsfo": 641.5, "price_hsfo": 562.5, "price_mgo": 987.5, "price_lng": 1279.0,
    "eu_co2_eur": 89.75, "eur_usd_rate": 1.0695, "price_date": "2026-12-24",
}


def cost_per_tonne(fuel: str, eu_share: float, prices: dict) -> float:
    """$/t all included: fuel, plus CO2 for the share of voyages that pays it."""
    price = float(prices[f"price_{fuel.lower()}"])
    return price + eu_share * (CO2E_EU[fuel] * float(prices["eu_co2_eur"]) * float(prices["eur_usd_rate"]) + FUELEU[fuel])


def tonnes_per_day(g_kwh: float, power_kw: float, hours: float = 24.0) -> float:
    return g_kwh * power_kw * hours / 1e6


def actual_g_kwh(g_iso: float, fuel: str) -> float:
    """ISO grams apply to a 42,700 kJ/kg fuel: with a leaner one you burn more."""
    return g_iso * 42_700 / LCV[fuel]


def waste_cost(g_iso: float, power_kw: float, fuel: str, eu_share: float, sea_days: int, prices: dict) -> dict:
    t = tonnes_per_day(actual_g_kwh(g_iso, fuel), power_kw)
    usd_t = cost_per_tonne(fuel, eu_share, prices)
    return {"t_day": t, "usd_day": t * usd_t, "usd_year": t * usd_t * sea_days, "t_year": t * sea_days, "co2_t_year": t * sea_days * CO2[fuel]}


# ------------------------------------------------------------------------------------------------ CII: the IMO rating A to E

REDUCTION = {2023: 5, 2024: 7, 2025: 9, 2026: 11, 2027: 13.625, 2028: 16.25, 2029: 18.875, 2030: 21.5}
# type: (a, c, A-B-C-D boundaries); capacity in deadweight tonnes
LINES = {
    "bulk_carrier": (4745, 0.622, (0.86, 0.94, 1.06, 1.18)),
    "oil_tanker": (5247, 0.610, (0.82, 0.93, 1.08, 1.28)),
    "chemical_tanker": (5247, 0.610, (0.82, 0.93, 1.08, 1.28)),
    "container_ship": (1984, 0.489, (0.83, 0.94, 1.07, 1.19)),
    "gas_carrier": (8104, 0.639, (0.85, 0.95, 1.06, 1.25)),
}


def cii(vessel_type: str, dwt: int, fuel: str, consumption_t: float, miles: float, year: int) -> dict | None:
    if vessel_type not in LINES or not dwt or miles <= 0:
        return None
    a, c, boundaries = LINES[vessel_type]
    required = a * dwt**-c * (1 - REDUCTION.get(year, 21.5) / 100)
    attained = consumption_t * 1e6 * CO2[fuel] / (dwt * miles)
    r = attained / required
    rating = next((v for v, lim in zip("ABCD", boundaries) if r <= lim), "E")
    return {"rating": rating, "attained": round(attained, 3), "required": round(required, 3), "ratio": round(r, 3)}
