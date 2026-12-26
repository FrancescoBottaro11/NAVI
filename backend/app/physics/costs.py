"""From grams to money: what every extra g/kWh really costs, European CO2 included."""

from __future__ import annotations

from app import clock

# t of CO2 per t of fuel (IMO, MEPC.364(79))
CO2 = {"HSFO": 3.114, "VLSFO": 3.151, "MGO": 3.206, "LNG": 2.750}
LCV = {"HSFO": 40_400, "VLSFO": 41_700, "MGO": 42_700, "LNG": 48_000}

# Methane that leaves the engine unburned, share of the fuel mass (EU MRV, by engine cycle)
METHANE_SLIP = {"diesel_2s": 0.002, "otto_2s": 0.017, "otto_4s": 0.031}
GWP_CH4, GWP_N2O = 28, 265  # AR5, 100 years
CH4_OIL, N2O_OIL, N2O_LNG = 0.00005, 0.00018, 0.00011  # t per t of fuel

# FuelEU Maritime: well-to-wake intensity of each fuel and the limit, gCO2e/MJ
FUELEU_INTENSITY = {"HSFO": 91.70, "VLSFO": 92.99, "MGO": 92.70, "diesel_2s": 76.40, "otto_2s": 82.40, "otto_4s": 82.40}
FUELEU_BASELINE = 91.16
FUELEU_REDUCTION = {2025: 2.0, 2030: 6.0}

# Prices of 24 December 2026 (Ship & Bunker, Rotterdam); LNG Rotterdam of 18 December (Engine)
DEFAULTS: dict[str, float | str] = {
    "price_vlsfo": 641.5, "price_hsfo": 562.5, "price_mgo": 987.5, "price_lng": 1279.0,
    "eu_co2_eur": 89.75, "eur_usd_rate": 1.0695, "price_date": "2026-12-24",
    "fueleu_surplus_eur_tco2e": 100.0,  # market estimate for pooled compliance surplus, editable
}


def lng_cycle_of(engine) -> str:
    """Which gas combustion the engine uses. Declared in the engine data; MAN "GI" engines are diesel cycle."""
    declared = (getattr(engine, "limits", None) or {}).get("lng_cycle")
    if declared in METHANE_SLIP:
        return declared
    return "diesel_2s" if "-gi" in (getattr(engine, "model", "") or "").lower() else "otto_2s"


def co2e_per_tonne(fuel: str, lng_cycle: str | None = None) -> float:
    """t of CO2 equivalent per t of fuel, as the EU ETS counts it from 2026 (methane and N2O included)."""
    if fuel != "LNG":
        return CO2[fuel] + CH4_OIL * GWP_CH4 + N2O_OIL * GWP_N2O
    slip = METHANE_SLIP[lng_cycle or "otto_2s"]
    return (1 - slip) * (CO2["LNG"] + N2O_LNG * GWP_N2O) + slip * GWP_CH4


def fueleu_usd_per_tonne(fuel: str, prices: dict, year: int, lng_cycle: str | None = None) -> float:
    """Cost (or credit, if negative) of the distance from the FuelEU limit, priced at the surplus market estimate."""
    if year < 2025:
        return 0.0
    reduction = max(v for y, v in FUELEU_REDUCTION.items() if y <= year)
    intensity = FUELEU_INTENSITY[(lng_cycle or "otto_2s") if fuel == "LNG" else fuel]
    t_co2e = (intensity - FUELEU_BASELINE * (1 - reduction / 100)) * LCV[fuel] / 1e6  # MJ per t of fuel = LCV in kJ/kg
    return t_co2e * float(prices["fueleu_surplus_eur_tco2e"]) * float(prices["eur_usd_rate"])


