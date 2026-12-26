"""The checks on what a hosted model writes."""

import json

import pytest

from app.agent import loop, response

MATERIAL = [json.dumps({"usd_day": 1046, "usd_year": 277_190, "sfoc": 167.52, "load": 0.70, "bar": 6.5, "t": 40.2, "t_exh": 350, "power": 15000, "rpm": 90, "share": 14.4, "usd": 108_000, "day_t": 1.3})]


def found(text):
    return response.unread_numbers(text, MATERIAL)


@pytest.mark.parametrize("text", [
    "It costs $1,050 a day.", "About $277k a year.", "That is €1,046 a day.", "USD 1,050 a day.", "1,050 dollars a day.", "108k USD in total.", "SFOC is 167.5 g/kWh.",
    "Raise Pmax by 6.5 bar.", "Exhaust at 350 °C.", "At 15,000 kW and 90 rpm.", "It burns 40.2 t/day.", "A share of 14.4%.", "The load is 70%.",
    "About $31,380 a month.", "Roughly $381,790 a year.", "Reference conditions are 25 °C and 1000 mbar, fuel 42,700 kJ/kg.", "The Tier II limit is 14.4 g/kWh, Tier III 3.4 g/kWh.",
    "Keep cylinders within 3 bar and the turbocharger under 97%.", "Each bar is worth 0.25 g/kWh.",
])
def test_grounded_or_published_numbers_pass(text):
    assert found(text) == []


@pytest.mark.parametrize("text", [
    "It burns 185 g/kWh.", "You lose $9,000/day.", "That is €90,500.", "USD 1,900 a day.", "Raise Pmax by 12 bar.", "Exhaust at 420 °C.", "About 5,000 dollars.", "$2.5M a year.",
])
def test_invented_numbers_are_caught(text):
    assert found(text)


@pytest.mark.parametrize("text", ["I have created the intervention.", "I've applied the adjustment.", "We have scheduled the job.", "Done.", "All set, see you.", "OK, done."])
def test_false_claims(text):
    assert response.claims_without_doing(text, actions_in_turn=False, writes_succeeded=False)
    assert not response.claims_without_doing(text, actions_in_turn=True, writes_succeeded=False)


@pytest.mark.parametrize("text", ["I can create the intervention if you like.", "The job was scheduled by the Chief Engineer.", "Have you applied it?"])
def test_not_claims(text):
    assert not response.claims_without_doing(text, actions_in_turn=False, writes_succeeded=False)


def test_repeated_and_avoidable_questions():
    history = [{"role": "navi", "text": "Which vessel?"}, {"role": "user", "text": "Libeccio"}]
    assert response.repeated_question("Which vessel?", history) and not response.repeated_question("Which load?", history)
    assert response.avoidable_question("Which vessel do you mean?", 0) and not response.avoidable_question("Which vessel do you mean?", 1)


def test_round_limit():
    assert loop.MAX_ROUNDS == 8
