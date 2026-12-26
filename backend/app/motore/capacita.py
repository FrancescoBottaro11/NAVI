"""Che cosa Navi può e non può fare, detto al modello (come `toof_capacita`)."""

NON_PUO = [
    "comandare un motore o cambiare qualcosa a bordo: prepara le istruzioni, decide il direttore di macchina",
    "spedire e-mail o messaggi: li prepara soltanto",
    "leggere dati in diretta dalle navi: lavora sulle misure importate",
    "conoscere il meteo, il traffico o le notizie",
]


def per_il_modello(definizioni: list[dict], nome: str) -> dict:
    from app.motore.tipi_azione import TIPI

    return {
        "modello": nome, "strumenti": [d["name"] for d in definizioni], "non_puo": NON_PUO,
        "chiedono_conferma": [k for k, t in TIPI.items() if t.politica == "conferma"], "si_possono_annullare": [k for k, t in TIPI.items() if t.politica != "conferma"],
    }
