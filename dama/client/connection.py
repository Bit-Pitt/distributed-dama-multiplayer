from __future__ import annotations

import time
from typing import Callable

from ..common import protocol, rpc
from ..common.config import COMM_TIMEOUT
from ..common.errors import Code, GameError


class ConnectionLost(Exception):
    pass

# Classe che wrappa la connessione per il client 
class Connection:
    """Connessione a UN worker (l'API di gioco).

    Con `relocate` (funzione che chiede al leader dov'è ora la partita) la connessione
    sopravvive a un failover: se il worker non risponde o dice `not_primary`, si
    riallinea al nuovo primary e riprova, fino a `failover_wait` secondi.
    """

    def __init__(self, uri: str, retries: int = 3, backoff: float = 0.3,
                 relocate: Callable[[], str] | None = None, failover_wait: float = 10.0):
        self.uri = uri
        self.retries = retries
        self.backoff = backoff
        self.relocate = relocate
        self.failover_wait = failover_wait

    def _call_once(self, method: str, args: tuple, idempotent: bool) -> dict:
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

    def call(self, method: str, *args, idempotent: bool = True) -> dict:
        """Chiama il worker. Restituisce il dizionario di risposta o alza GameError.

        I retry sono sicuri solo per operazioni idempotenti (make_move, resign,
        get_moves_since): grazie al seq, ripetere una mossa non la applica due volte.
        join_game NON lo è: si chiama con idempotent=False e non si ripete dopo un
        errore di rete (si riprova solo se il server ha detto `not_primary`).
        """
        deadline = time.monotonic() + self.failover_wait
        while True:
            try:
                return self._call_once(method, args, idempotent)
            except (ConnectionLost, GameError) as exc:
                moved = isinstance(exc, GameError) and exc.code == Code.NOT_PRIMARY
                lost = isinstance(exc, ConnectionLost) and idempotent
                if self.relocate is None or not (moved or lost) or time.monotonic() >= deadline:
                    raise
            time.sleep(0.5)
            try:
                self.uri = self.relocate()  # dov'è ora la partita?
            except (ConnectionLost, GameError):
                pass  # leader non pronto o failover non ancora fatto: riprovo