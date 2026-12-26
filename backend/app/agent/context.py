"""The page open while writing to NAVI (as in `toof_contesto`). The interface sends only ids; the server checks them and derives
the description. It is a hint for understanding "this vessel", never a source."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models

PAGES = {
    "chat": "Chat", "fleet": "Fleet", "vessel": "Vessel", "problems": "Problems", "optimize": "Optimize", "interventions": "Interventions",
    "data": "Data", "reports": "Reports", "settings": "Settings",
}


class PageContext(BaseModel):
    page: str = Field(max_length=32)
    vessel_id: str | None = Field(default=None, max_length=64)
    # What is selected on the page: a cylinder, a diagnosis, an intervention…
    object_type: str | None = Field(default=None, max_length=32)
    object_id: str | None = Field(default=None, max_length=64)


@dataclass
class ValidContext:
    page: str
    label: str
    vessel: models.Vessel | None = None
    selected: dict | None = None

    def for_model(self) -> dict:
        return {
            "page": self.page, "description": self.label,
            "vessel": {"id": self.vessel.id, "name": self.vessel.name} if self.vessel else None, "selected": self.selected,
            "note": "This is what the person has in front of them. “This vessel”, “here”, “this problem” refer to it.",
        }


def validate(db: Session, context: PageContext | None) -> ValidContext | None:
    if context is None or context.page not in PAGES or context.page == "chat":
        return None
    vessel = db.get(models.Vessel, context.vessel_id) if context.vessel_id else None
    selected = None
    if context.object_type == "diagnosis" and context.object_id:
        d = db.get(models.Diagnosis, context.object_id)
        if d is not None:
            vessel = vessel or db.get(models.Vessel, d.vessel_id)
            selected = {"type": "diagnosis", "id": d.id, "fault": d.fault, "cylinder": d.cylinder}
    elif context.object_type == "intervention" and context.object_id:
        i = db.get(models.Intervention, context.object_id)
        if i is not None:
            vessel = vessel or db.get(models.Vessel, i.vessel_id)
            selected = {"type": "intervention", "id": i.id, "title": i.title}
    elif context.object_type == "cylinder" and context.object_id and context.object_id.isdigit():
        selected = {"type": "cylinder", "id": context.object_id}
    label = PAGES[context.page]
    if vessel is not None:
        label = vessel.name if context.page == "vessel" else f"{label} · {vessel.name}"
    if selected and selected["type"] == "cylinder":
        label += f" · cylinder {selected['id']}"
    return ValidContext(context.page, label, vessel, selected)
