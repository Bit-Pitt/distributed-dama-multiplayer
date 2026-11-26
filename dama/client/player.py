from __future__ import annotations

import time

from ..common.config import POLL_INTERVAL
from ..common.errors import GameError
from ..engine import Color, legal_moves, move_to_str, winner
from .connection import Connection
from .replica import Replica

# gestisce l'intero ciclo di gioco dal lato del client (il giocatore) per una partita online di dama, 
# occupandosi di mostrare la scacchiera, leggere i comandi dell'utente e sincronizzare le mosse con il server.
def play(conn: Connection, game_id: str, token: str, color: Color) -> None:
    rep = Replica(conn, game_id)    #copia locale
    rep.sync()      # Sincronizza lo stato con quello del server!
    print(f"\nPartita {game_id}: giochi con {color.name}.  Comandi: <mossa>, moves, resign, quit")
    shown = -1
    waiting = False
    while True:
        if len(rep.log) != shown:
            print("\n" + str(rep.state))
            shown = len(rep.log)
        win = winner(rep.state)
        if win is not None:
            print(f"*** Partita finita: vince {win.name}{' (tu)' if win is color else ''} ***")
            return
        if rep.state.turn is color:         # se è il proprio turno cerca di leggere i comandi
            waiting = False
            text = input(f"[{len(rep.log)}] tuo turno > ").strip().lower()
            if text in ("q", "quit"):
                return
            if text == "moves":
                print(", ".join(sorted(move_to_str(m) for m in legal_moves(rep.state))))
                continue
            try:                        # Qui chiama tramite conn le API del server  
                if text == "resign":
                    conn.call("resign", game_id, token)
                else:
                    conn.call("make_move", game_id, token, text, len(rep.log))
            except GameError as exc:
                print(f"errore: {exc}")
            rep.sync()
        else:                       #se non è il proprio turno ogni POLL_interval sync!
            if not waiting:
                print("in attesa dell'avversario...")
                waiting = True
            time.sleep(POLL_INTERVAL)
            rep.sync()