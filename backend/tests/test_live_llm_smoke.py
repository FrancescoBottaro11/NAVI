"""Opt-in only: talks to the real model set in the environment and costs money. Never runs by default."""

import os

import pytest

from app import models
from app.agent.chats import create, send_message

pytestmark = pytest.mark.skipif(os.getenv("RUN_LIVE_LLM_TESTS") != "1", reason="Opt-in live LLM smoke test")

PROMPTS = ["How is the fleet?", "Can we trust the data of Ponente?", "What if I raise Pmax by 4 bar on Scirocco?", "Optimise Scirocco and prepare the adjustment, but do not confirm it."]


@pytest.mark.parametrize("prompt", PROMPTS)
def test_live(db, prompt):
    r = send_message(db, "utente_locale", create(db, "utente_locale")["id"], prompt)
    assert r["text"]
    assert not db.get(models.Vessel, "scirocco").engine.adjustments
