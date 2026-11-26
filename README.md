venv\Scripts\activate 

# Per i test
python -m pytest -q

# terminale 1   (creazione di un server)
python -m dama.server.main

# terminale 2   (creazione di un client e richiesta inizio partita)
python -m dama.client.cli new            # stampa l'id partita

# terminale 3  (creazione di un client e join di una partita)
python -m dama.client.cli join <id>

# terminale 4 (creazione visitatore)
python -m dama.client.cli watch <id>

# Se vuoi vedere la lista di partite
python -m dama.client.cli list