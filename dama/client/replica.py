from __future__ import annotations

from ..engine import GameState, replay
from .connection import Connection


class Replica:
    """Copia locale di una partita: log + stato ricostruito con l'engine."""

    def __init__(self, conn: Connection, game_id: str):
        self.conn = conn
        self.game_id = game_id
        self.log: list[str] = []
        self.state: GameState = GameState.initial()

    # Permette di sincronizzare la copia locale con quella del server (capisce se l'avversario ha effettuato una mossa!)
    def sync(self) -> list[str]:
        """Chiede le mosse dopo l'ultimo seq visto; restituisce quelle nuove."""
        reply = self.conn.call("get_moves_since", self.game_id, len(self.log))          #chiama l'api "get_moves_since().."
        new = reply["moves"]
        if new:
            self.log.extend(new)
            self.state = replay(self.log)
        return new