
from __future__ import annotations

import time

from ..common import protocol, rpc
from ..common.config import COMM_TIMEOUT


class ConnectionLost(Exception):
    pass

# Classe che wrappa la connessione per il client 
class Connection:
    """Connessione a UN worker (l'API di gioco)."""

    def __init__(self, uri: str, retries: int = 3, backoff: float = 0.3):
        self.uri = uri
        self.retries = retries
        self.backoff = backoff

    def call(self, method: str, *args, idempotent: bool = True) -> dict:
        """Chiama il worker. Restituisce il dizionario di risposta o alza GameError.

        I retry sono sicuri solo per operazioni idempotenti (make_move, resign,
        get_moves_since, list_games). join_game NON lo è: si chiama con
        idempotent=False e non viene ripetuta.
        """
        attempts = self.retries if idempotent else 1
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                reply = rpc.call(self.uri, method, *args, timeout=COMM_TIMEOUT)
            except rpc.Unreachable as exc:
                last = exc
                time.sleep(self.backoff * (attempt + 1))
                continue
            return protocol.unwrap(reply)
        raise ConnectionLost(f"server non raggiungibile ({self.uri}): {last}")