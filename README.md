venv\Scripts\activate 

# Per i test
python -m pytest -q

# terminale 1   (creazione di un server)
"""Avvio di un nodo:  python -m dama.server.main --id N [--config path]"""


# terminale 2   (creazione di un client e richiesta inizio partita)
python -m dama.client.cli new            # stampa l'id partita

# terminale 3  (creazione di un client e join di una partita)
python -m dama.client.cli join <id>

# terminale 4 (creazione visitatore)
python -m dama.client.cli watch <id>

# Se vuoi vedere la lista di partite
python -m dama.client.cli list


Es di test  3 server: 
python -m pytest -q                              # 39 test
python -m dama.server.main --id 1                # terminale 1
python -m dama.server.main --id 2                # terminale 2
python -m dama.server.main --id 3                # terminale 3
python -m dama.client.cli status                 # chi è il leader, carichi
python -m dama.client.cli new                    # poi "join <id>" da un altro terminale
# poi prova: kill -9 <pid del leader>, e di nuovo "status" e "list"

"""Client da terminale.

  python -m dama.client.cli status
  python -m dama.client.cli list
  python -m dama.client.cli new
  python -m dama.client.cli join <game_id>
  python -m dama.client.cli watch <game_id>
  (opzione globale: --config path/cluster.json)
"""