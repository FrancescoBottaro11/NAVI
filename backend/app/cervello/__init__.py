"""Il cervello locale: capisce le richieste e scrive le risposte senza nessuna chiave e senza rete.

Sta dietro alla stessa interfaccia di un modello vero (`motore/llm.py`): riceve lo stesso ingresso, chiede gli stessi strumenti e scrive
la risposta con i loro risultati. Non inventa: ogni numero che scrive arriva da uno strumento.

- `testo.py`     parole senza accenti né desinenze, somiglianze per gli errori di battitura
- `entita.py`    carichi, date, prezzi, cilindri, grandezze
- `intenti.py`   che cosa vuole la persona
- `piani.py`     che cosa fare per ogni intento: quali strumenti e che cosa rispondere
- `modello.py`   il collegamento con il motore
"""
