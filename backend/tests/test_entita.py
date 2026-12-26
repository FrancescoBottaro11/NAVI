"""Date, carichi, prezzi e cilindri detti a parole."""

from datetime import date

import pytest

from app.cervello import entita as e
from app.cervello.testo import normalizza, radice, somiglia

OGGI = date(2026, 12, 23)  # mercoledì


@pytest.mark.parametrize("frase,atteso", [
    ("entro domani", date(2026, 12, 24)), ("dopodomani", date(2026, 12, 25)), ("per lunedì", date(2026, 12, 28)),
    ("il 10 gennaio", date(2027, 1, 10)), ("entro il 28 dicembre", date(2026, 12, 28)), ("tra due settimane", date(2027, 1, 6)),
    ("fra 3 giorni", date(2026, 12, 26)), ("entro fine mese", date(2026, 12, 31)), ("a marzo", date(2027, 3, 31)), ("10/01", date(2027, 1, 10)),
    ("il 5/2/2027", date(2027, 2, 5)), ("la settimana prossima", date(2027, 1, 1)), ("tra un mese", date(2027, 1, 23)),
    ("mercoledì", date(2026, 12, 30)), ("quanto spreca la Libeccio", None), ("SFOC 171.4 bar", None), ("2027-02-03", date(2027, 2, 3)),
    ("il primo febbraio", date(2027, 2, 1)), ("entro la fine dell'anno", date(2026, 12, 31)),
])
def test_date(frase, atteso):
    assert e.data(frase, OGGI) == atteso


@pytest.mark.parametrize("frase,atteso", [
    ("al 75%", 0.75), ("al 50 per cento", 0.5), ("a mezzo carico", 0.5), ("a pieno carico", 1.0), ("a tre quarti", 0.75), ("al carico 85", 0.85),
    ("quanto costa un 1% in più", None), ("75% di carico", 0.75), ("al settantacinque per cento", 0.75), ("prezzo a 650 dollari", None), ("carico di 60", 0.6),
])
def test_carico(frase, atteso):
    assert e.carico(frase) == atteso


@pytest.mark.parametrize("frase,atteso", [
    ("metti il VLSFO a 650 dollari", 650), ("il gasolio costa 1.050 $", 1050), ("$ 720,50", 720.5), ("porta la CO2 a 80 euro", 80),
    ("il prezzo è 600", None), ("prezzo del bunker a 600", 600), ("al 75%", None), ("tra 20 giorni", None),
])
def test_prezzo(frase, atteso):
    assert e.prezzo(frase) == atteso


@pytest.mark.parametrize("frase,atteso", [
    ("il cilindro 4", 4), ("cil. 6", 6), ("il quarto cilindro", 4), ("cilindro numero 2", 2), ("il cilindro tre", 3), ("4° cilindro", 4), ("tutti i cilindri", None),
])
def test_cilindro(frase, atteso):
    assert e.cilindro(frase) == atteso


@pytest.mark.parametrize("frase,atteso", [
    ("come va la temperatura di scarico", "t_scarico"), ("la pressione massima è bassa", "pmax"), ("mostrami il consumo", "sfoc"),
    ("la pressione di compressione", "pcomp"), ("com'è la carena", "scorrimento"), ("andamento della Pmax", "pmax"), ("ciao", None),
])
def test_grandezza(frase, atteso):
    assert e.grandezza(frase) == atteso


def test_altre():
    assert e.carburante("quanto costa il gasolio") == "MGO"
    assert e.priorita("è urgente") == "alta"
    assert e.luogo("fallo al prossimo bacino") == "in bacino"
    assert e.velocita("e se andasse a 13,5 nodi?") == 13.5
    assert e.mesi_indietro("negli ultimi sei mesi") == 6
    assert e.mesi_indietro("nell'ultimo anno") == 12
    assert e.numero("1.250") == 1250 and e.numero("171,4") == 171.4


def test_testo():
    assert normalizza("Perché il CONSUMO dell’Aurora è 171,4 g/kWh?") == "perche il consumo dell' aurora e 171,4 g/kwh"
    assert radice("iniettori") == radice("iniettore")
    assert radice("consumano") == radice("consuma")
    assert somiglia("libecio", "libeccio") and somiglia("maestrle", "maestrale") and not somiglia("libro", "libeccio") and not somiglia("ostia", "ostro") 
