from __future__ import annotations

import time

import Pyro5.api
import Pyro5.errors
from Pyro5.api import config as pyro_config

from ..common.config import COMM_TIMEOUT
from ..common.errors import GameError


class ConnectionLost(Exception):
    pass

# Classe che wrappa la connessione
class Connection:
    def __init__(self, uri: str, retries: int = 3, backoff: float = 0.3):
        self.uri = uri
        self.retries = retries
        self.backoff = backoff
        pyro_config.COMMTIMEOUT = COMM_TIMEOUT

    def call(self, method: str, *args, idempotent: bool = True) -> dict:
        """Chiama il server. Restituisce il dizionario di risposta o alza GameError.

        I retry sono sicuri solo per operazioni idempotenti (make_move, resign,
        get_moves_since, list_games). create_game e join_game NON lo sono:
        si chiamano con idempotent=False e non vengono ripetute.
        """
        attempts = self.retries if idempotent else 1
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                with Pyro5.api.Proxy(self.uri) as proxy:
                    reply = getattr(proxy, method)(*args)
            except Pyro5.errors.CommunicationError as exc:
                last = exc
                time.sleep(self.backoff * (attempt + 1))
                continue
            if not reply["ok"]:
                raise GameError(reply["error"], reply["message"])
            return reply
        raise ConnectionLost(f"server non raggiungibile ({self.uri}): {last}")