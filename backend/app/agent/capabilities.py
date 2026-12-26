"""What NAVI can and cannot do, told to the model (as in `toof_capacita`)."""

CANNOT = [
    "control an engine or change anything on board: it prepares instructions, the Chief Engineer decides",
    "send e-mails or messages: it only drafts them",
    "read live data from vessels: it works on imported measurements",
    "know the weather, traffic or news",
]


def for_model(definitions: list[dict], name: str) -> dict:
    from app.agent.action_types import CONFIRM, TYPES

    return {
        "model": name, "tools": [d["name"] for d in definitions], "cannot": CANNOT,
        "need_confirmation": [k for k, t in TYPES.items() if t.policy == CONFIRM], "can_be_undone": [k for k, t in TYPES.items() if t.policy != CONFIRM],
    }