def cost_per_tonne(fuel: str, eu_share: float, prices: dict, *, year: int | None = None, lng_cycle: str | None = None) -> float:
    """$/t all included: fuel, plus CO2 and FuelEU for the share of voyages that pays them."""
    price = float(prices[f"price_{fuel.lower()}"])
    ets = co2e_per_tonne(fuel, lng_cycle) * float(prices["eu_co2_eur"]) * float(prices["eur_usd_rate"])
    return price + eu_share * (ets + fueleu_usd_per_tonne(fuel, prices, year or clock.today().year, lng_cycle))


COST_Z = 1.64  # a 90% range


def tonnes_per_day(g_kwh: float, power_kw: float, hours: float = 24.0) -> float:
    return g_kwh * power_kw * hours / 1e6


def actual_g_kwh(g_iso: float, fuel: str) -> float:
    """ISO grams apply to a 42,700 kJ/kg fuel: with a leaner one you burn more."""
    return g_iso * 42_700 / LCV[fuel]


def waste_cost(g_iso: float, power_kw: float, fuel: str, eu_share: float, sea_days: int, prices: dict, lng_cycle: str | None = None) -> dict:
    t = tonnes_per_day(actual_g_kwh(g_iso, fuel), power_kw)
    usd_t = cost_per_tonne(fuel, eu_share, prices, lng_cycle=lng_cycle)
    return {"t_day": t, "usd_day": t * usd_t, "usd_year": t * usd_t * sea_days, "t_year": t * sea_days, "co2_t_year": t * sea_days * CO2[fuel]}


# ------------------------------------------------------------------------------------------------ CII: the IMO rating A to E

# Reduction factors, MEPC.400(83)
REDUCTION = {2023: 5, 2024: 7, 2025: 9, 2026: 11, 2027: 13.625, 2028: 16.25, 2029: 18.875, 2030: 21.5}
# Reference lines and rating boundaries, MEPC.353(78) and MEPC.354(78): (a, c, A-B-C-D boundaries)
TANKER = (5247, 0.610, (0.82, 0.93, 1.08, 1.28))
CII_TYPES = ("bulk_carrier", "oil_tanker", "chemical_tanker", "container_ship", "gas_carrier", "lng_carrier")
AUX_FUEL_PCT = 8.0  # assumed auxiliary engines and boilers, on top of the main engine


def reference_line(vessel_type: str, dwt: int) -> tuple[float, float, float, tuple] | None:
    """(a, c, capacity used for the reference line, boundaries)."""
    if vessel_type == "bulk_carrier":
        return 4745, 0.622, min(dwt, 279_000), (0.86, 0.94, 1.06, 1.18)
    if vessel_type in ("oil_tanker", "chemical_tanker"):
        return TANKER[0], TANKER[1], dwt, TANKER[2]
    if vessel_type == "container_ship":
        return 1984, 0.489, dwt, (0.83, 0.94, 1.07, 1.19)
    if vessel_type == "gas_carrier":
        return (1.4405e11, 2.071, dwt, (0.81, 0.91, 1.12, 1.44)) if dwt >= 65_000 else (8104, 0.639, dwt, (0.85, 0.95, 1.06, 1.25))
    if vessel_type == "lng_carrier":
        if dwt >= 100_000:
            return 9.827, 0.0, dwt, (0.89, 0.98, 1.06, 1.13)
        return 1.4479e14, 2.673, max(dwt, 65_000), (0.78, 0.92, 1.10, 1.37)
    return None


def cii(vessel_type: str, dwt: int, fuel: str, consumption_t: float, miles: float, year: int) -> dict | None:
    line = reference_line(vessel_type, dwt) if dwt else None
    if line is None or miles <= 0:
        return None
    a, c, capacity, boundaries = line
    required = a * capacity**-c * (1 - REDUCTION.get(year, 21.5) / 100)
    attained = consumption_t * 1e6 * CO2[fuel] / (dwt * miles)
    r = attained / required
    rating = next((v for v, lim in zip("ABCD", boundaries) if r <= lim), "E")
    return {"rating": rating, "attained": round(attained, 3), "required": round(required, 3), "ratio": round(r, 3)}
