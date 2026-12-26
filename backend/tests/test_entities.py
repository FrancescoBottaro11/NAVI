"""Dates, loads, prices, cylinders and levers said in words."""

from datetime import date

import pytest

from app.brain import entities as e
from app.brain.intents import recognise, split
from app.brain.text import normalize, similar, stem

TODAY = date(2026, 12, 23)  # a Wednesday


@pytest.mark.parametrize("phrase,expected", [
    ("by tomorrow", date(2026, 12, 24)), ("the day after tomorrow", date(2026, 12, 25)), ("on Monday", date(2026, 12, 28)), ("by Friday", date(2026, 12, 25)),
    ("January 10", date(2027, 1, 10)), ("by 28 December", date(2026, 12, 28)), ("March 15", date(2027, 3, 15)), ("15th of March", date(2027, 3, 15)),
    ("in two weeks", date(2027, 1, 6)), ("in 2 weeks", date(2027, 1, 6)), ("in 3 days", date(2026, 12, 26)), ("by end of month", date(2026, 12, 31)),
    ("by March", date(2027, 3, 31)), ("10/01", date(2027, 1, 10)), ("on 5/2/2027", date(2027, 2, 5)), ("next week", date(2027, 1, 1)),
    ("in a month", date(2027, 1, 23)), ("Wednesday", date(2026, 12, 30)), ("how much does Libeccio waste", None), ("SFOC 171.4 bar", None),
    ("2027-02-03", date(2027, 2, 3)), ("by the end of the year", date(2026, 12, 31)), ("you may go", None),
])
def test_dates(phrase, expected):
    assert e.due_date(phrase, TODAY) == expected


@pytest.mark.parametrize("phrase,expected", [
    ("at 75%", 0.75), ("at 50 percent", 0.5), ("at half load", 0.5), ("at full load", 1.0), ("three-quarters load", 0.75), ("at load 85", 0.85),
    ("how much is 1% more", None), ("75% load", 0.75), ("60% MCR", 0.6), ("price at 650 dollars", None), ("a load of 60", 0.6),
])
def test_load(phrase, expected):
    assert e.load(phrase) == expected


@pytest.mark.parametrize("phrase,expected", [
    ("set the VLSFO to 650 dollars", 650), ("VLSFO is $700", 700), ("gas oil costs 1,050 $", 1050), ("$ 720.50", 720.5), ("EU CO2 at 85 EUR", 85),
    ("set MGO to 950", 950), ("the price is 600", 600), ("at 75%", None), ("in 20 days", None),
])
def test_price(phrase, expected):
    assert e.price(phrase) == expected


@pytest.mark.parametrize("phrase,expected", [
    ("cylinder 4", 4), ("cyl #4", 4), ("cyl. 6", 6), ("the fourth cylinder", 4), ("4th cylinder", 4), ("cylinder number 2", 2), ("cylinder three", 3), ("all cylinders", None),
])
def test_cylinder(phrase, expected):
    assert e.cylinder(phrase) == expected


@pytest.mark.parametrize("phrase,expected", [
    ("how is the exhaust temperature", "t_exh"), ("the peak pressure is low", "pmax"), ("show me the consumption", "sfoc"),
    ("the compression pressure", "pcomp"), ("how is the hull", "slip"), ("trend of Pmax", "pmax"), ("hello", None),
])
def test_quantity(phrase, expected):
    assert e.quantity(phrase) == expected


@pytest.mark.parametrize("phrase,intent", [
    ("raise Pmax by 3 bar", "simulate"), ("advance injection by 0.5 deg", "simulate"), ("open the exhaust valve 0.5 deg earlier", "simulate"),
    ("Can I trust Ponente's data?", "data_trust"), ("is the torque meter right?", "data_trust"), ("what is SFOC?", "glossary"),
])
def test_intents(phrase, intent):
    assert recognise(phrase, [{"id": "ponente", "name": "Ponente"}]).name == intent


def test_others():
    assert e.fuel("how much is the gas oil") == "MGO"
    assert e.priority("it is urgent") == "high" and e.priority("not urgent") == "low"
    assert e.location("do it at the next dry dock") == "dry_dock" and e.location("at the next port call") == "in_port"
    assert e.months_back("over the last six months") == 6
    assert e.months_back("over the last year") == 12
    assert e.number("1,250") == 1250 and e.number("171,4") == 171.4 and e.number("171.4") == 171.4
    assert len(split("schedule hull cleaning on Grecale by March and draft a message to the ship")) == 2
    assert len(split("compare Libeccio and Scirocco")) == 1


def test_text():
    assert normalize("Why is Aurora’s CONSUMPTION 171.4 g/kWh?") == "why is aurora consumption 171.4 g/kwh"
    assert stem("injectors") == stem("injector")
    assert stem("cleaning") == stem("cleaned") == stem("clean")
    assert similar("libecio", "libeccio") and similar("sciroco", "scirocco") and similar("maestrle", "maestrale")
    assert not similar("libro", "libeccio") and not similar("ostia", "ostro")
