"""Canonical enum values. One source for the backend, the schemas, the migration and the tests."""

from __future__ import annotations

ACTION_STATES = (
    "pending", "running", "executed", "confirmed", "undone", "rejected", "expired", "superseded", "error",
    # a write the server refused or that failed: it never became an action
    "not_executed",
)
RESULT_CODES = ("ok", "changed", "not_found", "duplicate", "unavailable", "invalid", "missing_data", "error", "expired", "superseded")
DECIDED_BY = ("button", "text", "system")

DIAGNOSIS_STATES = ("open", "in_progress", "resolved", "dismissed")
INTERVENTION_STATES = ("todo", "in_progress", "done")
PRIORITIES = ("high", "medium", "low")
LOCATIONS = ("at_sea", "in_port", "dry_dock")
CONTROL_TYPES = ("electronic", "camshaft")
FUELS = ("VLSFO", "HSFO", "MGO", "LNG")
VESSEL_TYPES = ("container_ship", "bulk_carrier", "oil_tanker", "chemical_tanker", "gas_carrier", "lng_carrier", "other")

# How the values are written for people
LOCATION_TEXT = {"at_sea": "at sea", "in_port": "in port", "dry_dock": "in dry dock"}
STATE_TEXT = {"todo": "to do", "in_progress": "in progress", "done": "done", "open": "open", "resolved": "resolved", "dismissed": "dismissed"}
VESSEL_TYPE_TEXT = {
    "lng_carrier": "LNG carrier",
    "container_ship": "container ship", "bulk_carrier": "bulk carrier", "oil_tanker": "oil tanker",
    "chemical_tanker": "chemical tanker", "gas_carrier": "gas carrier", "other": "other",
}
