"""The chat from start to finish, with the local brain: every test goes through the real loop, ledger and database."""

import pytest

from app import models
from app.agent import chats


def kinds(r):
    return [s["type"] for s in r["cards"]]


def states(r):
    return [(a["kind"], a["status"]) for a in r["actions"]]


@pytest.mark.parametrize("question, card, word", [
    ("How is the fleet?", "ranking", "Grecale"),
    ("why is libecio burning so much?", "diagnosis", "cooler"),
    ("what problems are there?", "diagnosis", "open problems"),
    ("which is the most serious problem?", "diagnosis", "Grecale"),
    ("how is Levante", "vessel", "good order"),
    ("show me the cylinders of Maestrale", "cylinders", "cylinder 4"),
    ("trend of Tramontana consumption over the last 6 months", "trend", "rose"),
    ("compare Libeccio and Scirocco", "comparison", "Libeccio"),
    ("what is the difference between Sciroco and Ostro?", "comparison", "Scirocco"),
    ("at which load is it best to sail with Libeccio?", "curve", "% load"),
    ("optimize Scirocco", "optimization", "Shall I apply it?"),
    ("what if I raise Pmax by 3 bar on Scirocco?", "simulation", "g/kWh less"),
    ("how much are we wasting?", "savings", "a day"),
    ("what should I look at today?", "today", "Grecale"),
    ("how much does fuel cost?", "prices", "VLSFO"),
    ("what is a turbocharger?", None, "turbine"),
    ("open the interventions page", "navigate", "Interventions"),
    ("what is the weather in Genoa?", None, "not my job"),
    ("CII rating of Libeccio", None, "**E**"),
    ("Can I trust Ponente's data?", "diagnosis", "torque meter"),
])
def test_questions(talk, question, card, word):
    r = talk(question)
    assert word.lower() in r["text"].lower(), r["text"]
    assert (kinds(r) == [card]) if card else not kinds(r)


@pytest.mark.parametrize("question", ["Can I trust Ponente's data?", "Is the Ponente measurement reliable?", "Show me the measurements of Ponente", "What is Ponente's consumption?"])
def test_unreliable_measurement_is_announced_first(talk, question):
    r = talk(question)
    assert r["text"].startswith("**Warning: do not trust this measurement of Ponente.**"), r["text"]
    assert "torque meter" in r["text"].lower() and "draft a message" in r["text"] and not r["actions"]


def test_from_problem_to_saving_and_back(talk, db):
    talk("why is Libeccio burning so much?")
    assert states(talk("yes")) == [("create_intervention", "executed")]
    assert states(talk("by the end of the month")) == [("update_intervention", "executed")]
    i = db.query(models.Intervention).filter(models.Intervention.status != "done").one()
    assert i.due_date is not None
    r = talk("we cleaned the air cooler on Libeccio")
    assert "confirms the saving" in r["text"], r["text"]
    assert db.query(models.Saving).filter_by(vessel_id="libeccio").count() == 1
    assert states(talk("undo")) == [("update_intervention", "undone")]
    assert db.query(models.Saving).filter_by(vessel_id="libeccio").count() == 0
    assert db.query(models.Diagnosis).filter_by(vessel_id="libeccio").one().status != "resolved"


def test_a_setting_asks_for_confirmation(talk, db):
    talk("optimize Scirocco")
    r = talk("yes")
    assert states(r) == [("apply_adjustment", "pending")]
    assert not db.get(models.Vessel, "scirocco").engine.adjustments
    assert states(talk("go ahead")) == [("apply_adjustment", "confirmed")]
    db.expire_all()
    assert db.get(models.Vessel, "scirocco").engine.adjustments
    assert "Tramontana" in talk("and Tramontana?")["text"]
    assert "at 50% load" in talk("and at 50%?")["text"]


def test_a_no_does_nothing(talk, db):
    talk("delete the vessel Ostro")
    assert states(talk("no")) == [("delete_vessel", "rejected")]
    assert db.get(models.Vessel, "ostro") is not None


def test_delete_a_vessel(talk, db):
    talk("delete the vessel Ostro")
    talk("yes")
    assert db.get(models.Vessel, "ostro") is None and db.query(models.Measurement).filter_by(vessel_id="ostro").count() == 0


def test_doubtful_measurement_is_not_optimised(talk):
    r = talk("optimize Ponente")
    assert "not reliable" in r["text"] and not r["actions"] and not r["cards"]


def test_beyond_limits_it_says_so(talk):
    assert "Do not do it" in talk("what if I raise Pmax by 12 bar on Tramontana?")["text"]


def test_two_requests_together(talk):
    r = talk("schedule hull cleaning on Grecale by March and draft a message to the ship")
    assert states(r) == [("create_intervention", "executed"), ("draft_message", "executed")]


def test_dictated_measurement_with_few_values(talk, db):
    talk("add a measurement for Ostro")
    talk("load 70%, consumption 172, peak pressure 150, compression 128")
    q = db.query(models.Diagnosis).filter_by(vessel_id="ostro", status="open")
    before = {d.id for d in q}
    r = talk("yes")
    assert states(r) == [("add_measurement", "confirmed")]
    db.expire_all()
    now = {d.id: d.fault for d in q}
    assert before <= set(now), "a problem that was not measured does not close by itself"
    assert "low_cooling_water" not in now.values(), "without the cooler data it is not blamed"


def test_price_vessel_memories(talk, db):
    assert "700" in talk("set the VLSFO price to 700")["text"]
    assert states(talk("undo")) == [("set_price", "undone")]
    talk("my name is Henry")
    assert "Henry" in talk("hello")["text"]
    talk("add the vessel Bora")
    assert states(talk("12000")) == [("create_vessel", "pending")]
    talk("yes")
    assert "no measurement" in talk("how is Bora?")["text"]


def test_same_key_one_answer(talk, db):
    a = talk("create the fleet report", key="k1")
    b = talk("create the fleet report", key="k1")
    assert a["id"] == b["id"] and db.query(models.Report).count() == 1


def test_page_context(talk):
    from app.agent.context import PageContext

    r = talk("why does it burn so much?", context=PageContext(page="vessel", vessel_id="libeccio"))
    assert "Libeccio" in r["text"] and "cooler" in r["text"]


def test_every_suggestion_understood(db):
    """The buttons under the answers are messages: none may end in "I am not sure what you need"."""
    seen, queue = set(), [(None, x) for x in ["How is the fleet?", "What problems does Libeccio have?", "Optimize Tramontana", "Which interventions are there?", "How is Ponente?",
                                              "How much are we wasting?", "Show me the cylinders of Ostro", "What is SFOC?"]]
    while queue and len(seen) < 70:
        before, t = queue.pop(0)
        if t in seen or t in ("Yes", "No", "Undo", "By the end of the month"):  # these answer a precise question, tested above
            continue
        seen.add(t)
        chat = chats.create(db, "utente_locale")["id"]
        chats.send_message(db, "utente_locale", chat, before or "how is Libeccio?")
        r = chats.send_message(db, "utente_locale", chat, t)
        assert "I am not sure what you need" not in r["text"] and "I cannot explain that one" not in r["text"], (before, t, r["text"])
        queue += [(t, s) for s in r["followups"]]
    assert len(seen) > 30, len(seen)
