from __future__ import annotations

import Pyro5.api

from ..common import protocol
from ..common.errors import GameError
from .game_store import GameStore


@Pyro5.api.expose
class Worker:
    """Strato che traduce le chiamate remote in chiamate al GameStore.  (API del server)

    Gli errori attesi diventano risposte {"ok": False, "error": codice, ...}.
    Le partite non si creano qui: le assegna il leader (vedi ClusterService).
    """

    def __init__(self, store: GameStore | None = None):
        self._store = store or GameStore()

    def _run(self, fn, *args):
        try:
            return protocol.ok(**fn(*args))
        except GameError as exc:
            return protocol.err(exc.code, str(exc))

    def join_game(self, game_id):
        return self._run(self._store.join_game, game_id)

    def make_move(self, game_id, token, move, seq):
        return self._run(self._store.make_move, game_id, token, move, seq)

    def resign(self, game_id, token):
        return self._run(self._store.resign, game_id, token)

    def get_moves_since(self, game_id, seq):
        return self._run(self._store.get_moves_since, game_id, seq)

    def list_games(self):
        return protocol.ok(games=self._store.list_games())